"""B-03: no route returns a 5xx on a finished demo job, and errors keep the documented codes."""
import uuid

import pytest

from agents import pipeline
from app.core.config import settings
from tests.api.conftest import make_client, upload, vcf_bytes
from tests.helpers_vcf import row
from worker.main import process_one
from worker.store import JobStore


@pytest.fixture()
def finished_job(user, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    # passing SNVs, one QC failure and one multiallelic record: the mix the demo VCF has
    extra = [row(pos=900, qual="5"), row(pos=950, alt="G,T")]
    jid = upload(user, vcf_bytes(n=5, extra_rows=extra)).json()["id"]
    assert process_one(JobStore(settings.database_url), pipeline.run_job) is True
    assert user.get(f"/api/jobs/{jid}").json()["state"] == "done"
    return jid


def _no_5xx(r):
    assert r.status_code < 500, f"{r.request.method} {r.request.url} -> {r.status_code}: {r.text[:300]}"
    return r


def test_every_read_route_answers_without_5xx_on_a_finished_job(user, finished_job):
    base = f"/api/jobs/{finished_job}"
    for path in (
        "/api/health", "/api/auth/me", "/api/jobs", "/api/usage/today", base, f"{base}/events",
        f"{base}/events?after=999999", f"{base}/stats", f"{base}/report", f"{base}/report?format=md",
    ):
        assert _no_5xx(user.get(path)).status_code == 200, path

    for sort in ("rank", "score", "position", "gene", "af", "qual"):
        for order in ("asc", "desc"):
            _no_5xx(user.get(f"{base}/variants?sort={sort}&order={order}&include_failed_qc=true"))
    filters = "gene=x&chrom=chrX&consequence=missense&clinvar_sig=path&max_af=0.01&shortlisted=true"
    assert _no_5xx(user.get(f"{base}/variants?{filters}")).json()["items"] == []
    assert _no_5xx(user.get(f"{base}/variants?page=1000000")).status_code == 200

    items = user.get(f"{base}/variants?include_failed_qc=true&page_size=200").json()["items"]
    assert items
    for v in items:
        assert _no_5xx(user.get(f"{base}/variants/{v['id']}")).status_code == 200


def test_body_and_upload_validation_errors_use_our_shape_without_echoing_input(user):
    secret = "leaky-value-123"
    r = user.post("/api/auth/login", json={"email": secret})  # password missing
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert secret not in r.text and "detail" not in r.json()

    r = user.post("/api/auth/login", content=b'{"email": ', headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["message"] == "Invalid JSON body"

    r = user.post("/api/jobs", data={"no_patient_data": "true", "name": secret})  # no file
    assert r.status_code == 422 and r.json()["error"] == {
        "code": "VALIDATION_ERROR", "message": "Invalid value for body.file", "line": None}


def test_openapi_documents_our_422_shape(client):
    spec = client.get("/api/openapi.json").json()
    ref = spec["paths"]["/api/jobs/{job_id}/variants"]["get"]["responses"]["422"]
    assert ref["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
    schemas = spec["components"]["schemas"]
    assert "ErrorResponse" in schemas and "HTTPValidationError" not in schemas
    assert "422" not in spec["paths"]["/api/health"]["get"]["responses"]  # no input, no 422


def test_bad_input_and_other_users_get_documented_error_codes(user, finished_job):
    base = f"/api/jobs/{finished_job}"
    missing = f"/api/jobs/{uuid.uuid4()}"
    for path in (missing, f"{missing}/events", f"{missing}/variants", f"{missing}/stats", f"{missing}/report"):
        r = _no_5xx(user.get(path))
        assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND", path
    r = _no_5xx(user.get(f"{base}/variants/{uuid.uuid4()}"))
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    for path in ("/api/jobs/not-a-uuid", f"{base}/variants/not-an-id", f"{base}/variants?page=0"):
        r = _no_5xx(user.get(path))
        assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR", path

    r = user.get(f"{base}/variants?sort=<script>")
    assert r.json() == {"error": {"code": "VALIDATION_ERROR", "message": "Invalid value for query.sort", "line": None}}

    r = user.get(f"{base}/report?format=pdf")  # 501 on purpose until T-27 adds the PDF
    assert r.status_code == 501 and r.json()["error"]["code"] == "NOT_IMPLEMENTED"

    other = make_client("other@example.com")
    for path in (base, f"{base}/events", f"{base}/variants", f"{base}/stats", f"{base}/report"):
        r = _no_5xx(other.get(path))
        assert r.status_code == 403 and r.json()["error"]["code"] == "NOT_OWNER", path

import agents.pipeline as pipeline
from app.core.config import settings
from tests.api.conftest import make_client, upload, vcf_bytes
from worker.main import process_one
from worker.store import JobStore


def test_report_is_404_until_the_job_has_finished_then_markdown(user, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    jid = upload(user, vcf_bytes(n=4)).json()["id"]
    r = user.get(f"/api/jobs/{jid}/report?format=md")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"

    assert process_one(JobStore(settings.database_url), pipeline.run_job) is True

    r = user.get(f"/api/jobs/{jid}/report?format=md")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown")
    assert "Research use only" in r.text and "| Passed QC | 4 |" in r.text
    assert user.get(f"/api/jobs/{jid}/report").status_code == 200  # md is the default


def test_pdf_is_not_implemented_yet_and_other_users_are_refused(user):
    jid = upload(user, vcf_bytes()).json()["id"]
    r = user.get(f"/api/jobs/{jid}/report?format=pdf")
    assert r.status_code == 501 and r.json()["error"]["code"] == "NOT_IMPLEMENTED"
    other = make_client("other@example.com")
    assert other.get(f"/api/jobs/{jid}/report").status_code == 403


def test_a_failed_job_shows_its_error_through_the_api(user, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    # accepted at upload, but every variant fails QC (QUAL 5), so the pipeline stops with a clear error
    from tests.helpers_vcf import row
    jid = upload(user, vcf_bytes(n=0, extra_rows=[row(qual="5")])).json()["id"]
    process_one(JobStore(settings.database_url), pipeline.run_job)
    j = user.get(f"/api/jobs/{jid}").json()
    assert j["state"] == "failed" and j["error"].startswith("NO_VARIANTS_PASSED_QC")
    events = user.get(f"/api/jobs/{jid}/events").json()
    assert events["state"] == "failed" and events["error"] == j["error"]

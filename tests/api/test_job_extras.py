"""Job name, counts, queue position, the demo job, retry and cancel (needed by the frontend)."""

import uuid

import pytest

from agents import pipeline
from app.core.config import settings
from tests.api.conftest import UPLOAD, make_client, upload, vcf_bytes
from worker.main import UNEXPECTED, process_one
from worker.store import JobStore


def upload_form(client, **form):
    """Like upload(), but the form fields may include `name` (upload() uses `name` for the file name)."""
    return client.post(
        "/api/jobs",
        files={"file": ("demo.vcf", vcf_bytes(), "text/plain")},
        data={**UPLOAD, **form},
    )


def test_name_and_shortlist_size_are_stored_and_returned(user, db):
    j = upload_form(user, name="BRCA panel", shortlist_size="30").json()
    assert j["name"] == "BRCA panel" and j["filename"] == "demo.vcf"
    assert db.execute("SELECT params FROM jobs").fetchone()[0] == {
        "name": "BRCA panel",
        "shortlist_size": 30,
    }
    assert upload(user, vcf_bytes()).json()["name"] == "demo.vcf"  # falls back to the file name


def test_bad_name_or_shortlist_size_is_rejected(user):
    assert upload_form(user, name="x" * 121).status_code == 422
    assert upload_form(user, shortlist_size="0").status_code == 422


def test_counts_appear_after_the_worker_has_run(user, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    j = upload(user, vcf_bytes(n=4)).json()
    assert (j["n_variants"], j["n_passed_qc"]) == (None, None)
    process_one(JobStore(settings.database_url), pipeline.run_job)
    got = user.get(f"/api/jobs/{j['id']}").json()
    assert (got["n_variants"], got["n_passed_qc"], got["queue_position"]) == (4, 4, None)


def test_queue_position_counts_queued_jobs_in_order(user):
    a = upload(user, vcf_bytes()).json()
    b = upload(user, vcf_bytes()).json()
    other = make_client("other@example.com")
    c = upload(other, vcf_bytes()).json()
    assert (a["queue_position"], b["queue_position"], c["queue_position"]) == (1, 2, 3)
    assert {j["id"]: j["queue_position"] for j in user.get("/api/jobs").json()} == {
        a["id"]: 1,
        b["id"]: 2,
    }
    assert user.get(f"/api/jobs/{b['id']}").json()["queue_position"] == 2


def test_demo_job_runs_the_demo_file(user, tmp_path, monkeypatch):
    demo = tmp_path / "demo_grch38.vcf"
    demo.write_bytes(vcf_bytes(n=5))
    monkeypatch.setattr(settings, "demo_vcf_path", str(demo))
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    r = user.post("/api/jobs/demo")
    assert (
        r.status_code == 202
        and r.json()["name"] == "Demo analysis"
        and r.json()["filename"] == "demo_grch38.vcf"
    )
    process_one(JobStore(settings.database_url), pipeline.run_job)
    assert user.get(f"/api/jobs/{r.json()['id']}").json()["state"] == "done"


def test_demo_job_needs_login_and_the_file(client, user, monkeypatch):
    monkeypatch.setattr(settings, "demo_vcf_path", "/nope/demo.vcf")
    r = user.post("/api/jobs/demo")
    assert r.status_code == 404 and r.json()["error"]["code"] == "DEMO_NOT_AVAILABLE"
    user.cookies.clear()
    assert user.post("/api/jobs/demo").status_code == 401


def test_a_failed_job_can_be_retried_and_resumes_from_its_saved_step(user, db, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    real = pipeline.STEP_FUNCS["annotate"]

    async def flaky(state, ctx):
        raise RuntimeError("upstream API down (503)")

    monkeypatch.setitem(pipeline.STEP_FUNCS, "annotate", flaky)
    jid = upload(user, vcf_bytes()).json()["id"]
    process_one(JobStore(settings.database_url), pipeline.run_job)
    failed = user.get(f"/api/jobs/{jid}").json()
    assert (
        failed["state"] == "failed" and failed["step"] == "qc_filter" and failed["error"] == UNEXPECTED
    )

    monkeypatch.setitem(pipeline.STEP_FUNCS, "annotate", real)  # the API is back
    r = user.post(f"/api/jobs/{jid}/retry")
    assert r.status_code == 200 and r.json()["state"] == "queued" and r.json()["error"] is None
    process_one(JobStore(settings.database_url), pipeline.run_job)
    assert user.get(f"/api/jobs/{jid}").json()["state"] == "done"
    msgs = [e["message"] for e in user.get(f"/api/jobs/{jid}/events?after=0").json()["events"]]
    assert (
        any("resumes from step qc_filter" in m for m in msgs)
        and "resuming after step qc_filter" in msgs
    )
    assert msgs.count("read_vcf started") == 1  # nothing was re-read


def test_retry_rules(user, db):
    jid = upload(user, vcf_bytes()).json()["id"]
    r = user.post(f"/api/jobs/{jid}/retry")  # still queued
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVALID_STATE"
    db.execute("UPDATE jobs SET state = 'failed' WHERE id = %s", (jid,))
    other = make_client("other@example.com")
    assert other.post(f"/api/jobs/{jid}/retry").status_code == 403
    db.execute("UPDATE jobs SET file_path = '/gone.vcf' WHERE id = %s", (jid,))
    r = user.post(f"/api/jobs/{jid}/retry")
    assert r.status_code == 410 and r.json()["error"]["code"] == "FILE_DELETED"


@pytest.mark.parametrize("state", ["queued", "running"])
def test_cancel_fails_an_active_job_and_retry_still_works(user, db, state):
    jid = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = %s, locked_by = 'w1' WHERE id = %s", (state, jid))
    r = user.post(f"/api/jobs/{jid}/cancel")
    assert r.status_code == 200
    assert r.json()["state"] == "failed" and r.json()["error"] == "Cancelled by you"
    assert r.json()["finished_at"] and r.json()["queue_position"] is None
    events = user.get(f"/api/jobs/{jid}/events?after=0").json()["events"]
    assert events[-1]["message"] == "Cancelled by you"
    assert JobStore(settings.database_url).claim_next() is None  # the worker leaves it alone

    r = user.post(f"/api/jobs/{jid}/retry")
    assert r.status_code == 200 and r.json()["state"] == "queued" and r.json()["error"] is None


@pytest.mark.parametrize("state", ["done", "failed"])
def test_cancel_of_a_finished_job_is_409_and_changes_nothing(user, db, state):
    jid = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = %s, error = 'old' WHERE id = %s", (state, jid))
    r = user.post(f"/api/jobs/{jid}/cancel")
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVALID_STATE"
    job = user.get(f"/api/jobs/{jid}").json()
    assert job["state"] == state and job["error"] == "old"


def test_cancel_checks_the_job_id_and_the_owner(user):
    r = user.post(f"/api/jobs/{uuid.uuid4()}/cancel")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    jid = upload(user, vcf_bytes()).json()["id"]
    r = make_client("other@example.com").post(f"/api/jobs/{jid}/cancel")
    assert r.status_code == 403 and r.json()["error"]["code"] == "NOT_OWNER"
    assert user.get(f"/api/jobs/{jid}").json()["state"] == "queued"

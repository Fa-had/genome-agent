import uuid

import pytest

from agents import pipeline
from app.api.jobs import report_filename
from app.core.config import settings
from tests.api.conftest import UPLOAD, make_client, upload, vcf_bytes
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


def test_owner_gets_the_pdf_of_a_finished_job(user, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    # upload() uses `name` for the file name, so the job name goes in the form directly.
    jid = user.post(
        "/api/jobs", files={"file": ("sample.vcf", vcf_bytes(n=4), "text/plain")},
        data={**UPLOAD, "name": "My run #1"},
    ).json()["id"]
    r = user.get(f"/api/jobs/{jid}/report?format=pdf")
    error = r.json()["error"]
    assert r.status_code == 404 and error["code"] == "NOT_FOUND"
    assert error["message"] == "The report is not ready yet"

    assert process_one(JobStore(settings.database_url), pipeline.run_job) is True
    r = user.get(f"/api/jobs/{jid}/report?format=pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    # The job name wins over the uploaded file name.
    assert r.headers["content-disposition"] == 'attachment; filename="My_run_1-report.pdf"'


def test_other_user_and_unknown_job_are_refused(user):
    jid = upload(user, vcf_bytes()).json()["id"]
    r = make_client("other@example.com").get(f"/api/jobs/{jid}/report?format=pdf")
    assert r.status_code == 403 and r.json()["error"]["code"] == "NOT_OWNER"
    r = user.get(f"/api/jobs/{uuid.uuid4()}/report?format=pdf")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize("job_name, upload_name, expected", [
    (None, "demo.vcf.gz", "demo-report.pdf"),
    (None, "My Sample (1).VCF", "My_Sample_1-report.pdf"),
    (None, '../../x";.vcf', "x-report.pdf"),
    ("t27 manual test", "demo.vcf", "t27_manual_test-report.pdf"),  # job name first
    ('"; /// ', "demo.vcf", "demo-report.pdf"),  # nothing safe in the name: the file name
    ("", "", "job-report.pdf"),
    (None, None, "job-report.pdf"),
])
def test_report_filename_has_safe_characters_only(job_name, upload_name, expected):
    assert report_filename(job_name, upload_name) == expected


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

import gzip
from pathlib import Path

import pytest

from agents import pipeline
from agents.state import STEPS
from app.core.config import settings
from tests.api.conftest import make_client, upload, vcf_bytes
from tests.helpers_vcf import row
from worker.main import process_one
from worker.store import JobStore


def error(r):
    return r.json()["error"]


# FR-01: upload


def test_valid_file_returns_202_and_a_queued_job(user, db):
    r = upload(user, vcf_bytes())
    assert r.status_code == 202
    j = r.json()
    assert (
        j["state"] == "queued"
        and j["filename"] == "demo.vcf"
        and (j["steps_done"], j["steps_total"]) == (0, 8)
    )
    state, path = db.execute(
        "SELECT state, file_path FROM jobs WHERE id = %s", (j["id"],)
    ).fetchone()
    assert (
        state == "queued" and Path(path).exists() and Path(path).parent == Path(settings.upload_dir)
    )


def test_gzip_file_is_accepted(user):
    assert upload(user, gzip.compress(vcf_bytes()), name="demo.vcf.gz").status_code == 202


def test_the_clients_filename_never_decides_the_path(user, db):
    r = upload(user, vcf_bytes(), name="../../etc/passwd.vcf")
    assert r.status_code == 202
    path = Path(db.execute("SELECT file_path FROM jobs").fetchone()[0])
    assert path.parent == Path(settings.upload_dir) and ".." not in path.name


def test_qc_settings_are_stored_for_the_worker(user, db):
    upload(user, vcf_bytes(), min_qual="40", min_dp="15", pass_only="false")
    assert db.execute("SELECT params FROM jobs").fetchone()[0] == {
        "qc": {"pass_only": False, "min_qual": 40.0, "min_dp": 15}
    }


def test_upload_needs_login(client):
    r = upload(client, vcf_bytes())
    assert r.status_code == 401 and error(r)["code"] == "NOT_AUTHENTICATED"


def test_upload_needs_the_no_patient_data_confirmation(user):
    r = user.post("/api/jobs", files={"file": ("a.vcf", vcf_bytes(), "text/plain")})
    assert r.status_code == 400 and error(r)["code"] == "CONFIRMATION_REQUIRED"


def test_too_big_file_is_file_too_large_before_and_after_the_body_arrives(user, db, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 0.001)  # about 1 KB
    small_over = upload(
        user, vcf_bytes(n=200)
    )  # 10 KB: passes the early check, caught while saving
    huge = upload(user, b"A" * (2 * 1024 * 1024))  # 2 MB: stopped by Content-Length
    for r in (small_over, huge):
        assert r.status_code == 413 and error(r)["code"] == "FILE_TOO_LARGE"
    assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0
    assert list(Path(settings.upload_dir).glob("*")) == []  # nothing left on disk


def test_oversized_chunked_upload_without_content_length_is_stopped(user, monkeypatch):
    monkeypatch.setattr(settings, "max_upload_mb", 0.001)
    boundary = "xBOUNDARYx"
    head = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="no_patient_data"\r\n\r\ntrue\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.vcf"\r\n'
        "Content-Type: text/plain\r\n\r\n"
    ).encode()

    def body():
        yield head
        for _ in range(40):
            yield b"A" * 65536  # 2.5 MB, no Content-Length header
        yield f"\r\n--{boundary}--\r\n".encode()

    r = user.post(
        "/api/jobs",
        content=body(),
        headers={"content-type": f"multipart/form-data; boundary={boundary}"},
    )
    assert r.status_code == 413 and error(r)["code"] == "FILE_TOO_LARGE"


@pytest.mark.parametrize(
    "extra,line,fragment",
    [
        (
            [row(pos="abc")],
            7,
            "POS must be a positive integer",
        ),  # header is 3 lines + 3 rows, so the bad row is line 7
        (["1\t100\t.\tA"], 7, "expected 10 columns"),
        ([row(alt="G,12")], 7, "invalid ALT allele"),
    ],
)
def test_a_bad_line_returns_invalid_vcf_with_its_line_number(user, db, extra, line, fragment):
    r = upload(user, vcf_bytes(n=3, extra_rows=extra))
    assert r.status_code == 400
    e = error(r)
    assert e["code"] == "INVALID_VCF" and e["line"] == line and fragment in e["message"]
    assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0
    assert list(Path(settings.upload_dir).glob("*")) == []


@pytest.mark.parametrize(
    "data,name,fragment",
    [
        (b"hello\n", "a.vcf", "##fileformat"),
        (vcf_bytes(), "a.txt", ".vcf or .vcf.gz"),
        (vcf_bytes(), "a.vcf.gz", "not gzip"),
        (gzip.compress(vcf_bytes()), "a.vcf", "gzip data"),
        (b"", "a.vcf", "empty"),
        (vcf_bytes(n=0), "a.vcf", "no variant records"),
        (b"##fileformat=VCFv4.2\n\xff\xfe\x00\x80\n", "a.vcf", "UTF-8"),
    ],
)
def test_other_bad_files_are_invalid_vcf(user, data, name, fragment):
    r = upload(user, data, name=name)
    assert (
        r.status_code == 400
        and error(r)["code"] == "INVALID_VCF"
        and fragment in error(r)["message"]
    )


# ---- jobs, ownership (X-03), events (FR-09) -----------------------------------------------------


def test_get_job_returns_the_job(user):
    jid = upload(user, vcf_bytes()).json()["id"]
    j = user.get(f"/api/jobs/{jid}").json()
    assert j["id"] == jid and j["state"] == "queued" and j["cost_usd"] == 0


def test_get_job_returns_the_stored_llm_usage(user, db):
    jid = upload(user, vcf_bytes()).json()["id"]
    db.execute(
        "UPDATE jobs SET llm_requests = 3, tokens_in = 1200, tokens_out = 345 WHERE id = %s", (jid,)
    )
    j = user.get(f"/api/jobs/{jid}").json()
    assert (j["llm_requests"], j["tokens_in"], j["tokens_out"]) == (3, 1200, 345)


def test_another_users_job_is_403_not_owner_on_every_job_route(user):
    jid = upload(user, vcf_bytes()).json()["id"]
    other = make_client("other@example.com")
    for path in (f"/api/jobs/{jid}", f"/api/jobs/{jid}/events"):
        r = other.get(path)
        assert r.status_code == 403 and error(r)["code"] == "NOT_OWNER"


def test_unknown_job_is_404_and_logged_out_is_401(user, client):
    assert user.get("/api/jobs/00000000-0000-0000-0000-000000000000").status_code == 404
    user.cookies.clear()
    assert user.get("/api/jobs").status_code == 401


def test_job_list_shows_only_my_jobs_newest_first(user):
    a = upload(user, vcf_bytes(), name="first.vcf").json()["id"]
    b = upload(user, vcf_bytes(), name="second.vcf").json()["id"]
    make_client("other@example.com")  # has no jobs
    other = make_client("other2@example.com")
    upload(other, vcf_bytes(), name="theirs.vcf")
    assert [j["id"] for j in user.get("/api/jobs").json()] == [b, a]


def test_events_poll_returns_only_new_events_in_order(user, db):
    jid = upload(user, vcf_bytes()).json()["id"]
    for i, step in enumerate(["read_vcf", "detect_build", "qc_filter"]):
        db.execute(
            "INSERT INTO job_events (job_id, step, message) VALUES (%s, %s, %s)",
            (jid, step, f"msg {i}"),
        )
    first = user.get(f"/api/jobs/{jid}/events?after=0").json()
    ids = [e["id"] for e in first["events"]]
    assert [e["step"] for e in first["events"]] == [
        "read_vcf",
        "detect_build",
        "qc_filter",
    ] and ids == sorted(ids)
    later = user.get(f"/api/jobs/{jid}/events?after={ids[0]}").json()
    assert [e["id"] for e in later["events"]] == ids[1:]
    assert user.get(f"/api/jobs/{jid}/events?after={ids[-1]}").json()["events"] == []
    assert user.get(f"/api/jobs/{jid}/events?after=-1").status_code == 422


def test_upload_then_worker_then_progress_end_to_end(user, monkeypatch):
    """The Gate 1 path: upload -> worker runs the pipeline -> the UI can read progress and the history."""
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    jid = upload(user, vcf_bytes()).json()["id"]
    assert user.get(f"/api/jobs/{jid}/events").json()["steps_done"] == 0

    assert process_one(JobStore(settings.database_url), pipeline.run_job) is True

    body = user.get(
        f"/api/jobs/{jid}/events?after=0"
    ).json()  # a page refresh: after=0 gives the whole history
    assert body["state"] == "done" and (body["steps_done"], body["steps_total"]) == (8, 8)
    assert {e["step"] for e in body["events"] if e["step"]} == set(STEPS)
    assert user.get(f"/api/jobs/{jid}").json()["state"] == "done"


def test_build_preview_and_confirmation(user, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    data = vcf_bytes(n=0, extra_rows=[row(chrom="19", pos=45411941, ref="T", alt="C")])
    preview = user.post(
        "/api/jobs/build-check", data={"no_patient_data": "true"},
        files={"file": ("marker.vcf", data, "text/plain")},
    )
    assert preview.status_code == 200 and preview.json()["build"] == "GRCh37"
    assert user.get("/api/jobs").json() == []
    queued = upload(user, data, confirmed_build="GRCh37")
    assert queued.status_code == 202
    assert process_one(JobStore(settings.database_url), pipeline.run_job)
    job = user.get(f"/api/jobs/{queued.json()['id']}").json()
    assert (job["state"], job["genome_build"]) == ("done", "GRCh37")


def test_confirmation_cannot_choose_build_with_impossible_positions(user):
    data = vcf_bytes(n=0, extra_rows=[row(chrom="1", pos=249_000_000)])
    response = upload(user, data, confirmed_build="GRCh38")
    assert response.status_code == 400 and error(response)["code"] == "UNSUPPORTED_BUILD"


def test_build_preview_requires_consent_and_enforces_upload_limit(user, monkeypatch):
    files = {"file": ("demo.vcf", vcf_bytes(), "text/plain")}
    preview = user.post("/api/jobs/build-check", files=files)
    assert preview.status_code == 400 and error(preview)["code"] == "CONFIRMATION_REQUIRED"
    monkeypatch.setattr(settings, "max_upload_mb", 0.00001)
    preview = user.post("/api/jobs/build-check", files=files, data={"no_patient_data": "true"})
    assert preview.status_code == 413 and error(preview)["code"] == "FILE_TOO_LARGE"

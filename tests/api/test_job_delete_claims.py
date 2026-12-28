"""B-02: job delete, verified claims, variant detail, and ownership on every job route."""

from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts

from app.main import app
from tests.api.conftest import make_client, upload, vcf_bytes

# Read from the whole app, so a job route in any new file is checked without editing this test.
JOB_ROUTES = sorted(
    (method, route.path)
    for route in iter_route_contexts(app.routes)
    if route.path and ("/jobs/{" in route.path or "{job_id}" in route.path)
    for method in route.methods
)
CHILD_TABLES = ("variants", "claims", "job_events", "chat_messages", "reports")


def seed_job(user, db, state="done"):
    """A job with one variant, one paper, one verified and one rejected claim."""
    job_id = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = %s WHERE id = %s", (state, job_id))
    variant_id = db.execute(
        "INSERT INTO variants (job_id, chrom, pos, ref, alt, passed_qc) "
        "VALUES (%s, '11', 5227002, 'T', 'A', true) RETURNING id",
        (job_id,),
    ).fetchone()[0]
    db.execute("INSERT INTO annotations (variant_id, gene) VALUES (%s, 'HBB')", (variant_id,))
    # papers is shared by all jobs and is not emptied between tests, hence the upsert
    paper_id = db.execute(
        "INSERT INTO papers (pmid, title) VALUES ('111', 'HBB paper') "
        "ON CONFLICT (pmid) DO UPDATE SET title = EXCLUDED.title RETURNING id"
    ).fetchone()[0]
    db.execute(
        "INSERT INTO variant_papers (variant_id, paper_id, score) VALUES (%s, %s, 0.9)",
        (variant_id, paper_id),
    )
    db.execute(
        "INSERT INTO claims (job_id, variant_id, sentence, source_ids, verified, reject_reason) "
        "VALUES (%s, %s, 'Verified sentence.', '[\"PMID:111\"]', true, NULL), "
        "(%s, %s, 'Rejected sentence.', '[\"PMID:999\"]', false, 'SOURCE_NOT_IN_EVIDENCE')",
        (job_id, variant_id, job_id, variant_id),
    )
    db.execute("INSERT INTO job_events (job_id, message) VALUES (%s, 'done')", (job_id,))
    db.execute(
        "INSERT INTO chat_messages (job_id, user_id, role, content) "
        "SELECT id, user_id, 'user', 'hi' FROM jobs WHERE id = %s",
        (job_id,),
    )
    db.execute("INSERT INTO reports (job_id, markdown) VALUES (%s, 'report')", (job_id,))
    return job_id, str(variant_id)


def file_of(db, job_id) -> Path:
    return Path(db.execute("SELECT file_path FROM jobs WHERE id = %s", (job_id,)).fetchone()[0])


def count(db, table, job_id) -> int:
    return db.execute(f"SELECT count(*) FROM {table} WHERE job_id = %s", (job_id,)).fetchone()[0]


@pytest.mark.parametrize("state", ["done", "failed"])
def test_delete_removes_the_job_its_rows_and_its_file(user, db, state):
    job_id, variant_id = seed_job(user, db, state)
    kept_id, _ = seed_job(user, db)
    path, kept_path = file_of(db, job_id), file_of(db, kept_id)
    assert path.is_file() and all(count(db, table, job_id) for table in CHILD_TABLES)

    response = user.delete(f"/api/jobs/{job_id}")

    assert response.status_code == 204 and response.content == b""
    assert not path.exists()
    assert {table: count(db, table, job_id) for table in CHILD_TABLES} == dict.fromkeys(
        CHILD_TABLES, 0
    )
    for table in ("annotations", "variant_papers"):
        left = db.execute(f"SELECT 1 FROM {table} WHERE variant_id = %s", (variant_id,)).fetchone()
        assert left is None
    assert user.get(f"/api/jobs/{job_id}").status_code == 404
    # the user's other job is untouched, and still listed
    assert kept_path.is_file() and count(db, "claims", kept_id) == 2
    assert [job["id"] for job in user.get("/api/jobs").json()] == [kept_id]


def test_delete_works_when_the_file_is_already_gone(user, db):
    job_id, _ = seed_job(user, db)
    file_of(db, job_id).unlink()
    assert user.delete(f"/api/jobs/{job_id}").status_code == 204
    assert user.get(f"/api/jobs/{job_id}").status_code == 404


def test_delete_keeps_the_job_when_the_file_cannot_be_removed(user, db, monkeypatch):
    job_id, _ = seed_job(user, db)

    def locked(self, missing_ok=False):
        raise PermissionError("file is locked")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", locked)
        with pytest.raises(PermissionError):
            user.delete(f"/api/jobs/{job_id}")
    assert user.get(f"/api/jobs/{job_id}").status_code == 200
    assert count(db, "claims", job_id) == 2


@pytest.mark.parametrize("state", ["queued", "running"])
def test_delete_of_an_active_job_is_409_and_changes_nothing(user, db, state):
    job_id, _ = seed_job(user, db, state)
    response = user.delete(f"/api/jobs/{job_id}")
    assert response.status_code == 409 and response.json()["error"]["code"] == "JOB_RUNNING"
    assert file_of(db, job_id).is_file() and count(db, "claims", job_id) == 2


def test_claims_returns_only_verified_claims_of_this_job(user, db):
    job_id, variant_id = seed_job(user, db)
    seed_job(user, db)  # its claims must not show up
    body = user.get(f"/api/jobs/{job_id}/claims").json()
    assert body["disclaimer"] == "Research use only"
    assert [(c["sentence"], c["source_ids"], c["variant_id"]) for c in body["items"]] == [
        ("Verified sentence.", ["PMID:111"], variant_id)
    ]


def test_variant_detail_has_papers_and_only_its_own_verified_claims(user, db):
    job_id, variant_id = seed_job(user, db)
    other_id = db.execute(
        "INSERT INTO variants (job_id, chrom, pos, ref, alt) VALUES (%s, '1', 5, 'A', 'G') "
        "RETURNING id",
        (job_id,),
    ).fetchone()[0]
    body = user.get(f"/api/jobs/{job_id}/variants/{variant_id}").json()
    assert body["gene"] == "HBB" and body["disclaimer"] == "Research use only"
    assert [(p["pmid"], p["title"]) for p in body["papers"]] == [("111", "HBB paper")]
    assert [c["sentence"] for c in body["claims"]] == ["Verified sentence."]

    empty = user.get(f"/api/jobs/{job_id}/variants/{other_id}").json()
    assert empty["papers"] == [] and empty["claims"] == []


def test_the_route_list_covers_the_known_job_routes():
    """Guards the test below: an empty or short list would make it pass without checking."""
    base = "/api/jobs/{job_id}"
    assert {
        ("GET", base),
        ("DELETE", base),
        ("POST", f"{base}/retry"),
        ("POST", f"{base}/cancel"),
        ("GET", f"{base}/events"),
        ("GET", f"{base}/report"),
        ("GET", f"{base}/variants"),
        ("GET", f"{base}/variants.csv"),
        ("GET", f"{base}/variants/{{variant_id}}"),
        ("GET", f"{base}/stats"),
        ("GET", f"{base}/claims"),
        ("GET", f"{base}/chat"),
        ("POST", f"{base}/chat"),
    } <= set(JOB_ROUTES)


@pytest.mark.parametrize(("method", "path"), JOB_ROUTES)
def test_another_user_gets_403_not_owner_on_every_job_route(user, db, method, path):
    job_id, variant_id = seed_job(user, db)
    url = path.format(job_id=job_id, variant_id=variant_id)
    with make_client("other@example.com") as other:
        response = other.request(method, url)
    assert response.status_code == 403 and response.json()["error"]["code"] == "NOT_OWNER"
    assert file_of(db, job_id).is_file()

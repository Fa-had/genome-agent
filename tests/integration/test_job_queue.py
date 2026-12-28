"""T-06 tests. Need Postgres: set TEST_DATABASE_URL, e.g.
TEST_DATABASE_URL=postgresql://genome:genome@localhost:5432/genome_test uv run pytest tests/integration -q
"""

import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from worker.main import UNEXPECTED, process_one
from worker.store import JobStore

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")

TABLES = {
    "users",
    "jobs",
    "variants",
    "annotations",
    "papers",
    "variant_papers",
    "claims",
    "job_events",
    "chat_messages",
    "reports",
    "api_cache",
    "clinvar_local",
}


@pytest.fixture(scope="module", autouse=True)
def migrated():
    os.environ["DATABASE_URL"] = URL
    cfg = Config("alembic.ini")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture()
def db():
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, job_events RESTART IDENTITY CASCADE")
        yield conn


@pytest.fixture()
def user_id(db):
    return db.execute(
        "INSERT INTO users (email, password_hash) VALUES ('a@b.c', 'x') RETURNING id"
    ).fetchone()[0]


def add_job(db, user_id, **cols):
    keys = ["user_id", "filename", "file_path", *cols]
    vals = [user_id, "demo.vcf", "/data/uploads/demo.vcf", *cols.values()]
    sql = f"INSERT INTO jobs ({', '.join(keys)}) VALUES ({', '.join(['%s'] * len(vals))}) RETURNING id"
    return db.execute(sql, vals).fetchone()[0]


def state_of(db, job_id):
    return db.execute("SELECT state, attempts, step FROM jobs WHERE id = %s", (job_id,)).fetchone()


def test_migration_creates_all_12_tables(db):
    rows = db.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    ).fetchall()
    assert TABLES <= {r[0] for r in rows}


def test_worker_picks_a_queued_job(db, user_id):
    job_id = add_job(db, user_id)
    store = JobStore(URL)
    job = store.claim_next()
    assert job["id"] == job_id
    assert state_of(db, job_id)[:2] == ("running", 1)


def test_same_job_is_not_claimed_twice(db, user_id):
    add_job(db, user_id)
    store = JobStore(URL)
    assert store.claim_next() is not None
    assert JobStore(URL, worker_id="other").claim_next() is None


def test_stale_running_job_is_reclaimed_with_saved_progress(db, user_id):
    job_id = add_job(db, user_id)
    store = JobStore(URL, stale_seconds=1)
    store.claim_next()
    store.save_progress(job_id, "qc", {"passed": 80})
    db.execute(
        "UPDATE jobs SET heartbeat_at = now() - interval '5 seconds' WHERE id = %s", (job_id,)
    )
    again = JobStore(URL, worker_id="w2", stale_seconds=1).claim_next()
    assert again["id"] == job_id
    assert again["step"] == "qc" and again["state_json"] == {"passed": 80}
    assert again["attempts"] == 2


def test_fresh_heartbeat_blocks_reclaim(db, user_id):
    add_job(db, user_id)
    JobStore(URL).claim_next()
    assert JobStore(URL, worker_id="w2").claim_next() is None


def test_job_that_keeps_crashing_is_failed(db, user_id):
    job_id = add_job(db, user_id)
    store = JobStore(URL, stale_seconds=1, max_attempts=1)
    store.claim_next()
    db.execute(
        "UPDATE jobs SET heartbeat_at = now() - interval '5 seconds' WHERE id = %s", (job_id,)
    )
    assert store.fail_exhausted() == 1
    assert state_of(db, job_id)[0] == "failed"
    assert store.claim_next() is None


def test_process_one_runs_pipeline_and_marks_done(db, user_id):
    job_id = add_job(db, user_id)
    seen = []

    def run_job(job, store):
        seen.append(job["id"])
        store.save_progress(job["id"], "qc", {"ok": True})
        store.add_event(job["id"], "qc", "qc done")

    assert process_one(JobStore(URL), run_job) is True
    assert seen == [job_id]
    assert state_of(db, job_id) == ("done", 1, "qc")
    assert process_one(JobStore(URL), run_job) is False


def test_pipeline_exception_marks_job_failed(db, user_id):
    job_id = add_job(db, user_id)

    def boom(job, store):
        raise RuntimeError("bad vcf")

    process_one(JobStore(URL), boom)
    assert state_of(db, job_id)[0] == "failed"
    err = db.execute("SELECT error FROM jobs WHERE id = %s", (job_id,)).fetchone()[0]
    assert err == UNEXPECTED  # the error's own text is only in the worker's log


def test_async_pipeline_is_supported(db, user_id):
    job_id = add_job(db, user_id)

    async def run_job(job, store):
        store.add_event(job["id"], "x", "async ok")

    process_one(JobStore(URL), run_job)
    assert state_of(db, job_id)[0] == "done"

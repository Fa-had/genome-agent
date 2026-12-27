"""X-07: the uploaded file of an old job goes, all its rows stay; active jobs are untouched."""

import logging
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app.core.config import settings
from worker import main
from worker.cleanup import delete_old_uploads
from worker.store import JobStore

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
TABLES = ("jobs", "variants", "annotations", "papers", "variant_papers", "claims", "job_events",
          "chat_messages", "reports")


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", URL)
    command.upgrade(Config("alembic.ini"), "head")
    with JobStore(URL).connect() as conn:
        conn.execute("TRUNCATE users, jobs, papers RESTART IDENTITY CASCADE")
        conn.execute("INSERT INTO users (email, password_hash) VALUES ('a@example.org', 'x')")
        yield conn


@pytest.fixture
def add_job(db, tmp_path):
    """A job of the given age with a file and a row in every table."""
    def add(days, state="done"):
        path = tmp_path / f"jane-doe-{state}-{days}.vcf"
        path.write_text("x")
        job = db.execute(
            "INSERT INTO jobs (user_id, filename, file_path, state, created_at) SELECT id, %s, %s, "
            "%s, now() - make_interval(days => %s) FROM users RETURNING id, user_id",
            (path.name, str(path), state, days),
        ).fetchone()
        ids = {"job": job["id"], "user": job["user_id"]}
        ids["variant"] = db.execute(
            "INSERT INTO variants (job_id, chrom, pos, ref, alt) "
            "VALUES (%(job)s, '17', 1, 'A', 'G') RETURNING id", ids,
        ).fetchone()["id"]
        for sql in (
            "annotations (variant_id) VALUES (%(variant)s)",
            "claims (job_id, variant_id, sentence) VALUES (%(job)s, %(variant)s, 'S')",
            "job_events (job_id, message) VALUES (%(job)s, 'm')",
            "chat_messages (job_id, user_id, role, content) VALUES (%(job)s, %(user)s, 'user', 'q')",
            "reports (job_id, markdown) VALUES (%(job)s, 'r')",
            "papers (pmid) VALUES (%(job)s)",
            "variant_papers (variant_id, paper_id) SELECT %(variant)s, id FROM papers",
        ):
            db.execute(f"INSERT INTO {sql}", ids)
        return job["id"], path
    return add


def _rows(db):
    return {table: db.execute(f"SELECT * FROM {table}").fetchall() for table in TABLES}


def test_only_the_old_file_goes_and_every_row_stays(db, add_job, caplog):
    new, new_file = add_job(6)
    old, old_file = add_job(8)
    before = _rows(db)
    assert all(before.values())
    with caplog.at_level(logging.INFO):
        assert delete_old_uploads(JobStore(URL)) == 1
        assert delete_old_uploads(JobStore(URL)) == 0  # nothing left to do in the next run
    assert not old_file.exists() and new_file.exists()
    assert _rows(db) == before
    assert str(old) in caplog.text and str(new) not in caplog.text
    assert "1 old uploads deleted" in caplog.text and "jane-doe" not in caplog.text


@pytest.mark.parametrize("state, deleted", [("running", 0), ("queued", 0), ("failed", 1)])
def test_the_file_of_an_active_job_is_never_deleted(db, add_job, state, deleted):
    _, path = add_job(30, state)
    before = _rows(db)
    assert delete_old_uploads(JobStore(URL)) == deleted
    assert path.exists() is not bool(deleted) and _rows(db) == before


def test_a_file_that_cannot_be_removed_does_not_stop_the_others(db, add_job, caplog, monkeypatch):
    _, locked = add_job(9)
    _, other = add_job(8)
    unlink = Path.unlink

    def fail_once(path, **kwargs):
        if path == locked:
            raise PermissionError(str(path))
        unlink(path, **kwargs)

    monkeypatch.setattr(Path, "unlink", fail_once)
    assert delete_old_uploads(JobStore(URL)) == 1
    assert locked.exists() and not other.exists()
    assert "PermissionError" in caplog.text and "jane-doe" not in caplog.text


def test_a_retry_during_the_cleanup_keeps_the_file(db, add_job):
    job, path = add_job(8, "failed")
    with ThreadPoolExecutor(1) as pool, JobStore(URL).connect() as retry:
        with retry.transaction():
            retry.execute("UPDATE jobs SET state = 'queued' WHERE id = %s", (job,))
            cleanup = pool.submit(delete_old_uploads, JobStore(URL))
            for _ in range(100):  # until the cleanup waits for the row lock of the retry
                if db.execute(
                    "SELECT 1 FROM pg_stat_activity WHERE datname = current_database() "
                    "AND wait_event_type = 'Lock'"
                ).fetchone():
                    break
                time.sleep(0.05)
            else:
                pytest.fail("the cleanup did not wait for the row lock")
        assert cleanup.result(10) == 0
    assert path.exists()


def test_old_files_without_a_job_go_but_nothing_else(db, tmp_path):
    old = time.time() - 8 * 86_400

    def put(name, when=old):
        path = tmp_path / name
        path.write_text("x")
        os.utime(path, (when, when))
        return path

    gone = [put(f"{uuid.uuid4()}.vcf"), put(f"{uuid.uuid4()}.vcf.gz"), tmp_path / "build-check-ab"]
    gone[2].mkdir()
    (gone[2] / "preview").write_text("x")
    os.utime(gone[2], (old, old))
    kept = [put(f"{uuid.uuid4()}.vcf", time.time()), put("notes.txt"), put("sample.vcf")]
    assert delete_old_uploads(JobStore(URL)) == 3
    assert not any(path.exists() for path in gone) and all(path.exists() for path in kept)


def test_the_worker_loop_runs_the_cleanup(monkeypatch, tmp_path):
    runs, polls = [], []
    monkeypatch.setattr(main, "HEARTBEAT_FILE", tmp_path / "beat")
    monkeypatch.setattr(main.signal, "signal", lambda *_: None)
    monkeypatch.setattr(main, "delete_old_uploads", runs.append)
    monkeypatch.setattr(main, "process_one", lambda *_: polls.append(1) or len(polls) < 3)
    monkeypatch.setattr(main._stop, "wait", lambda _seconds: main._stop.set())
    try:
        main.main()
    finally:
        main._stop.clear()
    assert len(polls) == 3 and len(runs) == 1  # at start, then only once per hour

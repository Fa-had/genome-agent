"""T-07 done-when: the stub pipeline moves a fake job from queued to done (needs Postgres)."""
import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config

import agents.pipeline as pipeline
from agents.state import STEPS
from worker.main import load_pipeline, process_one
from worker.store import JobStore

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture()
def db(monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    os.environ["DATABASE_URL"] = URL
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, job_events RESTART IDENTITY CASCADE")
        yield conn


def test_fake_job_goes_from_queued_to_done_through_all_steps(db):
    uid = db.execute("INSERT INTO users (email, password_hash) VALUES ('a@b.c','x') RETURNING id").fetchone()[0]
    jid = db.execute(
        "INSERT INTO jobs (user_id, filename, file_path) VALUES (%s,'demo.vcf','/x/demo.vcf') RETURNING id",
        (uid,),
    ).fetchone()[0]

    assert load_pipeline() is pipeline.run_job  # the worker picks up the real pipeline
    assert process_one(JobStore(URL), pipeline.run_job) is True

    state, step, sj = db.execute("SELECT state, step, state_json FROM jobs WHERE id=%s", (jid,)).fetchone()
    assert (state, step) == ("done", STEPS[-1])
    assert sj["report_ready"] is True
    steps_with_events = {r[0] for r in db.execute("SELECT step FROM job_events WHERE step IS NOT NULL")}
    assert steps_with_events == set(STEPS)

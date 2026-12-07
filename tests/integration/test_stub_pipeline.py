"""Gate-1 check: a queued job goes through all 8 steps to done (needs Postgres).

Steps 1-3 are real since T-12, so the job needs a real VCF. The detailed step tests are in
tests/integration/test_ingest_steps.py.
"""

import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config

import agents.pipeline as pipeline
from agents.state import STEPS
from tests.helpers_vcf import row, write_vcf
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


def test_fake_job_goes_from_queued_to_done_through_all_steps(db, tmp_path):
    vcf = write_vcf(tmp_path / "demo.vcf", [row(pos=100 + i) for i in range(5)])
    uid = db.execute(
        "INSERT INTO users (email, password_hash) VALUES ('a@b.c','x') RETURNING id"
    ).fetchone()[0]
    jid = db.execute(
        "INSERT INTO jobs (user_id, filename, file_path) VALUES (%s,'demo.vcf',%s) RETURNING id",
        (uid, str(vcf)),
    ).fetchone()[0]

    assert load_pipeline() is pipeline.run_job  # the worker picks up the real pipeline
    assert process_one(JobStore(URL), pipeline.run_job) is True

    state, step, sj = db.execute(
        "SELECT state, step, state_json FROM jobs WHERE id=%s", (jid,)
    ).fetchone()
    assert (state, step) == ("done", STEPS[-1])
    assert sj["report_ready"] is True
    steps_with_events = {
        r[0] for r in db.execute("SELECT step FROM job_events WHERE step IS NOT NULL")
    }
    assert steps_with_events == set(STEPS)

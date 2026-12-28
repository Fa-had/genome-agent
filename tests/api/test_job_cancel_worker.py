"""Cancel, then retry or delete, while the worker is inside a step. Fake steps and a fake AI."""

import asyncio
import uuid

import psycopg
import pytest
from pydantic import BaseModel

from agents import pipeline
from agents.state import STEPS
from agents.steps import ingest, report
from app.core.config import settings
from bio import annotation
from bio.annotation import annotate_job
from llm import client as llm
from tests.api.conftest import upload, vcf_bytes
from worker.main import process_one
from worker.store import JobLost, JobStore


class Answer(BaseModel):
    count: int


@pytest.fixture()
def ran(monkeypatch):
    """Replace every step by a fake; returns the names of the steps that ran."""
    names = []
    for name in STEPS:

        async def fake(state, ctx, name=name):
            names.append(name)
            return f"{name} finished"

        monkeypatch.setitem(pipeline.STEP_FUNCS, name, fake)
    return names


def run_worker():
    """The worker loop until the queue is empty."""
    while process_one(JobStore(settings.database_url), pipeline.run_job):
        pass


@pytest.mark.parametrize("then", ["nothing", "retry", "delete", "crash"])
def test_cancel_during_a_step_stops_the_run(user, db, ran, monkeypatch, then):
    jid = upload(user, vcf_bytes()).json()["id"]

    async def annotate(state, ctx):
        ran.append("annotate")
        if ran.count("annotate") == 1:
            assert user.post(f"/api/jobs/{jid}/cancel").status_code == 200
            if then == "retry":
                assert user.post(f"/api/jobs/{jid}/retry").status_code == 200
            elif then == "delete":
                assert user.delete(f"/api/jobs/{jid}").status_code == 204
            elif then == "crash":
                raise RuntimeError("the step broke after the cancel")
        return "annotate finished"

    monkeypatch.setitem(pipeline.STEP_FUNCS, "annotate", annotate)
    run_worker()

    if then == "delete":
        assert ran == STEPS[:4] and user.get(f"/api/jobs/{jid}").status_code == 404
        return
    job = user.get(f"/api/jobs/{jid}").json()
    messages = [m for (m,) in db.execute("SELECT message FROM job_events ORDER BY id")]
    if then == "retry":  # the old run stopped; the new one repeats the unfinished step once
        assert ran == STEPS[:4] + STEPS[3:]
        assert job["state"] == "done" and messages.count("job done") == 1
    else:
        assert ran == STEPS[:4]
        assert (job["state"], job["error"]) == ("failed", "Cancelled by you")
        assert job["step"] == STEPS[2] and messages[-1] == "Cancelled by you"


def test_no_new_ai_request_starts_after_cancel(user, db, ran, monkeypatch):
    jid = upload(user, vcf_bytes()).json()["id"]
    posts = []

    def post(*_args):  # the cancel arrives while the first request is on its way
        posts.append(1)
        assert user.post(f"/api/jobs/{jid}/cancel").status_code == 200
        return {
            "choices": [{"message": {"content": '{"count":2}'}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
        }

    async def explain(state, ctx):
        ran.append("explain")
        for n in range(3):
            await llm.complete_json(ctx.store, jid, Answer, system="Count", prompt=f"{jid} {n}")

    provider = llm.Provider(_env_file=None, name=f"fixture-{jid}", model="fake")
    monkeypatch.setattr(llm, "_providers", lambda: iter([provider]))
    monkeypatch.setattr(llm, "_post", post)
    monkeypatch.setitem(pipeline.STEP_FUNCS, "explain", explain)
    run_worker()

    job = user.get(f"/api/jobs/{jid}").json()
    assert len(posts) == 1 and ran[-1] == "explain"
    assert (job["state"], job["error"]) == ("failed", "Cancelled by you")
    # The request that was already sent is still counted, with its real tokens.
    assert (job["llm_requests"], job["tokens_in"], job["tokens_out"]) == (1, 5, 2)
    # The request that was stopped does not use up the provider's tokens of today.
    daily = db.execute(
        "SELECT response FROM api_cache WHERE key LIKE %s", (f"llm:provider:fixture-{jid}:20%",)
    ).fetchone()[0]
    assert daily["tokens"] == 7


def test_an_old_run_cannot_write_after_a_new_claim(user, db):
    """Both runs have the same worker id: a restarted container can get the same host and pid."""
    jid = upload(user, vcf_bytes()).json()["id"]
    old, new = (JobStore(settings.database_url, worker_id="same") for _ in range(2))
    assert old.claim_next()
    db.execute("UPDATE jobs SET heartbeat_at = now() - interval '1 hour'")
    assert new.claim_next()

    assert not old.heartbeat(jid) and not old.complete(jid) and not old.fail(jid, "old")
    with pytest.raises(JobLost):
        old.save_progress(jid, "rank", {})
    with pytest.raises(JobLost):
        old.add_usage(jid, requests=1)
    assert user.get(f"/api/jobs/{jid}").json()["state"] == "running"
    assert new.heartbeat(jid) and new.complete(jid)


def test_a_cancel_ends_a_long_wait_for_the_ai_limit(user, db, ran, monkeypatch):
    jid = upload(user, vcf_bytes()).json()["id"]
    waits, posts = [], []

    def post(*_args):
        posts.append(1)
        raise llm._HTTPFailure(429, 60)

    def sleep(seconds):  # the cancel arrives during the first part of the wait
        waits.append(seconds)
        assert user.post(f"/api/jobs/{jid}/cancel").status_code == 200

    async def explain(state, ctx):
        await llm.complete_json(ctx.store, jid, Answer, system="Count", prompt=jid)

    provider = llm.Provider(_env_file=None, name=f"fixture-{jid}", model="fake")
    monkeypatch.setattr(llm, "_providers", lambda: iter([provider]))
    monkeypatch.setattr(llm, "_post", post)
    monkeypatch.setattr(llm, "sleep", sleep)
    monkeypatch.setitem(pipeline.STEP_FUNCS, "explain", explain)
    run_worker()

    assert waits == [llm.CANCEL_CHECK_SECONDS] and len(posts) == 1
    assert user.get(f"/api/jobs/{jid}").json()["error"] == "Cancelled by you"


def test_delete_while_the_file_is_read_is_not_logged_as_an_error(user, monkeypatch, caplog):
    jid = upload(user, vcf_bytes()).json()["id"]
    parse = ingest.parse_vcf

    def parse_then_delete(path):
        parsed = parse(path)
        assert user.post(f"/api/jobs/{jid}/cancel").status_code == 200
        assert user.delete(f"/api/jobs/{jid}").status_code == 204
        return parsed

    monkeypatch.setattr(ingest, "parse_vcf", parse_then_delete)
    with caplog.at_level("INFO", logger="worker"):
        run_worker()
    assert "this run stopped" in caplog.text
    assert not [record for record in caplog.records if record.levelname == "ERROR"]


SAVES = {
    "read_vcf": lambda store, state, ctx: asyncio.run(ingest.read_vcf(state, ctx)),
    "detect_build": lambda store, state, ctx: asyncio.run(ingest.detect_build_step(state, ctx)),
    "qc_filter": lambda store, state, ctx: asyncio.run(ingest.qc_filter_step(state, ctx)),
    "annotate": lambda store, state, ctx: annotate_job(store, uuid.UUID(state.job_id), "GRCh38"),
    "rank": lambda store, state, ctx: asyncio.run(pipeline.rank(state, ctx)),
    "papers": lambda store, state, ctx: pipeline._save_papers(store, state.job_id, []),
    "explain": lambda store, state, ctx: pipeline._save_claims(store, state.job_id, []),
    "verdicts": lambda store, state, ctx: pipeline._save_verdicts(store, state.job_id, []),
    "report": lambda store, state, ctx: report.save_report(store, state.job_id, "old"),
}


@pytest.mark.parametrize("step", SAVES)
def test_an_old_run_cannot_save_the_results_of_a_step(user, db, monkeypatch, step):
    """A worker that hangs loses its job; when it wakes up, a second worker is on that job."""
    monkeypatch.setattr(annotation, "cached_call", lambda *_: {})
    assert upload(user, vcf_bytes()).status_code == 202
    old, new = (JobStore(settings.database_url, worker_id=name) for name in ("old", "new"))
    job = old.claim_next()
    state = pipeline._load_state(job)
    asyncio.run(ingest.read_vcf(state, pipeline.StepContext(job, old)))
    db.execute("UPDATE jobs SET heartbeat_at = now() - interval '1 hour'")
    assert new.claim_next()

    with pytest.raises(JobLost):
        SAVES[step](old, state, pipeline.StepContext(job, old))
    SAVES[step](new, state, pipeline.StepContext(job, new))  # the owner still can


def test_a_cancel_waits_until_the_results_are_saved(user, db):
    jid = upload(user, vcf_bytes()).json()["id"]
    store = JobStore(settings.database_url)
    assert store.claim_next()
    with store.writing(jid):
        store.add_event(jid, None, "events can still be written")
        db.execute("SET lock_timeout = '200ms'")
        with pytest.raises(psycopg.errors.LockNotAvailable):
            db.execute("UPDATE jobs SET state = 'failed' WHERE id = %s", (jid,))
        db.execute("RESET lock_timeout")
    assert user.post(f"/api/jobs/{jid}/cancel").status_code == 200

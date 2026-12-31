"""Worker loop (T-06): claim a job from Postgres, run the pipeline, keep a heartbeat.

The pipeline is plugged in from agents/pipeline.py (T-07, Rimon). Contract:
    def run_job(job: dict, store: JobStore) -> None   # may also be `async def`
`job` has: id, user_id, file_path, params, step, state_json, attempts.
A resumed job arrives with step/state_json from the last save_progress call.
Until agents/pipeline.py exists, a stub marks the job done.
"""

import asyncio
import inspect
import logging
import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path

import psycopg

from app.core.config import settings
from worker.cleanup import delete_old_uploads
from worker.store import JobLost, JobStore

log = logging.getLogger("worker")
HEARTBEAT_FILE = Path("/tmp/worker_heartbeat")  # read by the container healthcheck
UNEXPECTED = (
    "Something unexpected stopped the job. Please retry it. If it stops again, report the job ID."
)
_stop = threading.Event()


def stub_run_job(job: dict, store: JobStore) -> None:
    store.add_event(job["id"], "stub", "picked up by the worker (no pipeline installed yet)")


def load_pipeline() -> Callable:
    try:
        from agents.pipeline import run_job

        return run_job
    except ImportError as exc:
        log.warning("agents.pipeline.run_job not available (%s); using stub", exc)
        return stub_run_job


def _beat(store: JobStore, job_id, stop: threading.Event) -> None:
    while not stop.wait(settings.worker_heartbeat_seconds):
        try:
            if not store.heartbeat(job_id):
                log.warning("job %s is no longer ours; this run stops soon", job_id)
            HEARTBEAT_FILE.touch()
        except psycopg.Error as exc:
            log.warning("heartbeat failed: %s", exc)


def execute(job: dict, store: JobStore, run_job: Callable) -> None:
    """Run one claimed job. Any exception marks the job failed; a hard crash is re-claimed."""
    stop = threading.Event()
    beat = threading.Thread(target=_beat, args=(store, job["id"], stop), daemon=True)
    beat.start()
    try:
        store.add_event(job["id"], None, f"job started (attempt {job['attempts']})")
        if inspect.iscoroutinefunction(run_job):
            asyncio.run(run_job(job, store))
        else:
            run_job(job, store)
        if not store.complete(job["id"]):
            raise JobLost(job["id"])
        store.add_event(job["id"], None, "job done")
    except JobLost:
        log.info("job %s was cancelled, deleted or claimed again; this run stopped", job["id"])
    except Exception as exc:
        log.exception("job %s failed", job["id"])
        # Errors with a user_message (JobFailed) are written for the user. The text of any
        # other can hold SQL or rows of the file, so that stays in the log above.
        message = getattr(exc, "user_message", None) or UNEXPECTED
        if store.fail(job["id"], message):
            store.add_event(job["id"], None, f"job failed: {message}", level="error")
    finally:
        stop.set()


def process_one(store: JobStore, run_job: Callable) -> bool:
    """Claim and run one job. Returns False when the queue is empty."""
    store.fail_exhausted()
    job = store.claim_next()
    if job is None:
        return False
    log.info("claimed job %s (attempt %s)", job["id"], job["attempts"])
    execute(job, store, run_job)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, lambda *_: _stop.set())
    signal.signal(signal.SIGINT, lambda *_: _stop.set())
    store, run_job = JobStore(), load_pipeline()
    log.info("worker started as %s", store.worker_id)
    next_cleanup = time.monotonic()  # the first one runs at start, so restarts cannot skip it
    while not _stop.is_set():
        HEARTBEAT_FILE.touch()
        try:
            if time.monotonic() >= next_cleanup:
                delete_old_uploads(store)
                next_cleanup = time.monotonic() + settings.cleanup_every_seconds
            busy = process_one(store, run_job)
        except psycopg.Error as exc:  # DB not ready or tables not migrated yet
            log.warning("database not ready: %s", exc)
            busy = False
        if not busy:
            _stop.wait(settings.worker_poll_seconds)
    log.info("worker stopped")


if __name__ == "__main__":
    main()

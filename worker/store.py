"""Job queue on Postgres (T-06). One short connection per call: simple and thread-safe."""

import os
import socket
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.core.config import settings

WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"

# Claim the oldest queued job, or a running job whose worker stopped sending heartbeats
# (crashed). SKIP LOCKED means two workers never take the same row.
CLAIM_SQL = """
UPDATE jobs SET state = 'running', locked_by = %(wid)s, heartbeat_at = now(),
       started_at = COALESCE(started_at, now()), attempts = attempts + 1, updated_at = now()
WHERE id = (
    SELECT id FROM jobs
    WHERE attempts < %(max)s
      AND (state = 'queued'
           OR (state = 'running' AND heartbeat_at < now() - make_interval(secs => %(stale)s)))
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING id, user_id, file_path, params, step, state_json, attempts
"""

# A job that crashed the worker too many times is not retried forever.
FAIL_EXHAUSTED_SQL = """
UPDATE jobs SET state = 'failed', error = 'worker stopped too many times',
       finished_at = now(), updated_at = now()
WHERE state = 'running' AND attempts >= %(max)s
  AND heartbeat_at < now() - make_interval(secs => %(stale)s)
RETURNING id
"""


# Cancel and retry clear locked_by and a new claim replaces it, so an old run matches no row.
OWNED = "id = %s AND locked_by = %s AND state = 'running'"


class JobLost(Exception):
    """The job was cancelled, deleted or claimed again: this run must stop and write nothing more."""


class JobStore:
    """What the pipeline (agents/pipeline.py) uses: save_progress, add_event, count_usage."""

    def __init__(
        self,
        url: str | None = None,
        worker_id: str = WORKER_ID,
        stale_seconds: int | None = None,
        max_attempts: int | None = None,
    ):
        self.url = url or settings.database_url
        self.worker_id = worker_id
        self.run_id: str | None = None  # new for every claim; stays None in the chat's store
        self.stale = stale_seconds if stale_seconds is not None else settings.job_stale_seconds
        self.max_attempts = max_attempts if max_attempts is not None else settings.job_max_attempts

    def _conn(self) -> psycopg.Connection:
        return psycopg.connect(self.url, autocommit=True, row_factory=dict_row)

    def connect(self) -> psycopg.Connection:
        """A short-lived connection for pipeline steps: `with store.connect() as conn:`.
        It is in autocommit mode; use `with conn.transaction():` when several writes must go together."""
        return self._conn()

    @contextmanager
    def writing(self, job_id) -> Iterator[psycopg.Connection]:
        """One transaction for the results of a step. Raises JobLost if the job is no longer ours.

        The lock makes a cancel, a delete or a new claim wait for the commit, so an old run can
        never write over the results of a new one."""
        owned, args = (OWNED, (job_id, self.run_id)) if self.run_id else ("id = %s", (job_id,))
        with self._conn() as c, c.transaction():
            # NO KEY: job_events rows can still be added meanwhile.
            if not c.execute(f"SELECT 1 FROM jobs WHERE {owned} FOR NO KEY UPDATE", args).fetchone():
                raise JobLost(job_id)
            yield c

    def claim_next(self) -> dict[str, Any] | None:
        self.run_id = f"{self.worker_id}:{uuid.uuid4().hex[:8]}"
        with self._conn() as c:
            return c.execute(
                CLAIM_SQL, {"wid": self.run_id, "max": self.max_attempts, "stale": self.stale}
            ).fetchone()

    def fail_exhausted(self) -> int:
        with self._conn() as c:
            rows = c.execute(
                FAIL_EXHAUSTED_SQL, {"max": self.max_attempts, "stale": self.stale}
            ).fetchall()
        return len(rows)

    def heartbeat(self, job_id) -> bool:
        """False means this run lost the job (see JobLost)."""
        with self._conn() as c:
            cur = c.execute(
                f"UPDATE jobs SET heartbeat_at = now() WHERE {OWNED}", (job_id, self.run_id)
            )
            return cur.rowcount == 1

    def check_owned(self, job_id) -> None:
        """Raises JobLost if this run lost the job. For a long wait in the middle of a step."""
        if self.run_id and not self.heartbeat(job_id):
            raise JobLost(job_id)

    def save_progress(self, job_id, step: str, state: dict) -> None:
        """Call after EVERY step so a crashed job resumes from here (X-06).

        Raises JobLost when the job is no longer ours, so the next step does not start."""
        with self._conn() as c:
            cur = c.execute(
                "UPDATE jobs SET step = %s, state_json = %s, heartbeat_at = now(), "
                f"updated_at = now() WHERE {OWNED}",
                (step, Jsonb(state), job_id, self.run_id),
            )
        if cur.rowcount == 0:
            raise JobLost(job_id)

    def add_event(self, job_id, step: str | None, message: str, level: str = "info") -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO job_events (job_id, step, level, message) VALUES (%s, %s, %s, %s)",
                (job_id, step, level, message),
            )

    def add_usage(self, job_id, requests: int = 0, tokens_in: int = 0, tokens_out: int = 0) -> None:
        """The LLM client counts each request here just before it sends it, so JobLost stops it.

        Corrections (requests <= 0) are always saved: that request was already sent."""
        with self._conn() as c:
            must_own = requests > 0 and self.run_id is not None
            cur = c.execute(
                "UPDATE jobs SET llm_requests = llm_requests + %s, tokens_in = tokens_in + %s, "
                f"tokens_out = tokens_out + %s WHERE {OWNED if must_own else 'id = %s'}",
                (requests, tokens_in, tokens_out, job_id, *([self.run_id] if must_own else [])),
            )
        if must_own and cur.rowcount == 0:
            raise JobLost(job_id)

    def complete(self, job_id) -> bool:
        """False: the job is no longer ours and nothing was written. The same for fail()."""
        with self._conn() as c:
            cur = c.execute(
                "UPDATE jobs SET state = 'done', finished_at = now(), updated_at = now(), "
                f"error = NULL WHERE {OWNED}",
                (job_id, self.run_id),
            )
            return cur.rowcount == 1

    def fail(self, job_id, error: str) -> bool:
        with self._conn() as c:
            cur = c.execute(
                "UPDATE jobs SET state = 'failed', error = %s, finished_at = now(), "
                f"updated_at = now() WHERE {OWNED}",
                (error[:2000], job_id, self.run_id),
            )
            return cur.rowcount == 1

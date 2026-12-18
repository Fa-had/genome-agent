"""Job queue on Postgres (T-06). One short connection per call: simple and thread-safe."""

import os
import socket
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
        self.stale = stale_seconds if stale_seconds is not None else settings.job_stale_seconds
        self.max_attempts = max_attempts if max_attempts is not None else settings.job_max_attempts

    def _conn(self) -> psycopg.Connection:
        return psycopg.connect(self.url, autocommit=True, row_factory=dict_row)

    def connect(self) -> psycopg.Connection:
        """A short-lived connection for pipeline steps: `with store.connect() as conn:`.
        It is in autocommit mode; use `with conn.transaction():` when several writes must go together."""
        return self._conn()

    def claim_next(self) -> dict[str, Any] | None:
        with self._conn() as c:
            return c.execute(
                CLAIM_SQL, {"wid": self.worker_id, "max": self.max_attempts, "stale": self.stale}
            ).fetchone()

    def fail_exhausted(self) -> int:
        with self._conn() as c:
            rows = c.execute(
                FAIL_EXHAUSTED_SQL, {"max": self.max_attempts, "stale": self.stale}
            ).fetchall()
        return len(rows)

    def heartbeat(self, job_id) -> bool:
        """False means this worker lost the job (someone else re-claimed it)."""
        with self._conn() as c:
            cur = c.execute(
                "UPDATE jobs SET heartbeat_at = now() WHERE id = %s AND locked_by = %s",
                (job_id, self.worker_id),
            )
            return cur.rowcount == 1

    def save_progress(self, job_id, step: str, state: dict) -> None:
        """Call after EVERY step so a crashed job resumes from here (X-06)."""
        with self._conn() as c:
            c.execute(
                "UPDATE jobs SET step = %s, state_json = %s, heartbeat_at = now(), "
                "updated_at = now() WHERE id = %s",
                (step, Jsonb(state), job_id),
            )

    def add_event(self, job_id, step: str | None, message: str, level: str = "info") -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO job_events (job_id, step, level, message) VALUES (%s, %s, %s, %s)",
                (job_id, step, level, message),
            )

    def add_usage(self, job_id, requests: int = 0, tokens_in: int = 0, tokens_out: int = 0) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE jobs SET llm_requests = llm_requests + %s, tokens_in = tokens_in + %s, "
                "tokens_out = tokens_out + %s WHERE id = %s",
                (requests, tokens_in, tokens_out, job_id),
            )

    def complete(self, job_id) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE jobs SET state = 'done', finished_at = now(), updated_at = now(), "
                "error = NULL WHERE id = %s",
                (job_id,),
            )

    def fail(self, job_id, error: str) -> None:
        with self._conn() as c:
            c.execute(
                "UPDATE jobs SET state = 'failed', error = %s, finished_at = now(), "
                "updated_at = now() WHERE id = %s",
                (error[:2000], job_id),
            )

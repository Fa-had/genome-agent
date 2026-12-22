"""Delete the uploaded files of old jobs (X-07). The worker runs this between two jobs."""

import logging
from pathlib import Path

import psycopg

from app.core.config import settings
from worker.store import JobStore

log = logging.getLogger("worker")

# A queued job still needs its file, for example after a retry.
_OLD = "state NOT IN ('queued', 'running') AND created_at < now() - make_interval(days => %s)"


def delete_old_uploads(store: JobStore) -> int:
    """Delete the files of finished and failed jobs after the retention time. Returns how many.

    Only the file goes: the job with its results, report and chat stays.
    """
    days, deleted = settings.upload_retention_days, 0
    with store.connect() as conn:
        rows = conn.execute(f"SELECT id, file_path FROM jobs WHERE {_OLD}", (days,)).fetchall()
        for job_id, path in [(row["id"], Path(row["file_path"])) for row in rows]:
            try:
                if not path.exists():  # removed by an earlier run
                    continue
                with conn.transaction():
                    # Checked again under a lock, so a retry cannot queue the job meanwhile.
                    if not conn.execute(
                        f"SELECT 1 FROM jobs WHERE id = %s AND {_OLD} FOR UPDATE", (job_id, days)
                    ).fetchone():
                        continue
                    path.unlink(missing_ok=True)
                deleted += 1
                log.info("cleanup: deleted the upload of job %s", job_id)
            except (psycopg.Error, OSError) as exc:
                # Only the type: the text of an OSError holds the path. The next run tries again.
                log.error("cleanup: upload of job %s not deleted: %s", job_id, type(exc).__name__)
    log.info("cleanup: %d old uploads deleted", deleted)
    return deleted

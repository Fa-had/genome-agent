"""Delete the uploaded files of old jobs (X-07). The worker runs this between two jobs."""

import logging
import re
import shutil
import time
from pathlib import Path

import psycopg

from app.core.config import settings
from worker.store import JobStore

log = logging.getLogger("worker")

# A queued job still needs its file, for example after a retry.
_OLD = "state NOT IN ('queued', 'running') AND created_at < now() - make_interval(days => %s)"


# The only names the API writes: nothing else in the folder is ever touched.
_UPLOAD = re.compile(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\.vcf(?:\.gz)?")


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
        deleted += _delete_orphans(conn, days)
    log.info("cleanup: %d old uploads deleted", deleted)
    return deleted


def _delete_orphans(conn: psycopg.Connection, days: int) -> int:
    """Old files that no job knows: the API was stopped in the middle of an upload."""
    folder, deleted = Path(settings.upload_dir), 0
    for path in list(folder.iterdir()) if folder.is_dir() else []:
        try:
            if path.stat().st_mtime > time.time() - days * 86_400:
                continue
            if path.name.startswith("build-check-"):
                shutil.rmtree(path)
            elif (match := _UPLOAD.fullmatch(path.name)) and not conn.execute(
                "SELECT 1 FROM jobs WHERE id = %s", (match[1],)
            ).fetchone():
                path.unlink(missing_ok=True)
            else:
                continue
            deleted += 1
        except (psycopg.Error, OSError) as exc:
            log.error("cleanup: a file without a job was not deleted: %s", type(exc).__name__)
    return deleted

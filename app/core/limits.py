"""Upload size (FR-01) and per-user limits (X-05).

Oversized uploads are stopped while the body is still arriving. Without this, the server would first copy a multi-gigabyte upload to disk and only then
notice it is too big. The exact 50 MB check on the file itself is in app/api/jobs.py.
"""

import uuid

import psycopg
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings
from app.core.errors import ApiError, error_response

SLACK = 1024 * 1024  # room for the multipart envelope and the small form fields


def too_large() -> ApiError:
    return ApiError(413, "FILE_TOO_LARGE", f"The file is larger than {settings.max_upload_mb:g} MB")


def _lock_user(db: psycopg.Connection, user_id: uuid.UUID) -> None:
    """Requests of one user that count and then insert wait here for each other."""
    db.execute("SELECT 1 FROM users WHERE id = %s FOR NO KEY UPDATE", (user_id,))


def check_job_limit(db: psycopg.Connection, user_id: uuid.UUID) -> None:
    """429 if the user already has the most jobs allowed at once. A queued job counts too.

    Call it in the transaction that queues the job, so two uploads at the same moment cannot
    both take the last place.
    """
    _lock_user(db, user_id)
    active = db.execute(
        "SELECT count(*) AS n FROM jobs WHERE user_id = %s AND state IN ('queued', 'running')",
        (user_id,),
    ).fetchone()["n"]
    if active >= (most := settings.max_running_jobs_per_user):
        message = f"You can have {most} jobs queued or running at a time. Wait until one finishes."
        raise ApiError(429, "RATE_LIMITED", message)


def check_chat_limit(db: psycopg.Connection, user_id: uuid.UUID) -> None:
    """429 if the user asked the most questions allowed in the last 60 minutes, over all jobs.

    Call it in the transaction that saves the question, for the same reason as check_job_limit.
    """
    _lock_user(db, user_id)
    asked = db.execute(
        "SELECT count(*) AS n FROM chat_messages WHERE user_id = %s AND role = 'user' "
        "AND created_at > now() - interval '1 hour'",
        (user_id,),
    ).fetchone()["n"]
    if asked >= (most := settings.chat_limit_per_hour):
        message = f"You can ask {most} questions per hour. Please try again later."
        raise ApiError(429, "RATE_LIMITED", message)


class UploadSizeLimit:
    def __init__(self, app: ASGIApp, path: str = "/api/jobs"):
        self.app, self.path = app, path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != self.path:
            return await self.app(scope, receive, send)

        limit = settings.max_upload_bytes + SLACK
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            exc = too_large()
            return await error_response(exc.status_code, exc.code, exc.message)(
                scope, receive, send
            )

        received = 0

        async def counting_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:  # no Content-Length, or a lying one
                    raise too_large()
            return message

        await self.app(scope, counting_receive, send)

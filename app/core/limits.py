"""Body size (FR-01) and per-user limits (X-05).

An oversized body is stopped while it is still arriving. Without this, the server would first copy
a multi-gigabyte upload to disk and only then notice it is too big. The exact 50 MB check on the
file itself is in app/api/jobs.py.
"""

import hashlib
import re
import uuid
from collections.abc import Callable

import psycopg
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings
from app.core.errors import ApiError, error_response

SLACK = 1024 * 1024  # room for the multipart envelope and the small form fields
MAX_QUESTION_BYTES = 64 * 1024  # a 500 character question fits many times


def too_large() -> ApiError:
    return ApiError(413, "FILE_TOO_LARGE", f"The file is larger than {settings.max_upload_mb:g} MB")


def question_too_large() -> ApiError:
    return ApiError(422, "VALIDATION_ERROR", "Invalid value for body.question")


def fasta_too_large() -> ApiError:
    return ApiError(413, "FILE_TOO_LARGE", "The files are too large. The limit is 1 MB per file")


def check_job_limit(db: psycopg.Connection, user_id: uuid.UUID) -> None:
    """429 if the user already has the most jobs allowed at once. A queued job counts too.

    Call it in the transaction that queues the job: the lock on the user makes two uploads at the
    same moment wait for each other, so both cannot take the last place.
    """
    db.execute("SELECT 1 FROM users WHERE id = %s FOR NO KEY UPDATE", (user_id,))
    active = db.execute(
        "SELECT count(*) AS n FROM jobs WHERE user_id = %s AND state IN ('queued', 'running')",
        (user_id,),
    ).fetchone()["n"]
    if active >= (most := settings.max_running_jobs_per_user):
        message = f"You can have {most} jobs queued or running at a time. Wait until one finishes."
        raise ApiError(429, "RATE_LIMITED", message)


def check_chat_limit(db: psycopg.Connection, user_id: uuid.UUID) -> None:
    """429 while another question is being answered, or after the most questions in 60 minutes.

    One answer at a time: AI calls run in a small thread pool, so one user could block the chat of
    everyone else. The lock belongs to the connection. It ends with end_question(), or when the
    connection closes, for example because the page was closed.
    """
    locked = db.execute(
        "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS ok", (f"chat:{user_id}",)
    ).fetchone()["ok"]
    if not locked:
        message = "Wait for the answer to your last question first."
        raise ApiError(429, "RATE_LIMITED", message, reason="busy")
    asked = db.execute(
        "SELECT count(*) AS n FROM chat_messages WHERE user_id = %s AND role = 'user' "
        "AND created_at > now() - interval '1 hour'",
        (user_id,),
    ).fetchone()["n"]
    if asked >= (most := settings.chat_limit_per_hour):
        message = f"You can ask {most} questions per hour. Please try again later."
        raise ApiError(429, "RATE_LIMITED", message, reason="hourly_limit")


def _login_key(email: str) -> str:
    return "login:" + hashlib.sha256(email.encode()).hexdigest()  # no email address in the cache


def check_login_limit(db: psycopg.Connection, email: str) -> None:
    """Count a login try, and 429 after too many for one email address, known or not.

    Counted before the password is checked, so many tries at once cannot pass the limit. The wait
    is over a fixed time after the first try: more tries do not make it longer. Per address, not
    per computer: behind the website every request comes from the same one.
    """
    db.execute("DELETE FROM api_cache WHERE key LIKE 'login:%' AND expires_at <= now()")
    tries = db.execute(
        "INSERT INTO api_cache (key, response, expires_at) "
        "VALUES (%s, '1', now() + make_interval(mins => %s)) "
        "ON CONFLICT (key) DO UPDATE SET response = to_jsonb(api_cache.response::int + 1) "
        "RETURNING response::int AS n, ceil(extract(epoch FROM expires_at - now()) / 60)::int AS wait",
        (_login_key(email), settings.login_window_minutes),
    ).fetchone()
    if tries["n"] > settings.login_tries:
        minutes = max(tries["wait"], 1)
        message = (
            f"Too many wrong passwords. Try again in {minutes} minute{'s' if minutes > 1 else ''}."
        )
        raise ApiError(429, "RATE_LIMITED", message)


def end_login_limit(db: psycopg.Connection, email: str) -> None:
    """The password was right: forget the wrong tries."""
    db.execute("DELETE FROM api_cache WHERE key = %s", (_login_key(email),))


def end_question(db: psycopg.Connection, user_id: uuid.UUID) -> None:
    db.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (f"chat:{user_id}",))


class BodySizeLimit:
    """For POST requests whose whole path matches the regex `path`. No `limit`: the upload limit."""

    def __init__(
        self,
        app: ASGIApp,
        path: str,
        limit: int | None = None,
        error: Callable[[], ApiError] = too_large,
    ):
        self.app, self.path, self.limit, self.error = app, re.compile(path), limit, error

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or not self.path.fullmatch(scope["path"])
        ):
            return await self.app(scope, receive, send)

        limit = self.limit or settings.max_upload_bytes + SLACK
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            exc = self.error()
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
                    raise self.error()
            return message

        await self.app(scope, counting_receive, send)

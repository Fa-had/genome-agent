import uuid
from typing import Annotated

import psycopg
from fastapi import Depends, Request

from app.core.config import settings
from app.core.db import get_db
from app.core.errors import ApiError
from app.core.security import decode_token

Database = Annotated[psycopg.Connection, Depends(get_db)]


def current_user(request: Request, db: Database) -> dict:
    """The logged-in user, from the httpOnly cookie. 401 NOT_AUTHENTICATED otherwise."""
    token = request.cookies.get(settings.cookie_name)
    sub = decode_token(token) if token else None
    try:
        user_id = uuid.UUID(sub) if sub else None
    except ValueError:
        user_id = None
    user = (
        db.execute("SELECT id, email FROM users WHERE id = %s", (user_id,)).fetchone()
        if user_id
        else None
    )
    if user is None:
        raise ApiError(401, "NOT_AUTHENTICATED", "Log in first")
    return user


CurrentUser = Annotated[dict, Depends(current_user)]


def owned_job(job_id: uuid.UUID, user: CurrentUser, db: Database) -> dict:
    """Use on EVERY /api/jobs/{id}/* route (X-03): 404 if missing, 403 NOT_OWNER if someone else's."""
    job = db.execute("SELECT * FROM jobs WHERE id = %s", (job_id,)).fetchone()
    if job is None:
        raise ApiError(404, "NOT_FOUND", "Job not found")
    if job["user_id"] != user["id"]:
        raise ApiError(403, "NOT_OWNER", "This job belongs to another user")
    return job


OwnedJob = Annotated[dict, Depends(owned_job)]

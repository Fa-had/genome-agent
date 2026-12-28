import re
import uuid

import psycopg
from fastapi import APIRouter, Response
from pydantic import BaseModel

from app.api.deps import CurrentUser, Database
from app.core.config import settings
from app.core.errors import ApiError, ErrorResponse
from app.core.limits import check_login_limit, end_login_limit
from app.core.security import MAX_PASSWORD_BYTES, create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Credentials(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: uuid.UUID
    email: str


def _set_cookie(response: Response, user_id: uuid.UUID) -> None:
    response.set_cookie(
        settings.cookie_name,
        create_token(str(user_id)),
        max_age=settings.jwt_expire_minutes * 60,
        httponly=True,  # JavaScript cannot read it
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.post(
    "/register",
    response_model=UserOut,
    status_code=201,
    responses={400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def register(body: Credentials, response: Response, db: Database):
    email = body.email.strip().lower()
    if not _EMAIL.match(email) or len(email) > 254:
        raise ApiError(400, "INVALID_INPUT", "Enter a valid email address")
    if not 8 <= len(body.password.encode()) <= MAX_PASSWORD_BYTES:
        raise ApiError(
            400, "INVALID_INPUT", f"The password must be 8 to {MAX_PASSWORD_BYTES} bytes long"
        )
    try:
        user = db.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING id, email",
            (email, hash_password(body.password)),
        ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise ApiError(409, "EMAIL_TAKEN", "An account with this email already exists") from None
    _set_cookie(response, user["id"])
    return user


@router.post(
    "/login",
    response_model=UserOut,
    responses={401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
def login(body: Credentials, response: Response, db: Database):
    email = body.email.strip().lower()
    check_login_limit(db, email)
    row = db.execute(
        "SELECT id, email, password_hash FROM users WHERE email = %s", (email,)
    ).fetchone()
    # same answer for an unknown email and a wrong password
    if not verify_password(body.password, row["password_hash"] if row else None):
        raise ApiError(401, "INVALID_CREDENTIALS", "Wrong email or password")
    end_login_limit(db, email)
    _set_cookie(response, row["id"])
    return {"id": row["id"], "email": row["email"]}


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(settings.cookie_name, path="/")


@router.get("/me", response_model=UserOut, responses={401: {"model": ErrorResponse}})
def me(user: CurrentUser):
    return user

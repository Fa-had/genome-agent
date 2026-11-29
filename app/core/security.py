import datetime as dt

import bcrypt
import jwt

from app.core.config import settings

MAX_PASSWORD_BYTES = 72  # bcrypt ignores everything after 72 bytes, so we refuse longer passwords
_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt())


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str | None) -> bool:
    """Always does one bcrypt check, so an unknown email takes as long as a wrong password."""
    try:
        return (
            bcrypt.checkpw(password.encode(), hashed.encode() if hashed else _DUMMY_HASH)
            and hashed is not None
        )
    except ValueError:
        return False


def create_token(user_id: str) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": user_id,
        "iat": now,
        "exp": now + dt.timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> str | None:
    try:
        sub = jwt.decode(
            token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]}
        )["sub"]
    except jwt.PyJWTError:
        return None
    return sub if isinstance(sub, str) else None

import os
from pathlib import Path
from typing import Literal

import psycopg
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.config import settings

router = APIRouter()


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    database: bool
    uploads: bool


def check_db() -> bool:
    try:
        with psycopg.connect(settings.database_url, connect_timeout=3) as conn:
            conn.execute("SELECT 1")
        return True
    except psycopg.Error:
        return False


def check_uploads() -> bool:
    try:
        path = Path(settings.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return os.access(path, os.W_OK)
    except (OSError, ValueError):
        return False


@router.get("/health", response_model=Health, responses={503: {"model": Health}})
def health() -> JSONResponse:
    db, uploads = check_db(), check_uploads()
    ok = db and uploads
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "degraded", "database": db, "uploads": uploads},
    )

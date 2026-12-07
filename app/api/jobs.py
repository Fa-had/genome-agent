import datetime as dt
import uuid
from decimal import Decimal
from pathlib import Path

import psycopg
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import BaseModel

from agents.state import STEPS
from app.api.deps import current_user, owned_job
from app.core.config import settings
from app.core.db import get_db
from app.core.errors import ApiError, ErrorResponse
from app.core.limits import too_large
from bio.vcf import VcfError, check_upload_file, parse_vcf

router = APIRouter(prefix="/jobs", tags=["jobs"])
_ERRORS = {
    400: {"model": ErrorResponse},
    401: {"model": ErrorResponse},
    413: {"model": ErrorResponse},
}
_JOB_ERRORS = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
}
_STATUS_FOR_CODE = {"INVALID_VCF": 400, "FILE_TOO_LARGE": 413, "UNSUPPORTED_BUILD": 400}


class JobOut(BaseModel):
    id: uuid.UUID
    filename: str
    state: str  # queued | running | done | failed
    step: str | None  # last completed pipeline step
    steps_done: int
    steps_total: int
    genome_build: str | None
    error: str | None
    llm_requests: int
    tokens_in: int
    tokens_out: int
    cost_usd: float
    created_at: dt.datetime
    started_at: dt.datetime | None
    finished_at: dt.datetime | None


class EventOut(BaseModel):
    id: int
    step: str | None
    level: str
    message: str
    created_at: dt.datetime


class EventsOut(BaseModel):
    events: list[EventOut]
    state: str
    step: str | None
    steps_done: int
    steps_total: int
    error: str | None


def _steps_done(job: dict) -> int:
    if job["state"] == "done":
        return len(STEPS)
    return STEPS.index(job["step"]) + 1 if job["step"] in STEPS else 0


def job_out(job: dict) -> JobOut:
    cost = job["cost_usd"]
    return JobOut(
        **{
            k: job[k]
            for k in (
                "id",
                "filename",
                "state",
                "step",
                "genome_build",
                "error",
                "llm_requests",
                "tokens_in",
                "tokens_out",
                "created_at",
                "started_at",
                "finished_at",
            )
        },
        steps_done=_steps_done(job),
        steps_total=len(STEPS),
        cost_usd=float(cost) if isinstance(cost, Decimal) else cost,
    )


def _save_upload(file: UploadFile, dest: Path) -> None:
    """Copy to disk in chunks; refuse as soon as the file passes the limit."""
    limit, total = settings.max_upload_bytes, 0
    with open(dest, "wb") as out:
        while chunk := file.file.read(1024 * 1024):
            total += len(chunk)
            if total > limit:
                raise too_large()
            out.write(chunk)


@router.post("", response_model=JobOut, status_code=202, responses=_ERRORS)
def create_job(
    file: UploadFile = File(...),
    no_patient_data: bool = Form(False),
    pass_only: bool | None = Form(None),
    min_qual: float | None = Form(None, ge=0),
    min_dp: int | None = Form(None, ge=0),
    user: dict = Depends(current_user),
    db: psycopg.Connection = Depends(get_db),
):
    """Upload a VCF (.vcf or .vcf.gz, up to 50 MB) and queue a job. The worker does the real work."""
    if not no_patient_data:
        raise ApiError(
            400, "CONFIRMATION_REQUIRED", "Confirm that the file contains no real patient data"
        )

    filename = (file.filename or "upload.vcf").strip()[:255]
    job_id = uuid.uuid4()
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    # never build the path from the client's filename
    dest = upload_dir / f"{job_id}{'.vcf.gz' if filename.lower().endswith('.gz') else '.vcf'}"

    qc = {
        k: v
        for k, v in (("pass_only", pass_only), ("min_qual", min_qual), ("min_dp", min_dp))
        if v is not None
    }
    try:
        _save_upload(file, dest)
        check_upload_file(dest, filename)
        parsed = parse_vcf(dest, keep=False)
        if parsed.n_records == 0:
            raise VcfError("INVALID_VCF", "the file has no variant records")
        row = db.execute(
            "INSERT INTO jobs (id, user_id, filename, file_path, params) VALUES (%s, %s, %s, %s, %s) RETURNING *",
            (
                job_id,
                user["id"],
                filename,
                str(dest),
                psycopg.types.json.Jsonb({"qc": qc} if qc else {}),
            ),
        ).fetchone()
    except VcfError as exc:
        dest.unlink(missing_ok=True)
        raise ApiError(
            _STATUS_FOR_CODE.get(exc.code, 400), exc.code, exc.message, exc.line
        ) from None
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return job_out(row)


@router.get("", response_model=list[JobOut], responses={401: {"model": ErrorResponse}})
def list_jobs(user: dict = Depends(current_user), db: psycopg.Connection = Depends(get_db)):
    rows = db.execute(
        "SELECT * FROM jobs WHERE user_id = %s ORDER BY created_at DESC", (user["id"],)
    ).fetchall()
    return [job_out(r) for r in rows]


@router.get("/{job_id}", response_model=JobOut, responses=_JOB_ERRORS)
def get_job(job: dict = Depends(owned_job)):
    return job_out(job)


@router.get("/{job_id}/events", response_model=EventsOut, responses=_JOB_ERRORS)
def get_events(
    after: int = Query(0, ge=0, description="return events with an id greater than this"),
    limit: int = Query(200, ge=1, le=500),
    job: dict = Depends(owned_job),
    db: psycopg.Connection = Depends(get_db),
):
    """Poll every 2 seconds with after=<last id you saw>. after=0 returns the whole history."""
    rows = db.execute(
        "SELECT id, step, level, message, created_at FROM job_events WHERE job_id = %s AND id > %s "
        "ORDER BY id LIMIT %s",
        (job["id"], after, limit),
    ).fetchall()
    return EventsOut(
        events=rows,
        state=job["state"],
        step=job["step"],
        steps_done=_steps_done(job),
        steps_total=len(STEPS),
        error=job["error"],
    )


@router.get(
    "/{job_id}/report",
    responses={
        200: {"content": {"text/markdown": {}}},
        **_JOB_ERRORS,
        501: {"model": ErrorResponse},
    },
)
def get_report(
    format: Literal["md", "pdf"] = Query("md"),
    job: dict = Depends(owned_job),
    db: psycopg.Connection = Depends(get_db),
):
    """Markdown report (a placeholder until FR-10). PDF comes with T-27."""
    if format == "pdf":
        raise ApiError(501, "NOT_IMPLEMENTED", "PDF reports are not available yet")
    row = db.execute("SELECT markdown FROM reports WHERE job_id = %s", (job["id"],)).fetchone()
    if not row or not row["markdown"]:
        raise ApiError(404, "NOT_FOUND", "The report is not ready yet")
    return Response(content=row["markdown"], media_type="text/markdown; charset=utf-8")

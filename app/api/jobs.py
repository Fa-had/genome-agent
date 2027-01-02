import datetime as dt
import re
import shutil
import uuid
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from pydantic import BaseModel

from agents.state import STEPS, result_warnings
from app.api.deps import CurrentUser, Database, OwnedJob
from app.core.config import settings
from app.core.errors import ApiError, ErrorResponse
from app.core.limits import check_job_limit, too_large
from bio.build import inspect_build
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
GenomeBuild = Literal["GRCh37", "GRCh38"]


class BuildCheckOut(BaseModel):
    build: GenomeBuild | None
    evidence: str
    warnings: list[str]


class JobOut(BaseModel):
    id: uuid.UUID
    name: str  # what the user called the analysis (falls back to the file name)
    filename: str
    state: str  # queued | running | done | failed
    step: str | None  # last completed pipeline step
    steps_done: int
    steps_total: int
    genome_build: str | None
    n_variants: int | None  # variants in the file, once step 1 is done
    n_passed_qc: int | None  # variants that passed QC, once step 3 is done
    queue_position: int | None  # 1 = next to start; only while state is queued
    error: str | None
    warning: str | None  # the results can be read, but something was missing while they were made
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


def _queue_position(db: psycopg.Connection, job: dict) -> int | None:
    if job["state"] != "queued":
        return None
    ahead = db.execute(
        "SELECT count(*) AS n FROM jobs WHERE state = 'queued' AND created_at < %s",
        (job["created_at"],),
    ).fetchone()["n"]
    return ahead + 1


def job_out(job: dict, queue_position: int | None = None) -> JobOut:
    cost = job["cost_usd"]
    state_json = job.get("state_json") or {}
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
        name=(job.get("params") or {}).get("name") or job["filename"],
        n_variants=state_json.get("n_variants"),
        n_passed_qc=state_json.get("n_passed_qc"),
        queue_position=queue_position,
        warning=". ".join(result_warnings(
            state_json.get("annotation_incomplete", False), state_json.get("clinvar_missing", False)
        )) or None,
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


def _queue_job(
    db: psycopg.Connection, job_id: uuid.UUID, user_id: uuid.UUID, filename: str, dest: Path,
    params: dict,
) -> dict:
    with db.transaction():
        check_job_limit(db, user_id)
        return db.execute(
            "INSERT INTO jobs (id, user_id, filename, file_path, params) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING *",
            (job_id, user_id, filename, str(dest), psycopg.types.json.Jsonb(params)),
        ).fetchone()


@router.post("/build-check", response_model=BuildCheckOut, responses=_ERRORS)
def check_build(
    file: Annotated[UploadFile, File()],
    user: CurrentUser,
    no_patient_data: bool = Form(False),
):
    if not no_patient_data:
        raise ApiError(400, "CONFIRMATION_REQUIRED", "Confirm that the file contains no real patient data")
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    # The prefix lets the cleanup find a folder that a killed API left behind.
    with TemporaryDirectory(dir=upload_dir, prefix="build-check-") as folder:
        dest = Path(folder) / "preview"
        _save_upload(file, dest)
        try:
            check_upload_file(dest, file.filename or "upload.vcf")
            result = inspect_build(dest)
        except VcfError as exc:
            raise ApiError(_STATUS_FOR_CODE[exc.code], exc.code, exc.message, exc.line) from None
    return BuildCheckOut(build=result.build, evidence=result.evidence, warnings=result.warnings)


@router.post(
    "",
    response_model=JobOut,
    status_code=202,
    responses={**_ERRORS, 429: {"model": ErrorResponse}},
)
def create_job(
    file: Annotated[UploadFile, File()],
    user: CurrentUser,
    db: Database,
    no_patient_data: bool = Form(False),
    name: str | None = Form(None, max_length=120),
    shortlist_size: int | None = Form(None, ge=1, le=100),
    pass_only: bool | None = Form(None),
    min_qual: float | None = Form(None, ge=0),
    min_dp: int | None = Form(None, ge=0),
    confirmed_build: Annotated[GenomeBuild | None, Form()] = None,
):
    """Upload a VCF (.vcf or .vcf.gz, up to 50 MB) and queue a job. The worker does the real work."""
    if not no_patient_data:
        raise ApiError(
            400, "CONFIRMATION_REQUIRED", "Confirm that the file contains no real patient data"
        )

    check_job_limit(db, user["id"])  # before the work; _queue_job makes the exact check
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
    params: dict = {"qc": qc} if qc else {}
    if name and name.strip():
        params["name"] = name.strip()
    if shortlist_size:
        params["shortlist_size"] = shortlist_size  # used by the ranking step (T-16)
    if confirmed_build:
        params["confirmed_build"] = confirmed_build
    try:
        _save_upload(file, dest)
        check_upload_file(dest, filename)
        if confirmed_build:
            inspect_build(dest, confirmed_build)
        elif parse_vcf(dest, keep=False).n_records == 0:
            raise VcfError("INVALID_VCF", "the file has no variant records")
        row = _queue_job(db, job_id, user["id"], filename, dest, params)
    except VcfError as exc:
        dest.unlink(missing_ok=True)
        raise ApiError(
            _STATUS_FOR_CODE.get(exc.code, 400), exc.code, exc.message, exc.line
        ) from None
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return job_out(row, _queue_position(db, row))


@router.post(
    "/demo",
    response_model=JobOut,
    status_code=202,
    responses={
        401: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
)
def create_demo_job(user: CurrentUser, db: Database):
    """'Run demo job': queue the ~100-variant public demo VCF for this user."""
    src = Path(settings.demo_vcf_path)
    if not src.is_file():
        raise ApiError(404, "DEMO_NOT_AVAILABLE", "The demo file is not installed on this server")
    job_id = uuid.uuid4()
    dest = Path(settings.upload_dir) / f"{job_id}.vcf"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    try:
        row = _queue_job(db, job_id, user["id"], src.name, dest, {"name": "Demo analysis"})
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return job_out(row, _queue_position(db, row))


@router.get("", response_model=list[JobOut], responses={401: {"model": ErrorResponse}})
def list_jobs(user: CurrentUser, db: Database):
    rows = db.execute(
        "SELECT * FROM jobs WHERE user_id = %s ORDER BY created_at DESC", (user["id"],)
    ).fetchall()
    return [job_out(r, _queue_position(db, r)) for r in rows]


@router.get("/{job_id}", response_model=JobOut, responses=_JOB_ERRORS)
def get_job(job: OwnedJob, db: Database):
    return job_out(job, _queue_position(db, job))


@router.delete(
    "/{job_id}", status_code=204, responses={**_JOB_ERRORS, 409: {"model": ErrorResponse}}
)
def delete_job(job: OwnedJob, db: Database) -> None:
    """Delete a finished or failed job, everything stored for it, and its uploaded file."""
    # One transaction: if the file cannot be removed, the row stays and the user can try again.
    with db.transaction():
        # The state is checked in the DELETE itself, because a retry may have queued the job
        # again after it was loaded. Variants, claims, events etc. go by ON DELETE CASCADE.
        deleted = db.execute(
            "DELETE FROM jobs WHERE id = %s AND state NOT IN ('queued', 'running') RETURNING id",
            (job["id"],),
        ).fetchone()
        if deleted is None:
            raise ApiError(
                409,
                "JOB_RUNNING",
                "This job is still queued or running. Wait until it finishes, then delete it.",
            )
        # The file may already be gone: uploads are removed after 7 days.
        Path(job["file_path"]).unlink(missing_ok=True)


@router.post(
    "/{job_id}/retry",
    response_model=JobOut,
    responses={
        **_JOB_ERRORS,
        409: {"model": ErrorResponse},
        410: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
    },
)
def retry_job(job: OwnedJob, db: Database):
    """Queue a failed job again. It resumes from the last saved step, nothing is re-uploaded."""
    if job["state"] != "failed":
        raise ApiError(409, "INVALID_STATE", "Only a failed job can be retried")
    with db.transaction():
        check_job_limit(db, job["user_id"])
        # The state again: a second click may have been faster.
        row = db.execute(
            "UPDATE jobs SET state = 'queued', error = NULL, attempts = 0, finished_at = NULL, "
            "heartbeat_at = NULL, locked_by = NULL, updated_at = now() "
            "WHERE id = %s AND state = 'failed' RETURNING *",
            (job["id"],),
        ).fetchone()
        if row is None:
            raise ApiError(409, "INVALID_STATE", "Only a failed job can be retried")
        # Checked while the row is locked: the cleanup skips a queued job, so the file now stays.
        if not Path(job["file_path"]).is_file():
            raise ApiError(
                410,
                "FILE_DELETED",
                "The uploaded file was removed (files are deleted after 7 days). Upload it again.",
            )
    resume = f" from step {job['step']}" if job["step"] else ""
    db.execute(
        "INSERT INTO job_events (job_id, step, level, message) VALUES (%s, NULL, 'info', %s)",
        (job["id"], f"retry requested; the job resumes{resume}" if resume else "retry requested"),
    )
    return job_out(row, _queue_position(db, row))


@router.post(
    "/{job_id}/cancel",
    response_model=JobOut,
    responses={**_JOB_ERRORS, 409: {"model": ErrorResponse}},
)
def cancel_job(job: OwnedJob, db: Database):
    """Cancel a queued or running job. It becomes failed, so it can be retried or deleted."""
    with db.transaction():
        # The state is checked in the UPDATE itself: the job may have finished after it was loaded.
        # Without locked_by the worker's next heartbeat reports that it lost the job.
        row = db.execute(
            "UPDATE jobs SET state = 'failed', error = 'Cancelled by you', finished_at = now(), "
            "locked_by = NULL, updated_at = now() "
            "WHERE id = %s AND state IN ('queued', 'running') RETURNING *",
            (job["id"],),
        ).fetchone()
        if row is None:
            raise ApiError(409, "INVALID_STATE", "Only a queued or running job can be cancelled")
        db.execute(
            "INSERT INTO job_events (job_id, step, level, message) "
            "VALUES (%s, NULL, 'info', 'Cancelled by you')",
            (job["id"],),
        )
    return job_out(row)


@router.get("/{job_id}/events", response_model=EventsOut, responses=_JOB_ERRORS)
def get_events(
    job: OwnedJob,
    db: Database,
    after: int = Query(0, ge=0, description="return events with an id greater than this"),
    limit: int = Query(200, ge=1, le=500),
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
        200: {"content": {"text/markdown": {}, "application/pdf": {}}},
        **_JOB_ERRORS,
    },
)
def get_report(
    job: OwnedJob,
    db: Database,
    format: Literal["md", "pdf"] = Query("md"),
):
    """Report download (FR-10, T-27). The PDF is made from the saved Markdown, so both match."""
    row = db.execute("SELECT markdown FROM reports WHERE job_id = %s", (job["id"],)).fetchone()
    # A retried job can still hold the report of an earlier run: only a finished job has one.
    if job["state"] != "done" or not row or not row["markdown"]:
        raise ApiError(404, "NOT_FOUND", "The report is not ready yet")
    if format == "md":
        return Response(content=row["markdown"], media_type="text/markdown; charset=utf-8")
    # Imported here: WeasyPrint needs Pango, and a machine without it should lose only the PDF
    # download, not every job route.
    from app.report.pdf import markdown_to_pdf

    # The job name the user typed lives in params (see create_job); JobOut falls back the same way.
    name = report_filename((job.get("params") or {}).get("name"), job.get("filename"))
    return Response(
        content=markdown_to_pdf(row["markdown"]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def report_filename(*names: str | None, suffix: str = "report.pdf") -> str:
    """'<name>-<suffix>' from the first name with a safe character in it, else 'job'.

    Pass the job name, then the uploaded file name. Both come from the user: keep only safe
    characters, so the Content-Disposition header cannot be broken.
    """
    for name in names:
        stem = re.sub(r"\.vcf(\.gz)?$", "", name or "", flags=re.IGNORECASE)
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")[:80]
        if stem:
            return f"{stem}-{suffix}"
    return f"job-{suffix}"

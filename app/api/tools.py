import logging
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, File, UploadFile
from pydantic import BaseModel

from app.api.deps import CurrentUser
from app.core.errors import ApiError, ErrorResponse
from bio.fasta import (
    MAX_FILE_BYTES,
    CompareError,
    FastaError,
    FastaRecord,
    compare_isolated,
    parse_fasta,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/tools", tags=["tools"])
_STATUS_FOR_CODE = {"INVALID_INPUT": 400, "FILE_TOO_LARGE": 413}
_ERRORS = {code: {"model": ErrorResponse} for code in (400, 401, 413, 429, 503)}
_one_at_a_time = Lock()  # an alignment can use one CPU core and about 300 MB


class SequenceOut(BaseModel):
    name: str
    length: int
    records: int  # records in the file; only the first one is compared


class DifferenceOut(BaseModel):
    type: Literal["substitution", "deletion", "insertion"]
    start: int  # 1-based position in A; for an insertion, the base of A it comes after
    end: int
    in_a: str
    in_b: str


class FastaCompareOut(BaseModel):
    a: SequenceOut
    b: SequenceOut
    identity_percent: float  # matches / columns * 100; gap columns count as different
    matches: int
    columns: int
    substitutions: int
    indels: int  # gaps, not bases
    deleted_bases: int
    inserted_bases: int
    aligned_a: str
    aligned_b: str
    differences: list[DifferenceOut]
    warnings: list[str]


def _read(file: UploadFile, label: str) -> FastaRecord:
    try:
        return parse_fasta(file.file.read(MAX_FILE_BYTES + 1))
    except FastaError as exc:
        message = f"Sequence {label}: {exc.message}"
        raise ApiError(_STATUS_FOR_CODE[exc.code], exc.code, message, exc.line) from exc


@router.post("/fasta-compare", response_model=FastaCompareOut, responses=_ERRORS)
def fasta_compare(
    user: CurrentUser,
    file_a: Annotated[UploadFile, File()],
    file_b: Annotated[UploadFile, File()],
) -> dict:
    """Compare the first sequence of two DNA FASTA files (FR-14). The files are not saved."""
    records = {"A": _read(file_a, "A"), "B": _read(file_b, "B")}
    if not _one_at_a_time.acquire(blocking=False):
        raise ApiError(429, "RATE_LIMITED", "Another comparison is running. Try again in a few seconds.")
    try:
        result = compare_isolated(records["A"].sequence, records["B"].sequence)
    except CompareError as exc:
        log.error("FASTA comparison failed: %s", exc)
        message = "The comparison did not finish. Try shorter sequences."
        raise ApiError(503, "COMPARE_FAILED", message) from exc
    finally:
        _one_at_a_time.release()
    sequences = {
        label.lower(): {"name": r.name, "length": len(r.sequence), "records": r.records}
        for label, r in records.items()
    }
    warnings = [
        f"Sequence {label}: the file has {r.records} records. Only the first one is compared."
        for label, r in records.items()
        if r.records > 1
    ]
    return {**result, **sequences, "warnings": warnings}

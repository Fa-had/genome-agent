"""Pipeline state and the Claim schema (T-07).

PipelineState is saved to jobs.state_json after EVERY step (X-06), so keep it small:
counters, flags and variant keys only. Bulk data (variants, papers, claims) lives in
its own tables.
"""
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

# The 8 steps, in order. jobs.step holds the name of the LAST COMPLETED step.
STEPS: list[str] = [
    "read_vcf",
    "detect_build",
    "qc_filter",
    "annotate",
    "rank",
    "papers",
    "explain",
    "verify_report",
]

# A source ID names a record in the evidence set, e.g. PMID:12345678, VCV:000012345,
# UNIPROT:P38398. (Format is our proposal; confirm against SRS v1.1.)
SourceId = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]*:[A-Za-z0-9._-]+$")]


class Claim(BaseModel):
    """One sentence of the explanation, with the sources that back it.

    A sentence may cite more than one source; the verifier (T-25) requires that every
    ID is in the evidence set, otherwise the claim is rejected and never reaches the report.
    """

    sentence: str = Field(min_length=1)
    source_ids: list[SourceId] = Field(min_length=1)
    variant_key: str | None = None  # "chr:pos:ref:alt"
    verified: bool = False
    reject_reason: str | None = None

    @field_validator("source_ids")
    @classmethod
    def _dedupe(cls, ids: list[str]) -> list[str]:
        return list(dict.fromkeys(ids))


class QCParams(BaseModel):
    pass_only: bool = True
    min_qual: float = 30
    min_dp: int = 10


class PipelineState(BaseModel):
    job_id: str
    file_path: str
    build: Literal["GRCh37", "GRCh38"] | None = None
    qc: QCParams = Field(default_factory=QCParams)

    n_variants: int = 0
    n_passed_qc: int = 0
    n_annotated: int = 0
    shortlist: list[str] = Field(default_factory=list)  # variant keys, best first
    n_papers: int = 0
    n_claims: int = 0
    n_claims_verified: int = 0
    report_ready: bool = False

"""Pipeline state and the Claim schema (T-07, extended in T-12).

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

EXPLAIN_TOP = 10  # one LLM request each, which leaves 5 of the 15 per job for retries

# A source ID names a record in the evidence set, e.g. PMID:12345678, VCV:000012345,
# UNIPROT:P38398. (Format is our proposal; confirm against SRS v1.1.)
SourceId = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]*:[A-Za-z0-9._-]+$")]


# Shown on the job and in its report when most variants got no answer (for example no internet).
ANNOTATION_INCOMPLETE = "Annotation sources were unreachable, results are incomplete"

# Shown in the same places when fewer than 1 in 100 variants are in clinvar_local.
CLINVAR_MISSING = (
    "Almost no variant was found in the saved ClinVar data, so pathogenic variants may be "
    "missing from the top of the ranking"
)


def result_warnings(annotation_incomplete: bool, clinvar_missing: bool) -> list[str]:
    """What the reader of the results must know, without a full stop."""
    return [
        text
        for shown, text in (
            (annotation_incomplete, ANNOTATION_INCOMPLETE), (clinvar_missing, CLINVAR_MISSING),
        )
        if shown
    ]


class JobFailed(Exception):
    """A failure the user should read: the job is marked failed and `user_message` is shown."""

    def __init__(self, code: str, message: str, line: int | None = None):
        location = f" (line {line})" if line is not None else ""
        super().__init__(f"{code}: {message}{location}")
        self.code, self.message = code, message
        self.user_message = str(self)


class Claim(BaseModel):
    """One sentence of the explanation, with the sources that back it.

    A sentence may cite more than one source; the verifier (T-25) requires that every ID is in
    the evidence set, otherwise the claim is rejected and never reaches the report.
    """

    sentence: str = Field(min_length=1)
    source_ids: list[SourceId] = Field(min_length=1)
    variant_key: str | None = None  # "chrom:pos:ref:alt"
    verified: bool = False
    reject_reason: str | None = None

    @field_validator("source_ids")
    @classmethod
    def _dedupe(cls, ids: list[str]) -> list[str]:
        return list(dict.fromkeys(ids))


class QCParams(BaseModel):
    pass_only: bool = True
    min_qual: float = 30  # 0: not checked
    min_dp: int = 10  # 0: not checked

    @property
    def rule(self) -> str:
        """'FILTER=PASS, QUAL >= 30, DP >= 10', for the job log and the report."""
        return ", ".join((
            "FILTER=PASS" if self.pass_only else "FILTER not checked",
            f"QUAL >= {self.min_qual:g}" if self.min_qual else "QUAL not checked",
            f"DP >= {self.min_dp}" if self.min_dp else "DP not checked",
        ))


class PipelineState(BaseModel):
    job_id: str
    file_path: str
    qc: QCParams = Field(default_factory=QCParams)

    # read_vcf
    n_records: int = 0  # records in the file
    n_variants: int = 0  # variants stored (multiallelic records split, duplicates removed)
    # alleles by reason: unsupported ones, and "other_contig"
    skipped: dict[str, int] = Field(default_factory=dict)
    contigs: dict[str, int] = Field(default_factory=dict)  # from the VCF header
    reference: str | None = None

    # detect_build
    build: Literal["GRCh37", "GRCh38"] | None = None
    build_method: str | None = None
    build_confidence: str | None = None
    build_assumed: bool = False  # True when the data could not tell and we assumed GRCh38
    build_warnings: list[str] = Field(default_factory=list)

    # qc_filter
    n_passed_qc: int = 0
    qc_fail_reasons: dict[str, int] = Field(default_factory=dict)

    # later steps
    n_annotated: int = 0
    annotation_incomplete: bool = False  # most variants got no answer from any source
    clinvar_missing: bool = False  # almost no variant is in clinvar_local
    shortlist: list[str] = Field(default_factory=list)  # variant keys, best first
    n_papers: int = 0
    n_claims: int = 0  # all claims saved by explain, also the rejected ones (with reject_reason)
    n_claims_verified: int = 0
    report_ready: bool = False

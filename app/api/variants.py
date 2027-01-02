import csv
import datetime as dt
import io
import uuid
from collections import Counter
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from agents.state import EXPLAIN_TOP, QCParams
from app.api.deps import Database, OwnedJob
from app.api.jobs import report_filename
from app.core.errors import ApiError, ErrorResponse
from bio import reference
from bio.keys import PRIMARY_CHROMS, normalize_chrom
from tools import ucsc

router = APIRouter(prefix="/jobs/{job_id}", tags=["variants"])
FROM = "FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id WHERE v.job_id = %s"
COLUMNS = """
v.id, v.chrom, v.pos, v.ref, v.alt, v.qual, v.dp, v.filter, v.passed_qc, v.priority_score,
v.rank, v.shortlisted, v.score_breakdown, v.flags, a.gene, a.consequence, a.hgvs,
a.gnomad_af, a.clinvar_id, a.clinvar_sig, a.clinvar_review, a.sift, a.polyphen, a.cadd, a.source
"""
LOCUS_COLUMNS = (
    "CASE WHEN v.chrom ~ '^[0-9]{1,2}$' THEN v.chrom::int ELSE 23 END",
    "v.chrom",
    "v.pos",
)
LOCUS = ", ".join(LOCUS_COLUMNS)
SORT = {
    "rank": "v.rank",
    "score": "v.priority_score",
    "gene": "a.gene",
    "af": "a.gnomad_af",
    "qual": "v.qual",
}


class Variant(BaseModel):
    id: uuid.UUID
    chrom: str
    pos: int
    ref: str
    alt: str
    qual: float | None
    dp: int | None
    filter: str | None
    passed_qc: bool
    priority_score: float | None = Field(description="Research priority score")
    rank: int | None
    shortlisted: bool
    score_breakdown: dict | None
    flags: dict | list | None
    gene: str | None
    consequence: str | None
    hgvs: str | None
    gnomad_af: float | None
    clinvar_id: str | None
    clinvar_sig: str | None
    clinvar_review: str | None
    sift: float | None
    polyphen: float | None
    cadd: float | None
    source: str | None


class ResearchResult(BaseModel):
    disclaimer: Literal["Research use only"] = "Research use only"


class VerifiedClaim(BaseModel):
    id: uuid.UUID
    variant_id: uuid.UUID | None
    sentence: str
    source_ids: list[str]
    created_at: dt.datetime


class ClaimList(ResearchResult):
    items: list[VerifiedClaim]


class VariantPaper(BaseModel):
    pmid: str
    title: str | None
    journal: str | None
    year: int | None
    url: str | None
    score: float | None
    summary: str | None


class VariantDetail(Variant, ResearchResult):
    papers: list[VariantPaper]
    claims: list[VerifiedClaim]


class VariantPage(ResearchResult):
    items: list[Variant]
    page: int
    page_size: int
    total: int


class VariantQuery(BaseModel):
    gene: str | None = Field(default=None, max_length=100)
    chrom: str | None = Field(default=None, max_length=12)
    consequence: str | None = Field(default=None, max_length=100)
    clinvar_sig: str | None = Field(default=None, max_length=100)
    max_af: float | None = Field(default=None, ge=0, le=1)
    shortlisted: bool = False
    include_failed_qc: bool = False
    sort: Literal["rank", "score", "position", "gene", "af", "qual"] = "rank"
    order: Literal["asc", "desc"] = "asc"
    page: int = Field(default=1, ge=1, le=1_000_000)
    page_size: int = Field(default=50, ge=1, le=200)


@router.get("/variants", response_model=VariantPage)
def list_variants(job: OwnedJob, db: Database, query: Annotated[VariantQuery, Query()]):
    where = FROM
    args = [job["id"]]
    if not query.include_failed_qc:
        where += " AND v.passed_qc"
    if query.shortlisted:
        where += " AND v.shortlisted"
    for condition, value in (
        ("strpos(lower(a.gene), lower(%s)) > 0", query.gene),
        ("v.chrom = %s", normalize_chrom(query.chrom) if query.chrom else None),
        ("%s = ANY(string_to_array(a.consequence, '&'))", query.consequence),
        ("lower(a.clinvar_sig) = lower(%s)", query.clinvar_sig),
        ("(a.gnomad_af IS NULL OR a.gnomad_af <= %s)", query.max_af),
    ):
        if value is not None:
            where += f" AND {condition}"
            args.append(value)

    direction = query.order.upper()
    if query.sort == "position":
        order = ", ".join(f"{field} {direction}" for field in LOCUS_COLUMNS)
    else:
        order = f"{SORT[query.sort]} {direction} NULLS LAST, {LOCUS}"
    with db.transaction():
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        total = db.execute(f"SELECT count(*) AS n {where}", args).fetchone()["n"]
        items = db.execute(
            f"SELECT {COLUMNS} {where} ORDER BY {order}, v.ref, v.alt LIMIT %s OFFSET %s",
            [*args, query.page_size, (query.page - 1) * query.page_size],
        ).fetchall()
    return VariantPage(items=items, page=query.page, page_size=query.page_size, total=total)


CSV_COLUMNS = {
    "rank": "rank",
    "research_priority_score": "priority_score",
    "gene": "gene",
    "chrom": "chrom",
    "pos": "pos",
    "ref": "ref",
    "alt": "alt",
    "consequence": "consequence",
    "gnomad_af": "gnomad_af",
    "clinvar_significance": "clinvar_sig",
    "clinvar_id": "clinvar_id",
    "cadd": "cadd",
    "score_breakdown": "score_breakdown",
}


def _csv_cell(value):
    """One CSV cell. Only text can hold a formula, so numbers are never changed."""
    if value is None:
        return ""
    if isinstance(value, dict):
        value = ", ".join(f"{k} {v:g}" for k, v in value.items() if v is not None)
    if isinstance(value, float) and value.is_integer():
        return int(value)  # 8, as in the table, not 8.0
    # A lone "-" is a real allele (deletion) and not a formula.
    if isinstance(value, str) and value != "-" and value.startswith(("=", "+", "-", "@")):
        return f"'{value}"
    return value


@router.get(
    "/variants.csv",
    response_class=Response,
    responses={
        200: {"content": {"text/csv": {}}},
        **{status: {"model": ErrorResponse} for status in (401, 403, 404)},
    },
)
def download_variants_csv(job: OwnedJob, db: Database):
    """All QC-passed variants as CSV, highest research priority score first."""
    if job["state"] != "done":
        raise ApiError(404, "NOT_FOUND", "The analysis of this job is not finished yet")
    rows = db.execute(
        f"SELECT {COLUMNS} {FROM} AND v.passed_qc "
        f"ORDER BY v.rank NULLS LAST, {LOCUS}, v.ref, v.alt",
        (job["id"],),
    ).fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Research use only. Not a diagnostic tool."])
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        variant = Variant.model_validate(row)  # same types as the Variants tab
        writer.writerow([_csv_cell(getattr(variant, field)) for field in CSV_COLUMNS.values()])
    name = report_filename(
        (job.get("params") or {}).get("name"), job.get("filename"), suffix="variants.csv"
    )
    return Response(
        content=out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _verified_claims(db: Database, job_id: uuid.UUID, variant_id: uuid.UUID | None = None):
    """Claims that passed the citation verifier. Rejected ones must never leave the API."""
    return db.execute(
        "SELECT id, variant_id, sentence, source_ids, created_at FROM claims "
        "WHERE job_id = %s AND verified AND (%s::uuid IS NULL OR variant_id = %s) "
        "ORDER BY created_at, id",
        (job_id, variant_id, variant_id),
    ).fetchall()


@router.get("/claims", response_model=ClaimList)
def list_claims(job: OwnedJob, db: Database):
    """All verified claims of the job, in the order they were written."""
    return ClaimList(items=_verified_claims(db, job["id"]))


@router.get("/variants/{variant_id}", response_model=VariantDetail)
def get_variant(job: OwnedJob, db: Database, variant_id: uuid.UUID):
    """One variant with its papers (best match first) and verified claims."""
    row = db.execute(f"SELECT {COLUMNS} {FROM} AND v.id = %s", (job["id"], variant_id)).fetchone()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Variant not found in this job")
    papers = db.execute(
        "SELECT p.pmid, p.title, p.journal, p.year, p.url, vp.score, vp.summary "
        "FROM variant_papers vp JOIN papers p ON p.id = vp.paper_id WHERE vp.variant_id = %s "
        "ORDER BY vp.score DESC NULLS LAST, p.pmid",
        (variant_id,),
    ).fetchall()
    return {**row, "papers": papers, "claims": _verified_claims(db, job["id"], variant_id)}


class ReferenceDna(BaseModel):
    """Positions are 1-based and both ends are included."""

    genome_build: str
    chrom: str
    start: int
    end: int
    chrom_length: int
    dna: str


def _reference_dna(db: Database, place: reference.Window) -> str:
    """From the demo file, else from api_cache, else from UCSC."""
    if dna := reference.demo_sequence(place):
        return dna
    key = f"ucsc:{place.build}:{place.chrom}:{place.start}-{place.end}"
    row = db.execute("SELECT response FROM api_cache WHERE key = %s", (key,)).fetchone()
    if row:
        return row["response"]["dna"]
    try:
        dna = ucsc.sequence(place.build, place.chrom, place.start, place.end)
    except (OSError, ValueError) as exc:  # no internet, or not a DNA answer
        raise ApiError(
            503, "REFERENCE_UNAVAILABLE", "The reference DNA could not be loaded from UCSC."
        ) from exc
    # The reference genome of a build never changes, so this never expires.
    db.execute(
        "INSERT INTO api_cache (key, response) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING",
        (key, Jsonb({"dna": dna})),
    )
    return dna


@router.get(
    "/variants/{variant_id}/reference",
    response_model=ReferenceDna,
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def get_reference(job: OwnedJob, db: Database, variant_id: uuid.UUID):
    """The reference DNA 50 bp before and after a variant, for the genome view (FR-13)."""
    v = db.execute(
        "SELECT chrom, pos, ref FROM variants WHERE job_id = %s AND id = %s",
        (job["id"], variant_id),
    ).fetchone()
    if v is None:
        raise ApiError(404, "NOT_FOUND", "Variant not found in this job")
    place = reference.window(job["genome_build"], v["chrom"], v["pos"])
    if place is None:
        raise ApiError(404, "NOT_FOUND", "There is no reference DNA for this position.")
    dna = _reference_dna(db, place)
    if not reference.matches(place, dna, v["pos"], v["ref"]):
        # For example a file with the wrong build. Other DNA than the file's would mislead.
        raise ApiError(404, "NOT_FOUND", "The reference DNA here does not match this variant.")
    return {**place._asdict(), "genome_build": place.build, "dna": dna}


class ChromosomeCount(BaseModel):
    count: int
    shortlisted: int


class VariantStats(ResearchResult):
    total_variants: int
    skipped_contigs: int = Field(
        description="Variants that were skipped because they are not on chromosomes 1-22, X, Y or MT"
    )
    passed_qc: int
    shortlisted: int
    transitions: int
    transversions: int
    ti_tv_ratio: float | None
    by_consequence: dict[str, int]
    by_af: dict[str, int]
    by_chromosome: dict[str, ChromosomeCount]
    top_variants: list[Variant]
    paper_genes: list[str] = Field(description="Best ranked genes that have saved papers")
    qc: QCParams = Field(description="The QC limits this job used")
    explain_top: int = Field(description="The AI explains at most this many shortlisted variants")


@router.get("/stats", response_model=VariantStats)
def get_stats(job: OwnedJob, db: Database):
    with db.transaction():
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        groups = db.execute(
            f"""
            SELECT v.chrom, v.passed_qc, coalesce(a.consequence, 'unknown') AS consequence,
                   CASE WHEN a.gnomad_af IS NULL THEN 'unknown' WHEN a.gnomad_af < 0.001 THEN '<0.1%%'
                        WHEN a.gnomad_af < 0.01 THEN '0.1–<1%%' WHEN a.gnomad_af < 0.05 THEN '1–<5%%'
                        ELSE '≥5%%' END AS af_bin,
                   count(*) AS n, count(*) FILTER (WHERE v.shortlisted) AS shortlisted,
                   count(*) FILTER (WHERE v.ref || v.alt IN ('AG','GA','CT','TC')) AS ti,
                   count(*) FILTER (WHERE length(v.ref) = 1 AND length(v.alt) = 1
                                    AND v.ref <> v.alt) AS snvs
            {FROM} GROUP BY v.chrom, v.passed_qc, coalesce(a.consequence, 'unknown'), af_bin
        """,
            (job["id"],),
        ).fetchall()
        top = db.execute(
            f"""
            SELECT {COLUMNS} {FROM} AND v.passed_qc AND v.shortlisted
            ORDER BY v.rank NULLS LAST, v.priority_score DESC NULLS LAST, {LOCUS}, v.ref, v.alt LIMIT 5
        """,
            (job["id"],),
        ).fetchall()
        paper_genes = db.execute(
            f"SELECT a.gene {FROM} AND v.passed_qc AND a.gene IS NOT NULL AND EXISTS "
            "(SELECT 1 FROM variant_papers vp WHERE vp.variant_id = v.id) "
            "GROUP BY a.gene ORDER BY min(v.rank), a.gene LIMIT 5",
            (job["id"],),
        ).fetchall()
    consequence, af, chromosomes, short_chromosomes = (Counter() for _ in range(4))
    passed = shortlisted = transitions = transversions = 0
    for row in groups:
        if not row["passed_qc"]:
            continue
        n = row["n"]
        passed += n
        shortlisted += row["shortlisted"]
        transitions += row["ti"]
        transversions += row["snvs"] - row["ti"]
        consequence[row["consequence"]] += n
        af[row["af_bin"]] += n
        chromosomes[row["chrom"]] += n
        short_chromosomes[row["chrom"]] += row["shortlisted"]
    return VariantStats(
        total_variants=sum(row["n"] for row in groups),
        skipped_contigs=((job["state_json"] or {}).get("skipped") or {}).get("other_contig", 0),
        passed_qc=passed,
        shortlisted=shortlisted,
        transitions=transitions,
        transversions=transversions,
        ti_tv_ratio=transitions / transversions if transversions else None,
        by_consequence=consequence,
        by_af=af,
        top_variants=top,
        paper_genes=[row["gene"] for row in paper_genes],
        # Saved by the worker; before that, what the user asked for (same order as agents/pipeline.py).
        qc=QCParams(**((job["state_json"] or {}).get("qc") or (job["params"] or {}).get("qc") or {})),
        explain_top=EXPLAIN_TOP,
        by_chromosome={
            chrom: ChromosomeCount(count=chromosomes[chrom], shortlisted=short_chromosomes[chrom])
            for chrom in [*PRIMARY_CHROMS, *sorted(chromosomes.keys() - set(PRIMARY_CHROMS))]
            if chrom in chromosomes
        },
    )

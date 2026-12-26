"""Real pipeline steps 1-3 (T-12): read the VCF, detect the build, apply QC.

All three are idempotent, so a job resumed after a crash gives the same result:
read_vcf replaces the job's variants in one transaction, the other two only update rows.
"""
import asyncio
import uuid
from types import SimpleNamespace

from agents.state import JobFailed, PipelineState
from bio.build import detect_build
from bio.keys import parse_key
from bio.qc import qc_filter
from bio.vcf import VcfError, VcfHeader, parse_vcf


async def read_vcf(state: PipelineState, ctx) -> str:
    parsed = await asyncio.to_thread(parse_vcf, state.file_path)  # keep the event loop free
    unique: dict[tuple, tuple] = {}
    for v in parsed.variants:  # store the trimmed form of the key, same as ClinVar rows
        unique.setdefault(parse_key(v.key), (v.qual, v.dp, v.filter, v.rsid))
    if not unique:
        raise VcfError("INVALID_VCF", "the file has no SNVs or small indels (symbolic and very long alleles are skipped)")

    job_id = uuid.UUID(state.job_id)
    with ctx.store.connect() as conn, conn.transaction():
        conn.execute("DELETE FROM variants WHERE job_id = %s", (job_id,))
        with conn.cursor() as cur, cur.copy(
            "COPY variants (job_id, chrom, pos, ref, alt, qual, dp, filter) FROM STDIN"
        ) as copy:
            for (chrom, pos, ref, alt), (qual, dp, flt, _) in unique.items():
                copy.write_row((job_id, chrom, pos, ref, alt, qual, dp, flt))
        # The annotate step reads the file's rsIDs from here and adds the rest of the row.
        if with_rsid := [(*key, values[3]) for key, values in unique.items() if values[3]]:
            conn.execute(
                "INSERT INTO annotations (variant_id, raw) "
                "SELECT v.id, jsonb_build_object('rsid', n.rsid) FROM variants v JOIN "
                "unnest(%s::text[], %s::int[], %s::text[], %s::text[], %s::text[]) "
                "AS n (chrom, pos, ref, alt, rsid) USING (chrom, pos, ref, alt) WHERE v.job_id = %s",
                (*map(list, zip(*with_rsid)), job_id),
            )

    state.n_records, state.n_variants = parsed.n_records, len(unique)
    state.skipped = parsed.skipped
    state.contigs, state.reference = parsed.header.contigs, parsed.header.reference
    skipped = sum(parsed.skipped.values())
    note = f" ({skipped} unsupported alleles skipped)" if skipped else ""
    return f"Read {state.n_variants} variants from {state.n_records} records{note}"


async def detect_build_step(state: PipelineState, ctx) -> str:
    header = VcfHeader(contigs=state.contigs, reference=state.reference)
    with ctx.store.connect() as conn:
        rows = conn.execute(
            "SELECT chrom, pos, ref FROM variants WHERE job_id = %s", (uuid.UUID(state.job_id),)
        ).fetchall()
    confirmed = (ctx.job.get("params") or {}).get("confirmed_build")
    result = detect_build(header, (SimpleNamespace(**r, line=None) for r in rows), confirmed)

    state.build_method, state.build_confidence = result.method, result.confidence
    state.build_warnings = result.warnings
    state.build_assumed = result.build is None
    state.build = result.build or "GRCh38"
    with ctx.store.connect() as conn:
        conn.execute("UPDATE jobs SET genome_build = %s WHERE id = %s", (state.build, uuid.UUID(state.job_id)))

    for warning in result.warnings:
        ctx.event("detect_build", warning, "warning")
    if confirmed:
        return f"User confirmed genome build {state.build}"
    if result.build is None:
        ctx.event("detect_build", f"Could not detect the genome build ({result.evidence}); assuming GRCh38", "warning")
        return "Assumed genome build GRCh38"
    confirm = " - please confirm" if result.needs_confirmation else ""
    return f"Detected genome build {state.build} ({result.method}, {result.confidence} confidence){confirm}"


async def qc_filter_step(state: PipelineState, ctx) -> str:
    job_id = uuid.UUID(state.job_id)
    with ctx.store.connect() as conn:
        rows = conn.execute("SELECT id, qual, dp, filter FROM variants WHERE job_id = %s", (job_id,)).fetchall()
    rows = [SimpleNamespace(**r) for r in rows]
    q = state.qc
    passed, stats = qc_filter(rows, pass_only=q.pass_only, min_qual=q.min_qual, min_dp=q.min_dp)

    passed_ids = {r.id for r in passed}
    failing = [r.id for r in rows if r.id not in passed_ids]
    with ctx.store.connect() as conn, conn.transaction():
        conn.execute("UPDATE variants SET passed_qc = NOT (id = ANY(%s)) WHERE job_id = %s", (failing, job_id))

    state.n_passed_qc, state.qc_fail_reasons = stats.n_passed, stats.fail_reasons
    if stats.n_passed == 0:
        raise JobFailed(
            "NO_VARIANTS_PASSED_QC",
            f"none of the {stats.n_variants} variants passed QC; lower the QUAL or DP limit or switch off PASS only",
        )
    return f"{stats.n_passed} of {stats.n_variants} variants passed QC"

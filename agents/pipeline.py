"""The 8-step pipeline. Ingest and annotation run before the remaining stubs.

The worker calls run_job(job, store). Rules for every step:
  - idempotent: running it twice gives the same result and no duplicate rows
  - after a step finishes, run_job saves jobs.step + jobs.state_json (resume after a crash)
  - a step returns a short message; run_job writes it to job_events for the UI

To replace a stub: keep the signature, move the real code into its own module
(bio/, tools/, agents/, llm/) and call it from the step function.
"""

import asyncio
import logging
import os
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http.client import HTTPException

from agents.literature_agent import RECENCY_WEIGHT, find_papers
from agents.state import STEPS, JobFailed, PipelineState, QCParams
from agents.steps import ingest, report
from bio.annotation import annotate_job
from bio.vcf import VcfError
from worker.store import JobStore

log = logging.getLogger("pipeline")

# Pause after each step so progress is visible in demos. Use 0 in tests and production.
STUB_DELAY = float(os.environ.get("PIPELINE_STUB_DELAY", "1.0"))


@dataclass
class StepContext:
    job: dict
    store: JobStore

    def event(self, step: str | None, message: str, level: str = "info") -> None:
        self.store.add_event(self.job["id"], step, message, level)


StepFn = Callable[[PipelineState, StepContext], Awaitable[str]]


async def _pause() -> None:
    if STUB_DELAY > 0:
        await asyncio.sleep(STUB_DELAY)


# real steps (T-12)


async def read_vcf(state: PipelineState, ctx: StepContext) -> str:
    message = await ingest.read_vcf(state, ctx)
    await _pause()
    return message


async def detect_build(
    state: PipelineState, ctx: StepContext
) -> str:  # B-01 adds the reference-allele check
    message = await ingest.detect_build_step(state, ctx)
    await _pause()
    return message


async def qc_filter(state: PipelineState, ctx: StepContext) -> str:
    message = await ingest.qc_filter_step(state, ctx)
    await _pause()
    return message


async def annotate(state: PipelineState, ctx: StepContext) -> str:
    if state.build is None:
        raise JobFailed("UNSUPPORTED_BUILD", "Annotation requires a supported genome build")
    state.n_annotated, total = await asyncio.to_thread(
        annotate_job, ctx.store, uuid.UUID(state.job_id), state.build,
        legacy_mitochondria=any(warning.startswith("Legacy hg19 chrM") for warning in state.build_warnings),
    )
    await _pause()
    return f"Annotated {state.n_annotated} of {total} QC-passing variants with gene and consequence"


# stubs: replace one by one


async def rank(state: PipelineState, ctx: StepContext) -> str:  # real: T-16 (Arif)
    await _pause()
    with ctx.store.connect() as conn:  # placeholder order: highest QUAL first, real variants
        rows = conn.execute(
            "SELECT chrom, pos, ref, alt FROM variants WHERE job_id = %s AND passed_qc "
            "ORDER BY qual DESC NULLS LAST, chrom, pos LIMIT 10",
            (uuid.UUID(state.job_id),),
        ).fetchall()
    state.shortlist = [f"{r['chrom']}:{r['pos']}:{r['ref']}:{r['alt']}" for r in rows]
    return f"Ranked variants, shortlist of {len(state.shortlist)} (stub)"


def _shortlist_genes(store: JobStore, job_id: uuid.UUID, keys: list[str]) -> dict[str, dict]:
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT v.id, concat_ws(':', v.chrom, v.pos, v.ref, v.alt) AS key, a.gene, a.hgvs "
            "FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id "
            "WHERE v.job_id = %s AND concat_ws(':', v.chrom, v.pos, v.ref, v.alt) = ANY(%s)",
            (job_id, keys),
        ).fetchall()
    return {row["key"]: row for row in rows}


def _save_papers(store: JobStore, job_id: uuid.UUID, found: list[tuple[uuid.UUID, dict]]) -> None:
    """Replace this job's paper links. papers is shared by all jobs, so its rows are upserted."""
    with store.connect() as conn, conn.transaction():
        conn.execute(
            "DELETE FROM variant_papers WHERE variant_id IN "
            "(SELECT id FROM variants WHERE job_id = %s)",
            (job_id,),
        )
        # One fixed order, so two jobs saving the same papers cannot deadlock.
        for variant_id, paper in sorted(found, key=lambda item: item[1]["pmid"]):
            paper_id = conn.execute(
                "INSERT INTO papers (pmid, title, abstract, journal, year) VALUES "
                "(%(pmid)s, %(title)s, NULLIF(%(abstract)s, ''), %(journal)s, %(year)s) "
                "ON CONFLICT (pmid) DO UPDATE SET title = EXCLUDED.title, "
                "abstract = COALESCE(EXCLUDED.abstract, papers.abstract), "
                "journal = EXCLUDED.journal, year = EXCLUDED.year RETURNING id",
                paper,
            ).fetchone()["id"]
            conn.execute(
                "INSERT INTO variant_papers (variant_id, paper_id, score, summary) "
                "VALUES (%s, %s, %s, %s)",
                (variant_id, paper_id, paper["score"], paper["summary"]),
            )


async def papers(state: PipelineState, ctx: StepContext) -> str:
    job_id = uuid.UUID(state.job_id)
    variants = await asyncio.to_thread(_shortlist_genes, ctx.store, job_id, state.shortlist)
    found = []
    for key in state.shortlist:
        if (variant := variants.get(key)) is None:
            continue
        try:
            # No rsID: the annotations table does not store one yet.
            results = await asyncio.to_thread(find_papers, variant["gene"], None, variant["hgvs"])
        except (HTTPException, OSError, ValueError) as exc:  # no source answered
            ctx.event("papers", f"Paper search failed for {key} ({type(exc).__name__})", "warning")
            continue
        # Without any match a paper scores at most the recency bonus: it is off-topic.
        found += [(variant["id"], paper) for paper in results if paper["score"] > RECENCY_WEIGHT]
    await asyncio.to_thread(_save_papers, ctx.store, job_id, found)
    state.n_papers = len({paper["pmid"] for _, paper in found})
    with_papers = len({variant_id for variant_id, _ in found})
    await _pause()
    return f"Found {state.n_papers} papers for {with_papers} of {len(state.shortlist)} variants"


async def explain(state: PipelineState, ctx: StepContext) -> str:  # real: L-01, T-24 (Rimon)
    await _pause()
    state.n_claims = 2 * len(state.shortlist)
    return f"Wrote {state.n_claims} claims (stub)"


async def verify_report(state: PipelineState, ctx: StepContext) -> str:  # real: T-25, T-27
    await _pause()
    state.n_claims_verified = state.n_claims
    state.report_ready = True
    with ctx.store.connect() as conn:
        row = conn.execute(
            "SELECT filename FROM jobs WHERE id = %s", (uuid.UUID(state.job_id),)
        ).fetchone()
    report.save_report(
        ctx.store,
        state.job_id,
        report.dummy_report_markdown(state, row["filename"] if row else "?"),
    )
    return f"Verified {state.n_claims_verified} claims, placeholder report ready (stub)"


STEP_FUNCS: dict[str, StepFn] = {
    "read_vcf": read_vcf,
    "detect_build": detect_build,
    "qc_filter": qc_filter,
    "annotate": annotate,
    "rank": rank,
    "papers": papers,
    "explain": explain,
    "verify_report": verify_report,
}
assert list(STEP_FUNCS) == STEPS, "STEP_FUNCS must match STEPS order"


# runner


def _load_state(job: dict) -> PipelineState:
    data = dict(job.get("state_json") or {})
    data.setdefault("job_id", str(job["id"]))
    data.setdefault("file_path", job["file_path"])
    if "qc" not in data and (job.get("params") or {}).get("qc"):
        data["qc"] = QCParams(**job["params"]["qc"]).model_dump()
    return PipelineState.model_validate(data)


def _first_step_to_run(last_done: str | None) -> int:
    if last_done is None:
        return 0
    if last_done not in STEPS:
        raise ValueError(f"unknown step in jobs.step: {last_done!r}")
    return STEPS.index(last_done) + 1


async def run_job(job: dict, store: JobStore) -> None:
    """Run (or resume) a job. The worker marks it done when this returns, failed if it raises."""
    state = _load_state(job)
    ctx = StepContext(job=job, store=store)
    start = _first_step_to_run(job.get("step"))
    if start:
        ctx.event(None, f"resuming after step {STEPS[start - 1]}")
    for name in STEPS[start:]:
        ctx.event(name, f"{name} started")
        try:
            message = await STEP_FUNCS[name](state, ctx)
        except VcfError as exc:
            raise JobFailed(exc.code, exc.message, line=exc.line) from exc
        store.save_progress(job["id"], name, state.model_dump(mode="json"))
        ctx.event(name, message)

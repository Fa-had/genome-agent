"""The 8-step pipeline. Every step is real; the report is Markdown and PDF (T-27).

The worker calls run_job(job, store). Rules for every step:
  - idempotent: running it twice gives the same result and no duplicate rows
  - results are saved with store.writing(job_id), so a run that lost its job writes nothing
  - after a step finishes, run_job saves jobs.step + jobs.state_json (resume after a crash)
  - a step returns a short message; run_job writes it to job_events for the UI

A step keeps its signature; the real code lives in its own module (bio/, tools/, agents/, llm/)
and the step function calls it.
"""

import asyncio
import logging
import os
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http.client import HTTPException

from psycopg.types.json import Jsonb

from agents.citation_verifier import Evidence, verify_evidence, verify_with_retry
from agents.explain import MAX_PAPERS, explain_variant
from agents.literature_agent import RECENCY_WEIGHT, find_papers
from agents.state import (
    ANNOTATION_INCOMPLETE,
    CLINVAR_MISSING,
    EXPLAIN_TOP,
    STEPS,
    Claim,
    JobFailed,
    PipelineState,
    QCParams,
)
from agents.steps import ingest, report
from bio.annotation import annotate_job, coverage
from bio.prioritiser import rank_variants
from bio.vcf import VcfError
from llm.client import ANSWER_EVENT, CACHED_EVENT, LLMError
from worker.store import JobStore

log = logging.getLogger("pipeline")

# Seconds to pause after each step. Set it only to make the progress visible in a demo.
STUB_DELAY = float(os.environ.get("PIPELINE_STUB_DELAY") or 0)
DEFAULT_SHORTLIST_SIZE = 10  # when the job has no shortlist_size param

# Typical use of one explain call. A second request must leave this much for each variant to come.
TOKENS_PER_VARIANT = 4_500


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
    state.n_annotated, total, asked, unanswered = await asyncio.to_thread(
        annotate_job, ctx.store, uuid.UUID(state.job_id), state.build,
        legacy_mitochondria=any(warning.startswith("Legacy hg19 chrM") for warning in state.build_warnings),
    )
    state.annotation_incomplete = unanswered * 2 > asked
    if unanswered:
        what = ANNOTATION_INCOMPLETE if state.annotation_incomplete else "Some annotation requests failed"
        ctx.event(
            "annotate", f"{what}. {unanswered} of {asked} variants were not checked in gnomAD, "
            "so they get no rarity points.", "warning",
        )
    found = await asyncio.to_thread(coverage, ctx.store, uuid.UUID(state.job_id), state.build)
    state.clinvar_missing = found["clinvar"] * 100 < found["total"]
    if state.clinvar_missing:
        why = ""
        if not found["has_table"]:
            why = f" No ClinVar data for {state.build} is loaded on this server."
            log.warning("clinvar_local has no %s rows, run scripts/load_clinvar.py", state.build)
        ctx.event(
            "annotate", f"{CLINVAR_MISSING}. {found['clinvar']} of {found['total']} variants "
            f"were found.{why}", "warning",
        )
    if found["total"] and not found["cadd"]:
        ctx.event(
            "annotate", f"No CADD score was found for any of the {found['total']} variants, so "
            "their research priority scores can be lower than in other jobs.", "warning",
        )
    await _pause()
    return f"Annotated {state.n_annotated} of {total} QC-passing variants with gene and consequence"


async def rank(state: PipelineState, ctx: StepContext) -> str:  # T-16
    job_id = uuid.UUID(state.job_id)
    size = (ctx.job.get("params") or {}).get("shortlist_size") or DEFAULT_SHORTLIST_SIZE
    with ctx.store.connect() as conn:
        rows = conn.execute(
            "SELECT v.id, v.chrom, v.pos, v.ref, v.alt, v.qual, a.consequence, a.gnomad_af, "
            "a.clinvar_sig, a.clinvar_review, a.cadd, a.sift, a.polyphen, "
            "(a.raw->>'gnomad_checked')::boolean AS gnomad_checked "
            "FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id "
            "WHERE v.job_id = %s AND v.passed_qc",
            (job_id,),
        ).fetchall()
    ranked = rank_variants(rows)
    updates = [
        (p.score, Jsonb(p.breakdown), Jsonb(p.flags), place, place <= size, row["id"])
        for place, (row, p) in enumerate(ranked, 1)
    ]
    with ctx.store.writing(job_id) as conn, conn.cursor() as cursor:
        # Clear the job first, so a retry leaves nothing from an earlier run.
        cursor.execute(
            "UPDATE variants SET priority_score = NULL, score_breakdown = NULL, flags = NULL, "
            "rank = NULL, shortlisted = false WHERE job_id = %s",
            (job_id,),
        )
        cursor.executemany(
            "UPDATE variants SET priority_score = %s, score_breakdown = %s, flags = %s, "
            "rank = %s, shortlisted = %s WHERE id = %s",
            updates,
        )
    state.shortlist = [f"{r['chrom']}:{r['pos']}:{r['ref']}:{r['alt']}" for r, _ in ranked[:size]]
    await _pause()
    return (
        f"Ranked {len(ranked)} variants by research priority score, "
        f"shortlist of {len(state.shortlist)}"
    )


def _shortlist_genes(store: JobStore, job_id: uuid.UUID, keys: list[str]) -> dict[str, dict]:
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT v.id, concat_ws(':', v.chrom, v.pos, v.ref, v.alt) AS key, a.gene, a.hgvs, "
            "a.raw->>'rsid' AS rsid "
            "FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id "
            "WHERE v.job_id = %s AND concat_ws(':', v.chrom, v.pos, v.ref, v.alt) = ANY(%s)",
            (job_id, keys),
        ).fetchall()
    return {row["key"]: row for row in rows}


def _save_papers(store: JobStore, job_id: uuid.UUID, found: list[tuple[uuid.UUID, dict]]) -> None:
    """Replace this job's paper links. papers is shared by all jobs, so its rows are upserted."""
    with store.writing(job_id) as conn:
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
            results = await asyncio.to_thread(
                find_papers, variant["gene"], variant["rsid"], variant["hgvs"]
            )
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


def _load_sources(store: JobStore, job_id: uuid.UUID, keys: list[str]) -> dict[str, dict]:
    """Load what the LLM may see for each variant key: annotation, ClinVar record and papers."""
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT v.id, v.chrom, v.pos, v.ref, v.alt, a.gene, a.hgvs, a.consequence, "
            "a.clinvar_id, a.clinvar_sig, a.clinvar_review, a.raw->>'rsid' AS rsid, "
            "a.raw->>'hgvs_p' AS protein "
            "FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id "
            "WHERE v.job_id = %s AND concat_ws(':', v.chrom, v.pos, v.ref, v.alt) = ANY(%s)",
            (job_id, keys),
        ).fetchall()
        # pmid breaks ties: the same order gives the same prompt, so a retry hits the LLM cache.
        paper_rows = conn.execute(
            "SELECT vp.variant_id, p.pmid, p.title, p.abstract FROM variant_papers vp "
            "JOIN papers p ON p.id = vp.paper_id WHERE vp.variant_id = ANY(%s) "
            "ORDER BY vp.score DESC, p.pmid",
            ([row["id"] for row in rows],),
        ).fetchall()
    sources = {}
    for row in rows:
        clinvar = None
        # MyVariant can give an ID without a significance. That is nothing to explain or cite.
        if row["clinvar_id"] and row["clinvar_sig"]:
            clinvar = {
                "variation_id": row["clinvar_id"].removeprefix("VCV"),
                "clnsig": row["clinvar_sig"],
                "review_status": row["clinvar_review"],
                "gene": row["gene"],
            }
        sources[f"{row['chrom']}:{row['pos']}:{row['ref']}:{row['alt']}"] = {
            "row": row,
            "clinvar": clinvar,
            "papers": [paper for paper in paper_rows if paper["variant_id"] == row["id"]],
        }
    return sources


def _evidence(source: dict | None) -> Evidence:
    """What the verifier may accept for one variant: exactly the records the LLM was shown."""
    if source is None:
        return Evidence()
    return Evidence(
        clinvar=[source["clinvar"]] if source["clinvar"] else [],
        papers=source["papers"][:MAX_PAPERS],
        gene=source["row"]["gene"],
        hgvs=source["row"]["hgvs"],
        rsid=source["row"]["rsid"],
        protein=source["row"]["protein"],
    )


def _save_claims(store: JobStore, job_id: uuid.UUID, found: list[tuple[uuid.UUID, Claim]]) -> None:
    """Replace this job's claims in one transaction, so a retry never duplicates or loses them."""
    with store.writing(job_id) as conn:
        conn.execute("DELETE FROM claims WHERE job_id = %s", (job_id,))
        for variant_id, claim in found:
            conn.execute(
                # Only the verify step may set verified to true. clock_timestamp() keeps the
                # order of the claims; now() is the same for the whole transaction.
                "INSERT INTO claims (job_id, variant_id, sentence, source_ids, verified, "
                "reject_reason, created_at) VALUES (%s, %s, %s, %s, false, %s, clock_timestamp())",
                (job_id, variant_id, claim.sentence, Jsonb(claim.source_ids), claim.reject_reason),
            )


async def _first_answers(
    ctx: StepContext, job_id: uuid.UUID, sources: dict[str, dict]
) -> dict[str, list[Claim]]:
    """Ask once for every variant, then once more (with one JSON retry) where no answer came.

    An error never stops the other variants. If the budget is used up, their calls cost nothing.
    """
    answers: dict[str, list[Claim]] = {}
    for again in (False, True):
        missing = [key for key in sources if key not in answers]
        for index, key in enumerate(missing):
            source = sources[key]
            row = source["row"]
            keep = len(missing) - index - 1
            try:
                answers[key] = await explain_variant(
                    ctx.store, job_id, row, row, source["clinvar"], source["papers"],
                    keep_requests=keep, keep_tokens=keep * TOKENS_PER_VARIANT,
                    json_retries=int(again),
                )
            except LLMError as exc:
                action = "Could not explain" if again else "No answer yet for"
                ctx.event("explain", f"{action} {key}: {exc}", "warning")
    return answers


def _claim_writer(
    ctx: StepContext, job_id: uuid.UUID, key: str, source: dict, first: list[Claim]
) -> Callable[[list[Claim]], Awaitable[list[Claim]]]:
    """Return the `generate` function of verify_with_retry for one variant and its first answer."""
    row = source["row"]

    async def generate(feedback: list[Claim]) -> list[Claim]:
        if not feedback:
            return first
        try:
            return await explain_variant(
                ctx.store, job_id, row, row, source["clinvar"], source["papers"],
                feedback=feedback, json_retries=0,
            )
        except LLMError as exc:
            # The claims that already passed are kept, so a failed retry is not an error.
            ctx.event("explain", f"No more retries for {key}: {exc}", "warning")
            return []

    return generate


async def explain(state: PipelineState, ctx: StepContext) -> str:
    """Write cited claims for the top variants of the shortlist (T-24, T-25).

    Every variant gets its first try before any retry or correction, so these only use what is left
    of the job budget. The LLM gets up to two chances to correct the claims that the verifier
    rejects; claims that still fail are saved with their reject_reason, for the audit. All are
    saved as unverified until the verify step checks them.
    LLM trouble never fails the job: the claims written so far are kept and the report can
    still show the annotations.
    """
    job_id = uuid.UUID(state.job_id)
    keys = state.shortlist[:EXPLAIN_TOP]
    sources = await asyncio.to_thread(_load_sources, ctx.store, job_id, keys)
    # A variant without any source needs no LLM call, so no budget is kept for it either.
    with_source = {
        key: sources[key] for key in keys if key in sources and _evidence(sources[key]).source_ids
    }
    answers = await _first_answers(ctx, job_id, with_source)
    found = []
    for key, source in with_source.items():
        if key not in answers:
            continue
        rejected: list[Claim] = []
        claims = await verify_with_retry(
            _claim_writer(ctx, job_id, key, source, answers[key]), _evidence(source),
            rejected=rejected,
        )
        row = source["row"]
        found += [(row["id"], claim) for claim in claims + rejected]
    await asyncio.to_thread(_save_claims, ctx.store, job_id, found)
    state.n_claims = len(found)
    passed = [variant_id for variant_id, claim in found if claim.reject_reason is None]
    explained = len(set(passed))
    await _pause()
    n_rejected = len(found) - len(passed)
    rejected_text = f", {n_rejected} rejected" if n_rejected else ""
    return f"Wrote {len(passed)} claims for {explained} of {len(keys)} variants{rejected_text}"


def _load_claims(store: JobStore, job_id: uuid.UUID) -> list[dict]:
    with store.connect() as conn:
        return conn.execute(
            "SELECT c.id, c.sentence, c.source_ids, c.reject_reason, "
            "v.chrom || ':' || v.pos || ':' || v.ref || ':' || v.alt AS variant_key "
            "FROM claims c LEFT JOIN variants v ON v.id = c.variant_id "
            "WHERE c.job_id = %s ORDER BY c.created_at, c.id",
            (job_id,),
        ).fetchall()


def _save_verdicts(
    store: JobStore, job_id: uuid.UUID, verdicts: list[tuple[uuid.UUID, Claim]]
) -> None:
    with store.writing(job_id) as conn:
        for claim_id, claim in verdicts:
            conn.execute(
                "UPDATE claims SET verified = %s, reject_reason = %s WHERE id = %s",
                (claim.verified, claim.reject_reason, claim_id),
            )


async def verify_report(state: PipelineState, ctx: StepContext) -> str:  # PDF: T-27
    """Check every saved claim against the database and build the report from verified ones (T-25).

    The explain step already checked its claims, but this is the last gate before the report. Any
    stored rejection (from explain or an earlier verify run) is final: it can only remove claims,
    never add one. Claims not yet rejected are checked against the evidence stored now.
    """
    job_id = uuid.UUID(state.job_id)
    rows = await asyncio.to_thread(_load_claims, ctx.store, job_id)
    keys = list(dict.fromkeys(row["variant_key"] for row in rows if row["variant_key"]))
    sources = await asyncio.to_thread(_load_sources, ctx.store, job_id, keys) if keys else {}
    # All claims of one variant are checked together, so a repeated claim is found and kept once.
    by_variant: dict[str | None, list[dict]] = {}
    verdicts = []
    for row in rows:
        if row.get("reject_reason") is not None:
            # Already rejected (explain or an earlier verify run): final, even if evidence changed.
            claim = Claim(
                sentence=row["sentence"], source_ids=row["source_ids"],
                verified=False, reject_reason=row["reject_reason"],
            )
            verdicts.append((row["id"], claim))
        else:
            by_variant.setdefault(row["variant_key"], []).append(row)
    for key, group in by_variant.items():
        claims = [
            Claim(sentence=row["sentence"], source_ids=row["source_ids"], variant_key=key)
            for row in group
        ]
        checked = verify_evidence(claims, _evidence(sources.get(key)))
        verdicts += [(row["id"], claim) for row, claim in zip(group, checked, strict=True)]
    await asyncio.to_thread(_save_verdicts, ctx.store, job_id, verdicts)
    verified = [claim for _, claim in verdicts if claim.verified]
    state.n_claims_verified = len(verified)
    state.report_ready = True
    job, shortlist, usage = await asyncio.to_thread(_report_data, ctx.store, job_id)
    markdown = report.report_markdown(
        state, job["filename"] if job else "?", verified, shortlist, usage
    )
    report.save_report(ctx.store, state.job_id, markdown)
    await _pause()
    return f"Verified {len(verified)} of {len(rows)} claims, report ready"


def _report_data(store: JobStore, job_id: uuid.UUID) -> tuple[dict | None, list[dict], dict]:
    """Filename, the shortlist in rank order (as the Variants tab) and the job's AI usage."""
    with store.connect() as conn:
        job = conn.execute(
            "SELECT filename, llm_requests, tokens_in, tokens_out FROM jobs WHERE id = %s",
            (job_id,),
        ).fetchone()
        shortlist = conn.execute(
            "SELECT v.chrom, v.pos, v.ref, v.alt, v.priority_score, v.score_breakdown, "
            "v.flags, a.gene, a.clinvar_id, a.clinvar_sig, a.clinvar_review, "
            # Same paper order as the explain prompt: best paper first.
            "(SELECT array_agg(p.pmid ORDER BY vp.score DESC, p.pmid) FROM variant_papers vp "
            " JOIN papers p ON p.id = vp.paper_id WHERE vp.variant_id = v.id) AS pmids "
            "FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id "
            "WHERE v.job_id = %s AND v.shortlisted ORDER BY v.rank",
            (job_id,),
        ).fetchall()
        # Written by llm/client.py after a valid answer, so a provider that failed is not named.
        # Like jobs.llm_requests, they cover every run of a retried job.
        events = conn.execute(
            "SELECT DISTINCT message FROM job_events WHERE job_id = %s AND message LIKE ANY(%s) "
            "ORDER BY message",
            (job_id, [ANSWER_EVENT + "%", CACHED_EVENT + "%"]),
        ).fetchall()
    messages = [row["message"] for row in events]
    usage = {
        "requests": job["llm_requests"] if job else 0,
        "tokens_in": job["tokens_in"] if job else 0,
        "tokens_out": job["tokens_out"] if job else 0,
        "models": [
            m.removeprefix(ANSWER_EVENT) for m in messages if m.startswith(ANSWER_EVENT)
        ],
        "cached_models": [
            m.removeprefix(CACHED_EVENT) for m in messages if m.startswith(CACHED_EVENT)
        ],
    }
    return job, shortlist, usage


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

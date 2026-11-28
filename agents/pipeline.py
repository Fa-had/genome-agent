"""The 8-step pipeline (T-07). Every step is a STUB for now.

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
from dataclasses import dataclass
from typing import Awaitable, Callable

from agents.state import STEPS, PipelineState, QCParams
from worker.store import JobStore

log = logging.getLogger("pipeline")

# Pause per stub step so the UI progress is visible in demos. Set 0 in tests.
STUB_DELAY = float(os.environ.get("PIPELINE_STUB_DELAY", "1.0"))


@dataclass
class StepContext:
    job: dict
    store: JobStore

    def event(self, step: str, message: str, level: str = "info") -> None:
        self.store.add_event(self.job["id"], step, message, level)


StepFn = Callable[[PipelineState, StepContext], Awaitable[str]]


async def _pause() -> None:
    if STUB_DELAY > 0:
        await asyncio.sleep(STUB_DELAY)


# ---- stubs: replace one by one ------------------------------------------------------------


async def read_vcf(state: PipelineState, ctx: StepContext) -> str:  # real: T-10 (Arif)
    await _pause()
    state.n_variants = 100
    return f"Read {state.n_variants} variants (stub)"


async def detect_build(state: PipelineState, ctx: StepContext) -> str:  # real: T-10, B-01 (Arif)
    await _pause()
    state.build = "GRCh38"
    return f"Detected genome build {state.build} (stub)"


async def qc_filter(state: PipelineState, ctx: StepContext) -> str:  # real: T-10, T-12
    await _pause()
    state.n_passed_qc = int(state.n_variants * 0.8)
    return f"{state.n_passed_qc} of {state.n_variants} variants passed QC (stub)"


async def annotate(state: PipelineState, ctx: StepContext) -> str:  # real: T-15 (Arif)
    await _pause()
    state.n_annotated = state.n_passed_qc
    return f"Annotated {state.n_annotated} variants (stub)"


async def rank(state: PipelineState, ctx: StepContext) -> str:  # real: T-16 (Arif)
    await _pause()
    state.shortlist = [f"1:{1000 + i}:A:G" for i in range(10)]
    return f"Ranked variants, shortlist of {len(state.shortlist)} (stub)"


async def papers(state: PipelineState, ctx: StepContext) -> str:  # real: T-18, T-20 (Rimon)
    await _pause()
    state.n_papers = 3 * len(state.shortlist)
    return f"Found {state.n_papers} papers (stub)"


async def explain(state: PipelineState, ctx: StepContext) -> str:  # real: L-01, T-24 (Rimon)
    await _pause()
    state.n_claims = 2 * len(state.shortlist)
    return f"Wrote {state.n_claims} claims (stub)"


async def verify_report(state: PipelineState, ctx: StepContext) -> str:  # real: T-25, T-27
    await _pause()
    state.n_claims_verified = state.n_claims
    state.report_ready = True
    return f"Verified {state.n_claims_verified} claims, report ready (stub)"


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


# ---- runner ---------------------------------------------------------------------------------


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
        message = await STEP_FUNCS[name](state, ctx)
        store.save_progress(job["id"], name, state.model_dump(mode="json"))
        ctx.event(name, message)

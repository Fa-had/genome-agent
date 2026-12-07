import asyncio
import uuid

import pytest
from pydantic import ValidationError

import agents.pipeline as pipeline
from agents.state import STEPS, Claim, PipelineState


class FakeStore:
    def __init__(self):
        self.progress: list[tuple[str, dict]] = []
        self.events: list[tuple[str | None, str]] = []

    def save_progress(self, job_id, step, state):
        self.progress.append((step, state))

    def add_event(self, job_id, step, message, level="info"):
        self.events.append((step, message))


@pytest.fixture(autouse=True)
def fake_steps(monkeypatch):
    """These tests are about run_job (order, saving, resume), so every step is a trivial fake.
    The real steps are tested in tests/integration/test_ingest_steps.py."""
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    fakes = {}
    for name in STEPS:

        async def fake(state, ctx, _name=name):
            state.n_variants += 1
            return f"{_name} finished"

        fakes[name] = fake
    monkeypatch.setattr(pipeline, "STEP_FUNCS", fakes)


def make_job(**kw):
    return {"id": uuid.uuid4(), "file_path": "/data/uploads/demo.vcf", "params": {}, **kw}


def run(job, store):
    asyncio.run(pipeline.run_job(job, store))


def test_runs_all_8_steps_in_order_and_saves_progress_after_each():
    store = FakeStore()
    run(make_job(), store)
    assert [s for s, _ in store.progress] == STEPS
    assert store.progress[-1][1]["n_variants"] == 8  # each fake step ran once


def test_each_step_writes_a_started_and_a_done_event():
    store = FakeStore()
    run(make_job(), store)
    for step in STEPS:
        assert sum(1 for s, _ in store.events if s == step) == 2


def test_resume_skips_completed_steps_and_keeps_saved_state():
    store = FakeStore()
    saved = {
        "job_id": "x",
        "file_path": "f",
        "n_variants": 100,
        "n_passed_qc": 80,
        "build": "GRCh38",
    }
    run(make_job(step="qc_filter", state_json=saved), store)
    assert [s for s, _ in store.progress] == STEPS[3:]  # annotate onward
    assert store.progress[0][1]["n_passed_qc"] == 80
    assert any("resuming after step qc_filter" in m for _, m in store.events)


def test_unknown_saved_step_is_an_error():
    with pytest.raises(ValueError):
        run(make_job(step="nonsense"), FakeStore())


def test_state_survives_a_json_round_trip():
    store = FakeStore()
    run(make_job(), store)
    state = PipelineState.model_validate(store.progress[-1][1])
    assert PipelineState.model_validate(state.model_dump(mode="json")) == state


def test_qc_params_from_job_params():
    store = FakeStore()
    run(make_job(params={"qc": {"min_qual": 50, "min_dp": 20}}), store)
    assert store.progress[0][1]["qc"]["min_qual"] == 50


def test_claim_needs_at_least_one_valid_source_id():
    assert Claim(sentence="Pathogenic in ClinVar.", source_ids=["VCV:000012345"]).verified is False
    with pytest.raises(ValidationError):
        Claim(sentence="No source.", source_ids=[])
    with pytest.raises(ValidationError):
        Claim(sentence="Bad id.", source_ids=["not an id"])
    with pytest.raises(ValidationError):
        Claim(sentence="", source_ids=["PMID:1"])


def test_claim_dedupes_source_ids():
    c = Claim(sentence="Two papers.", source_ids=["PMID:1", "PMID:2", "PMID:1"])
    assert c.source_ids == ["PMID:1", "PMID:2"]

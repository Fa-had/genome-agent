import asyncio
import re
from unittest.mock import MagicMock, call
from uuid import uuid4

import pytest

from agents import pipeline
from agents.state import PipelineState
from tests.helpers_vcf import HEADER_META, row, write_vcf
from worker.store import JobStore


@pytest.fixture
def step_job(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    store = MagicMock(spec=JobStore)
    conn = store.connect.return_value.__enter__.return_value
    job_id = uuid4()
    path = write_vcf(
        tmp_path / "synthetic.vcf",
        [row(chrom="chr1", alt="G,T"), row(), row(pos=200, alt="<DEL>")],
        [*HEADER_META, "##reference=GRCh38"],
    )
    job = {"id": job_id, "file_path": str(path), "params": {}}
    state = PipelineState(job_id=str(job_id), file_path=str(path))
    return state, pipeline.StepContext(job, store), conn


def run_step(name, state, context):
    return asyncio.run(pipeline.STEP_FUNCS[name](state, context))


def test_read_vcf_splits_and_deduplicates_variants(step_job):
    state, context, conn = step_job
    run_step("read_vcf", state, context)

    assert (state.n_records, state.n_variants, state.reference) == (3, 2, "GRCh38")
    assert state.skipped == {"symbolic_or_breakend": 1}
    cursor = conn.cursor.return_value.__enter__.return_value
    copy = cursor.copy.return_value.__enter__.return_value
    job_id = context.job["id"]
    assert copy.write_row.call_args_list == [
        call((job_id, "1", 100, "A", "G", 50.0, 20, "PASS")),
        call((job_id, "1", 100, "A", "T", 50.0, 20, "PASS")),
    ]


def test_detect_build_saves_user_confirmation(step_job):
    state, context, conn = step_job
    context.job["params"]["confirmed_build"] = "GRCh37"
    conn.execute.return_value.fetchall.return_value = [{"chrom": "1", "pos": 100, "ref": "A"}]

    assert run_step("detect_build", state, context) == "User confirmed genome build GRCh37"
    assert (state.build, state.build_method, state.build_assumed) == (
        "GRCh37", "user_confirmation", False,
    )
    assert conn.execute.call_args.args[1] == ("GRCh37", context.job["id"])


def test_qc_filter_saves_counts_and_marks_failing_variants(step_job):
    state, context, conn = step_job
    state.qc.min_qual = 40
    passing, failing = uuid4(), uuid4()
    conn.execute.return_value.fetchall.return_value = [
        {"id": passing, "qual": 50, "dp": 20, "filter": "PASS"},
        {"id": failing, "qual": 35, "dp": 20, "filter": "PASS"},
    ]

    assert run_step("qc_filter", state, context) == "1 of 2 variants passed QC"
    assert state.n_passed_qc == 1 and state.qc_fail_reasons == {"low_qual": 1}
    assert conn.execute.call_args.args[1] == ([failing], context.job["id"])


@pytest.mark.parametrize(
    "step, inputs, output, expected",
    [
        ("papers", {"shortlist": ["1:100:A:G", "1:101:C:T"]}, "n_papers", 6),
        ("explain", {"shortlist": ["1:100:A:G"]}, "n_claims", 2),
    ],
)
def test_placeholder_step_updates_its_result(step_job, step, inputs, output, expected):
    state, context, _ = step_job
    state = state.model_copy(update=inputs)
    assert "(stub)" in run_step(step, state, context)
    assert getattr(state, output) == expected
    context.store.connect.assert_not_called()


@pytest.mark.parametrize("params, size", [({}, 10), ({"shortlist_size": 3}, 3)])
def test_rank_shortlists_the_highest_scores(step_job, params, size):
    state, context, conn = step_job
    context.job["params"] = params
    rows = [
        {"id": uuid4(), "chrom": "1", "pos": pos, "ref": "A", "alt": "G", "qual": 50}
        for pos in range(12, 0, -1)
    ]
    rows[0]["consequence"] = "stop_gained"  # pos 12 scores highest, the others tie
    conn.execute.return_value.fetchall.return_value = rows

    message = run_step("rank", state, context)

    expected = ["1:12:A:G", *(f"1:{pos}:A:G" for pos in range(1, 12))][:size]
    assert state.shortlist == expected
    assert message == f"Ranked 12 variants by research priority score, shortlist of {size}"
    updates = conn.cursor.return_value.__enter__.return_value.executemany.call_args.args[1]
    assert [update[3] for update in updates] == list(range(1, 13))
    assert sum(update[4] for update in updates) == size


def test_report_contains_no_source_id_outside_evidence_set(step_job, fixture_ai_answer):
    state, context, conn = step_job
    claims = fixture_ai_answer["answer"]["claims"]
    evidence = set(fixture_ai_answer["evidence_ids"])
    source_ids = {source for claim in claims for source in claim["source_ids"]}
    assert source_ids - evidence  # The fixture includes an unsupported source.
    state.n_records, state.n_variants, state.n_passed_qc = 3, 2, 1
    state.n_claims = len(claims)
    conn.execute.return_value.fetchone.return_value = {"filename": "synthetic.vcf"}
    conn.execute.return_value.fetchall.return_value = claims

    run_step("verify_report", state, context)

    sql, (job_id, markdown) = conn.execute.call_args.args
    assert "INSERT INTO reports" in sql and job_id == context.job["id"]
    assert state.report_ready and "| Passed QC | 1 |" in markdown
    assert "Research use only" in markdown
    assert set(re.findall(r"\b[A-Z][A-Z0-9_]*:[A-Za-z0-9._-]+", markdown)) <= evidence
    assert claims[1]["sentence"] not in markdown

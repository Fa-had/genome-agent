import asyncio
import json
import os
import re
from unittest.mock import MagicMock, call
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

from agents import explain, pipeline
from agents.state import PipelineState
from llm.client import LLMError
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


def test_rank_keeps_database_order_in_canonical_variant_keys(step_job):
    state, context, conn = step_job
    conn.execute.return_value.fetchall.return_value = [
        {"chrom": "2", "pos": 42, "ref": "C", "alt": "T"},
        {"chrom": "1", "pos": 100, "ref": "A", "alt": "G"},
    ]
    run_step("rank", state, context)

    sql, args = conn.execute.call_args.args
    assert "passed_qc" in sql and "ORDER BY qual DESC NULLS LAST" in sql and "LIMIT 10" in sql
    assert args == (context.job["id"],)
    assert state.shortlist == ["2:42:C:T", "1:100:A:G"]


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


BRCA1, TP53 = "17:100:A:G", "17:200:C:T"


def found_paper(pmid, score=0.5, abstract="One. Two. Three."):
    return {
        "pmid": pmid, "title": f"Title {pmid}", "year": 2020, "journal": "Test Journal",
        "score": score, "summary": f"Summary {pmid}.",
        "abstract": abstract,
    }


@pytest.fixture
def papers_job(monkeypatch):
    """A job with two annotated variants in a real Postgres; find_papers is always a fake."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    store = JobStore(url)
    with store.connect() as conn:
        user = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, 'fixture') RETURNING id",
            (f"{uuid4().hex}@example.test",),
        ).fetchone()["id"]
        job = conn.execute(
            "INSERT INTO jobs (user_id, filename, file_path) VALUES (%s, 'f', 'f') RETURNING id",
            (user,),
        ).fetchone()["id"]
        for key, gene, hgvs in ((BRCA1, "BRCA1", "c.1A>G"), (TP53, "TP53", None)):
            conn.execute(
                "WITH v AS (INSERT INTO variants (job_id, chrom, pos, ref, alt) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id) "
                "INSERT INTO annotations (variant_id, gene, hgvs) SELECT id, %s, %s FROM v",
                (job, *key.split(":"), gene, hgvs),
            )
    state = PipelineState(job_id=str(job), file_path="f", shortlist=[BRCA1, TP53])
    yield state, pipeline.StepContext({"id": job}, store)
    with store.connect() as conn:
        conn.execute("DELETE FROM users WHERE id = %s", (user,))
        conn.execute("DELETE FROM papers WHERE pmid LIKE '99000%'")


def fake_search(monkeypatch, answers):
    """Answer by gene; an exception as the answer is raised. Returns the arguments received."""
    calls = []

    def find(gene, rsid, hgvs):
        calls.append((gene, rsid, hgvs))
        answer = answers.get(gene, [])
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(pipeline, "find_papers", find)
    return calls


def saved_papers(context):
    with context.store.connect() as conn:
        rows = conn.execute(
            "SELECT a.gene, p.pmid, p.title, vp.score, vp.summary FROM variant_papers vp "
            "JOIN papers p ON p.id = vp.paper_id JOIN variants v ON v.id = vp.variant_id "
            "JOIN annotations a ON a.variant_id = v.id WHERE v.job_id = %s ORDER BY a.gene, p.pmid",
            (context.job["id"],),
        ).fetchall()
    return [tuple(row.values()) for row in rows]


def test_papers_step_twice_gives_the_same_rows(papers_job, monkeypatch):
    state, context = papers_job
    calls = fake_search(monkeypatch, {
        "BRCA1": [found_paper("990002", 0.9), found_paper("990001")],
        "TP53": [found_paper("990001", 0.4)],  # one paper may support two variants
    })
    expected = [
        ("BRCA1", "990001", "Title 990001", 0.5, "Summary 990001."),
        ("BRCA1", "990002", "Title 990002", 0.9, "Summary 990002."),
        ("TP53", "990001", "Title 990001", 0.4, "Summary 990001."),
    ]
    for _ in range(2):
        assert run_step("papers", state, context) == "Found 2 papers for 2 of 2 variants"
        assert saved_papers(context) == expected
        assert state.n_papers == 2
    assert calls == [("BRCA1", None, "c.1A>G"), ("TP53", None, None)] * 2


def test_papers_step_keeps_the_newest_non_empty_abstract(papers_job, monkeypatch):
    state, context = papers_job
    for found, saved in (
        ("", None), ("Old. Full. Text.", "Old. Full. Text."),
        ("New. Full. Text.", "New. Full. Text."), ("", "New. Full. Text."),
    ):
        fake_search(monkeypatch, {"BRCA1": [found_paper("990001", abstract=found)]})
        run_step("papers", state, context)
        with context.store.connect() as conn:
            row = conn.execute("SELECT abstract FROM papers WHERE pmid = '990001'").fetchone()
        assert row["abstract"] == saved


def test_papers_step_retry_removes_links_that_are_gone(papers_job, monkeypatch):
    state, context = papers_job
    fake_search(monkeypatch, {"BRCA1": [found_paper("990001"), found_paper("990002")]})
    run_step("papers", state, context)
    fake_search(monkeypatch, {"BRCA1": [found_paper("990002")]})
    run_step("papers", state, context)
    assert [row[1] for row in saved_papers(context)] == ["990002"]


def test_papers_step_accepts_variants_without_papers(papers_job, monkeypatch):
    state, context = papers_job
    fake_search(monkeypatch, {"BRCA1": [found_paper("990001")]})
    assert run_step("papers", state, context) == "Found 1 papers for 1 of 2 variants"
    fake_search(monkeypatch, {})
    assert run_step("papers", state, context) == "Found 0 papers for 0 of 2 variants"
    assert (state.n_papers, saved_papers(context)) == (0, [])


def test_papers_step_does_not_save_off_topic_papers(papers_job, monkeypatch):
    state, context = papers_job
    # 0.1 is the highest score without a match: a paper from this year.
    fake_search(monkeypatch, {"BRCA1": [found_paper("990001", 0.15), found_paper("990002", 0.1)]})
    run_step("papers", state, context)
    assert [row[1] for row in saved_papers(context)] == ["990001"]
    assert state.n_papers == 1


def test_papers_step_continues_after_a_source_failure(papers_job, monkeypatch):
    state, context = papers_job
    fake_search(monkeypatch, {"BRCA1": OSError("secret url"), "TP53": [found_paper("990001")]})
    assert run_step("papers", state, context) == "Found 1 papers for 1 of 2 variants"
    assert [row[0] for row in saved_papers(context)] == ["TP53"]
    with context.store.connect() as conn:
        events = conn.execute(
            "SELECT step, level, message FROM job_events WHERE job_id = %s", (context.job["id"],)
        ).fetchall()
    assert [tuple(event.values()) for event in events] == [
        ("papers", "warning", f"Paper search failed for {BRCA1} (OSError)"),
    ]


BUDGET_ERROR = LLMError("Job LLM budget exhausted")


@pytest.fixture
def explain_job(papers_job, monkeypatch):
    """The papers_job variants with evidence: BRCA1 has a ClinVar record, both have one paper."""
    state, context = papers_job
    fake_search(monkeypatch, {
        "BRCA1": [found_paper("990001")], "TP53": [found_paper("990002")],
    })
    run_step("papers", state, context)
    with context.store.connect() as conn:
        conn.execute(
            "UPDATE annotations SET clinvar_id = 'VCV000012345', clinvar_sig = 'Pathogenic' "
            "WHERE gene = 'BRCA1' AND variant_id IN (SELECT id FROM variants WHERE job_id = %s)",
            (context.job["id"],),
        )
    return state, context


def fake_llm(monkeypatch, errors=None):
    """Cite every record of the prompt in one claim, or raise the error set for that variant key.

    Returns the prompts received."""
    prompts = []

    async def complete_json(_store, _job_id, schema, *, prompt, **_kwargs):
        prompts.append(prompt)
        for key, error in (errors or {}).items():
            if key in prompt:
                raise error
        ids = re.findall(r"^\[(\w+:\d+)\]", prompt, re.MULTILINE)
        # The model claims its sentence is verified: the step must not believe it.
        answer = {"claims": [{"sentence": "A finding.", "source_ids": ids, "verified": True}]}
        return schema.model_validate_json(json.dumps(answer), strict=True)

    monkeypatch.setattr(explain.client, "complete_json", complete_json)
    return prompts


def saved_claims(context):
    with context.store.connect() as conn:
        rows = conn.execute(
            "SELECT a.gene, c.sentence, c.source_ids, c.verified FROM claims c "
            "JOIN annotations a ON a.variant_id = c.variant_id WHERE c.job_id = %s ORDER BY a.gene",
            (context.job["id"],),
        ).fetchall()
    return [tuple(row.values()) for row in rows]


def warnings(context):
    with context.store.connect() as conn:
        rows = conn.execute(
            "SELECT step, message FROM job_events WHERE job_id = %s AND level = 'warning'",
            (context.job["id"],),
        ).fetchall()
    return [tuple(row.values()) for row in rows]


BRCA1_CLAIM = ("BRCA1", "A finding.", ["VCV:000012345", "PMID:990001"], False)
TP53_CLAIM = ("TP53", "A finding.", ["PMID:990002"], False)


def test_explain_step_twice_gives_the_same_unverified_claims(explain_job, monkeypatch):
    state, context = explain_job
    prompts = fake_llm(monkeypatch)
    for _ in range(2):
        assert run_step("explain", state, context) == "Wrote 2 claims for 2 of 2 variants"
        assert saved_claims(context) == [BRCA1_CLAIM, TP53_CLAIM]
        assert state.n_claims == 2
    assert prompts[:2] == prompts[2:]  # equal prompts are answered from the client's cache
    assert warnings(context) == []


@pytest.mark.parametrize("failing, claims", [(BRCA1, []), (TP53, [BRCA1_CLAIM])])
def test_explain_step_stops_but_does_not_fail_without_budget(
    explain_job, monkeypatch, failing, claims,
):
    state, context = explain_job
    prompts = fake_llm(monkeypatch, {failing: BUDGET_ERROR})
    run_step("explain", state, context)
    assert (saved_claims(context), state.n_claims) == (claims, len(claims))
    assert len(prompts) == len(claims) + 1  # nothing is asked after the error
    assert warnings(context) == [
        ("explain", f"Stopped explaining at {failing}: Job LLM budget exhausted"),
    ]


def test_job_finishes_when_the_budget_runs_out(explain_job, monkeypatch):
    state, context = explain_job
    fake_llm(monkeypatch, {BRCA1: BUDGET_ERROR})
    job = {**context.job, "file_path": "f", "step": "papers", "state_json": state.model_dump()}
    asyncio.run(pipeline.run_job(job, context.store))
    with context.store.connect() as conn:
        rows = conn.execute(
            "SELECT step, message FROM job_events WHERE job_id = %s ORDER BY id", (job["id"],)
        ).fetchall()
        saved = conn.execute("SELECT step FROM jobs WHERE id = %s", (job["id"],)).fetchone()
    assert ("explain", "Wrote 0 claims for 0 of 2 variants") in [tuple(r.values()) for r in rows]
    assert saved["step"] == "verify_report"


def test_explain_step_skips_only_the_variant_with_invalid_json(explain_job, monkeypatch):
    state, context = explain_job
    error = LLMError("Provider returned invalid JSON after two retries")
    fake_llm(monkeypatch, {BRCA1: error})
    assert run_step("explain", state, context) == "Wrote 1 claims for 1 of 2 variants"
    assert saved_claims(context) == [TP53_CLAIM]
    assert warnings(context) == [("explain", f"Could not explain {BRCA1}: {error}")]


def test_explain_step_makes_no_llm_call_without_evidence(papers_job, monkeypatch):
    state, context = papers_job  # annotated, but no papers and no ClinVar record
    prompts = fake_llm(monkeypatch)
    assert run_step("explain", state, context) == "Wrote 0 claims for 0 of 2 variants"
    assert (prompts, saved_claims(context), state.n_claims) == ([], [], 0)


def test_explain_step_takes_only_the_top_of_the_shortlist(explain_job, monkeypatch):
    state, context = explain_job
    prompts = fake_llm(monkeypatch)
    monkeypatch.setattr(pipeline, "EXPLAIN_TOP", 1)
    run_step("explain", state, context)
    assert len(prompts) == 1 and BRCA1 in prompts[0]

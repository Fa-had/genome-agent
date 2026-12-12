import asyncio
import os
import re
from unittest.mock import MagicMock, call
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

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
        ("explain", {"shortlist": ["1:100:A:G"]}, "n_claims", 2),
    ],
)
def test_placeholder_step_updates_its_result(step_job, step, inputs, output, expected):
    state, context, _ = step_job
    state = state.model_copy(update=inputs)
    assert "(stub)" in run_step(step, state, context)
    assert getattr(state, output) == expected
    context.store.connect.assert_not_called()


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

import asyncio
import json
import os
import re
from datetime import datetime
from unittest.mock import MagicMock, call
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config

from agents import explain, pipeline
from agents.state import Claim, PipelineState
from agents.steps import report
from llm import client as llm_client
from llm.client import LLMError
from tests.helpers_vcf import HEADER_META, row, write_vcf
from worker.store import JobStore


@pytest.fixture
def step_job(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    store = MagicMock(spec=JobStore)
    store.writing.return_value = store.connect.return_value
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


def test_report_contains_no_source_id_outside_evidence_set(
    step_job, fixture_ai_answer, monkeypatch,
):
    """Must always pass. Runs without Postgres; tests/integration has the full pipeline run."""
    state, context, conn = step_job
    claims = fixture_ai_answer["answer"]["claims"]
    evidence = set(fixture_ai_answer["evidence_ids"])
    source_ids = {source for claim in claims for source in claim["source_ids"]}
    assert source_ids - evidence  # The fixture includes an unsupported source.
    state.n_records, state.n_variants, state.n_passed_qc = 3, 2, 1
    state.n_claims = len(claims)
    rows = [{"id": uuid4(), **claim} for claim in claims]
    abstract = "GENE1 had a single nucleotide substitution."
    source = {
        "row": {"gene": "GENE1", "hgvs": None, "rsid": None, "protein": None},
        "clinvar": None,
        "papers": [{"pmid": "1001", "title": "T", "abstract": abstract}],
    }
    monkeypatch.setattr(pipeline, "_load_claims", lambda *_: rows)
    monkeypatch.setattr(pipeline, "_load_sources", lambda *_: {"1:100:A:G": source})
    conn.execute.return_value.fetchone.return_value = {
        "filename": "synthetic.vcf", "llm_requests": 0, "tokens_in": 0, "tokens_out": 0,
    }

    run_step("verify_report", state, context)

    sql, (job_id, markdown) = conn.execute.call_args.args
    assert "INSERT INTO reports" in sql and job_id == context.job["id"]
    assert state.report_ready and "| Passed QC | 1 |" in markdown
    assert "Research use only" in markdown
    assert state.n_claims_verified == 1
    # (?<!:) skips the alleles of a variant key such as 1:100:A:G.
    assert set(re.findall(r"(?<!:)\b[A-Z][A-Z0-9_]*:[A-Za-z0-9._-]+", markdown)) <= evidence
    assert claims[0]["sentence"] in markdown and claims[1]["sentence"] not in markdown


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
        for key, gene, hgvs, raw in (
            (BRCA1, "BRCA1", "c.1A>G", '{"rsid": "rs7"}'), (TP53, "TP53", None, "{}"),
        ):
            conn.execute(
                "WITH v AS (INSERT INTO variants (job_id, chrom, pos, ref, alt) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id) "
                "INSERT INTO annotations (variant_id, gene, hgvs, raw) SELECT id, %s, %s, %s::jsonb FROM v",
                (job, *key.split(":"), gene, hgvs, raw),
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
    assert calls == [("BRCA1", "rs7", "c.1A>G"), ("TP53", None, None)] * 2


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
FINDING = "The pathogenic {} change was seen in breast tumours."
FIXED = "A pathogenic {} change was seen in some breast tumours."


@pytest.fixture
def explain_job(papers_job, monkeypatch):
    """The papers_job variants with evidence: BRCA1 has a ClinVar record, both have one paper."""
    state, context = papers_job
    abstract = "BRCA1 and TP53 changes were seen in breast tumours."
    fake_search(monkeypatch, {
        "BRCA1": [found_paper("990001", abstract=abstract)],
        "TP53": [found_paper("990002", abstract=abstract)],
    })
    run_step("papers", state, context)
    with context.store.connect() as conn:
        conn.execute(
            "UPDATE annotations SET clinvar_id = 'VCV000012345', clinvar_sig = 'Pathogenic' "
            "WHERE gene = 'BRCA1' AND variant_id IN (SELECT id FROM variants WHERE job_id = %s)",
            (context.job["id"],),
        )
    return state, context


def fake_llm(monkeypatch, errors=None, wrong=(), keeps=None):
    """Cite every record of the prompt in one true claim, or raise the error set for that key.

    For a variant key in `wrong` the first answer also has a claim with a source that does not
    exist. `keeps` collects the budget each call must leave. Returns the prompts received."""
    prompts = []

    async def complete_json(_store, _job_id, schema, *, prompt, keep_requests=0, **_kwargs):
        prompts.append(prompt)
        if keeps is not None:
            keeps.append(keep_requests)
        retry = "<rejected>" in prompt
        for key, error in (errors or {}).items():
            if key in prompt and (retry or key not in wrong):
                raise error
        ids = re.findall(r"^\[(\w+:\d+)\]", prompt, re.MULTILINE)
        gene = re.search(r"gene: (\w+)", prompt)[1]
        sentence = FIXED if retry else FINDING
        # The model claims its sentence is verified: the step must not believe it.
        claims = [{"sentence": sentence.format(gene), "source_ids": ids, "verified": True}]
        if not retry and any(key in prompt for key in wrong):
            claims.append({"sentence": "Made up.", "source_ids": ["PMID:999"], "verified": True})
        return schema.model_validate_json(json.dumps({"claims": claims}), strict=True)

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


BRCA1_CLAIM = ("BRCA1", FINDING.format("BRCA1"), ["VCV:000012345", "PMID:990001"], False)
TP53_CLAIM = ("TP53", FINDING.format("TP53"), ["PMID:990002"], False)


def test_explain_step_twice_gives_the_same_unverified_claims(explain_job, monkeypatch):
    state, context = explain_job
    prompts = fake_llm(monkeypatch)
    for _ in range(2):
        assert run_step("explain", state, context) == "Wrote 2 claims for 2 of 2 variants"
        assert saved_claims(context) == [BRCA1_CLAIM, TP53_CLAIM]
        assert state.n_claims == 2
    assert prompts[:2] == prompts[2:]  # equal prompts are answered from the client's cache
    assert warnings(context) == []


@pytest.mark.parametrize("error", [
    BUDGET_ERROR, LLMError("fake: HTTP 429", "ai_busy"),
    LLMError("Provider returned invalid JSON (tries: 1)"),
])
@pytest.mark.parametrize("failing, claims", [(BRCA1, [TP53_CLAIM]), (TP53, [BRCA1_CLAIM])])
def test_an_error_on_one_variant_does_not_stop_the_other(
    explain_job, monkeypatch, failing, claims, error,
):
    state, context = explain_job
    prompts = fake_llm(monkeypatch, {failing: error})
    run_step("explain", state, context)
    assert (saved_claims(context), state.n_claims) == (claims, 1)
    assert [failing in prompt for prompt in prompts] == [failing == BRCA1, failing == TP53, True]
    assert warnings(context) == [
        ("explain", f"No answer yet for {failing}: {error}"),
        ("explain", f"Could not explain {failing}: {error}"),
    ]


def test_job_finishes_when_the_budget_runs_out(explain_job, monkeypatch):
    state, context = explain_job
    fake_llm(monkeypatch, {BRCA1: BUDGET_ERROR})
    job = {**context.job, "file_path": "f", "step": "papers", "state_json": state.model_dump()}
    context.store.run_id = "test-run"  # as after a claim: only the owner may save progress
    with context.store.connect() as conn:
        conn.execute(
            "UPDATE jobs SET state = 'running', locked_by = 'test-run' WHERE id = %s", (job["id"],)
        )
    asyncio.run(pipeline.run_job(job, context.store))
    with context.store.connect() as conn:
        rows = conn.execute(
            "SELECT step, message FROM job_events WHERE job_id = %s ORDER BY id", (job["id"],)
        ).fetchall()
        saved = conn.execute("SELECT step FROM jobs WHERE id = %s", (job["id"],)).fetchone()
    assert ("explain", "Wrote 1 claims for 1 of 2 variants") in [tuple(r.values()) for r in rows]
    assert saved["step"] == "verify_report"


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


def test_explain_step_retries_rejected_claims_and_leaves_budget_for_the_rest(
    explain_job, monkeypatch,
):
    state, context = explain_job
    keeps = []
    prompts = fake_llm(monkeypatch, wrong=[BRCA1, TP53], keeps=keeps)
    assert run_step("explain", state, context) == "Wrote 4 claims for 2 of 2 variants"
    assert len(prompts) == 4 and "Made up." in prompts[2]
    assert "PMID:999 is not in the evidence set" in prompts[2]
    assert "<rejected>" not in prompts[1]  # TP53's first try comes before BRCA1's correction
    assert keeps == [1, 0, 0, 0]
    sentences = [row[1] for row in saved_claims(context)]
    assert "Made up." not in sentences and FIXED.format("BRCA1") in sentences


def test_explain_step_keeps_verified_claims_when_a_retry_has_no_budget(explain_job, monkeypatch):
    state, context = explain_job
    fake_llm(monkeypatch, {BRCA1: BUDGET_ERROR}, wrong=[BRCA1])
    assert run_step("explain", state, context).endswith("variants, 1 rejected")
    # TP53 is still explained, and the claim that kept failing is saved with its reason.
    with context.store.connect() as conn:
        rows = conn.execute(
            "SELECT sentence, reject_reason FROM claims WHERE job_id = %s ORDER BY created_at",
            (context.job["id"],),
        ).fetchall()
    reasons = {row["sentence"]: row["reject_reason"] for row in rows}
    assert reasons.pop("Made up.").startswith("SOURCE_NOT_IN_EVIDENCE: PMID:999")
    assert set(reasons.values()) == {None} and len(reasons) == 2
    assert warnings(context) == [
        ("explain", f"No more retries for {BRCA1}: Job LLM budget exhausted"),
    ]


@pytest.fixture
def ten_variants(papers_job, monkeypatch):
    """Ten variants with a ClinVar record and the real LLM client on a fake provider.

    `script` maps a gene to its bad replies; after those it answers well. `asked` lists the genes
    in the order the provider got them."""
    state, context = papers_job
    genes = [f"GENE{letter}" for letter in "ABCDEFGHIJ"]
    state.shortlist = [f"2:{pos}:A:G" for pos in range(1, 11)]
    with context.store.connect() as conn:
        for pos, gene in enumerate(genes, 1):
            conn.execute(
                "WITH v AS (INSERT INTO variants (job_id, chrom, pos, ref, alt) "
                "VALUES (%s, '2', %s, 'A', 'G') RETURNING id) INSERT INTO annotations "
                "(variant_id, gene, clinvar_id, clinvar_sig) SELECT id, %s, %s, 'Pathogenic' FROM v",
                (context.job["id"], pos, gene, f"VCV{pos:09d}"),
            )
    script, asked = {}, []

    def post(_provider, messages, *_args):
        prompt = messages[1]["content"]
        gene = re.search(r"gene: (\w+)", prompt)[1]
        asked.append(gene)
        reply = script[gene].pop(0) if script.get(gene) else "good"
        if isinstance(reply, Exception):
            raise reply
        if reply == "good":
            source = re.search(r"^\[(VCV:\d+)\]", prompt, re.MULTILINE)[1]
            reply = json.dumps({"claims": [
                {"sentence": f"The {gene} change is Pathogenic.", "source_ids": [source]}
            ]})
        return {"choices": [{"message": {"content": reply}}],
                "usage": {"prompt_tokens": 1_500, "completion_tokens": 1_000}}

    name = f"fixture-{uuid4().hex}"
    provider = llm_client.Provider(_env_file=None, name=name, model=name, tpm=1_000_000)
    budget = llm_client.JobBudget(
        _env_file=None, max_requests_per_job=15, max_tokens_per_job=60_000
    )

    def clear_cache():
        with context.store.connect() as conn:
            conn.execute(
                "DELETE FROM api_cache WHERE response->>'model' LIKE %s OR key LIKE %s "
                "OR key LIKE %s",
                (f"{name}%", f"llm:provider:{name}%", f"llm:job:{context.job['id']}%"),
            )

    monkeypatch.setattr(llm_client, "_providers", lambda: iter([provider]))
    monkeypatch.setattr(llm_client, "JobBudget", lambda: budget)
    monkeypatch.setattr(llm_client, "sleep", lambda _seconds: None)
    monkeypatch.setattr(llm_client, "_post", post)
    yield state, context, genes, script, asked
    clear_cache()


def used_requests(context):
    with context.store.connect() as conn:
        return conn.execute(
            "SELECT llm_requests FROM jobs WHERE id = %s", (context.job["id"],)
        ).fetchone()["llm_requests"]


@pytest.mark.parametrize("bad_answers, requests, explained", [
    (1, 14, 10),  # 10 first tries, 3 JSON retries and 1 correction
    (9, 15, 7),  # the JSON never gets valid: the retries stop at the budget
])
def test_ten_variants_all_get_a_first_try_within_15_requests(
    ten_variants, bad_answers, requests, explained
):
    state, context, genes, script, asked = ten_variants
    script["GENEA"] = [json.dumps({"claims": [
        {"sentence": "GENEA is Pathogenic.", "source_ids": ["VCV:000000001"]},
        {"sentence": "Made up.", "source_ids": ["PMID:999"]},
    ]})]
    for gene in ("GENEB", "GENED", "GENEF"):
        script[gene] = ["not json"] * bad_answers
    for gene in ("GENEC", "GENEE"):
        script[gene] = [llm_client._HTTPFailure(429)]
    message = run_step("explain", state, context)
    # A 429 is asked again at once, because it was no answer. Everything else has to wait.
    first = [gene for name in genes for gene in [name] * (2 if name in ("GENEC", "GENEE") else 1)]
    assert asked[:12] == first
    assert set(asked[12:]) <= {"GENEA", "GENEB", "GENED", "GENEF"}
    assert used_requests(context) == requests
    assert f" for {explained} of 10 variants" in message


def test_a_second_run_makes_no_new_request(ten_variants):
    state, context, _, script, asked = ten_variants
    wrong = {"sentence": "Made up.", "source_ids": ["PMID:999"]}
    right = {"sentence": "The GENEA change is Pathogenic.", "source_ids": ["VCV:000000001"]}
    # The correction is empty: the AI could not correct the claim.
    script["GENEA"] = [json.dumps({"claims": [right, wrong]}), json.dumps({"claims": []})]
    first = run_step("explain", state, context)
    assert len(asked) == 11
    assert run_step("explain", state, context) == first
    assert len(asked) == 11


def test_ten_variants_stay_inside_the_default_tokens_per_minute(ten_variants, monkeypatch):
    state, context, *_ = ten_variants
    [provider] = llm_client._providers()
    provider.tpm = llm_client.Provider(_env_file=None).tpm
    monkeypatch.setattr(llm_client, "_providers", lambda: iter([provider]))
    waits, sent = [], []
    post = llm_client._post

    class Clock:
        @staticmethod
        def now(tz):
            return datetime.fromtimestamp(1_800_000_000 + sum(waits), tz)

    def timed_post(*args):
        sent.append(sum(waits))
        return post(*args)

    monkeypatch.setattr(llm_client, "datetime", Clock)
    monkeypatch.setattr(llm_client, "sleep", waits.append)
    monkeypatch.setattr(llm_client, "_post", timed_post)
    assert " for 10 of 10 variants" in run_step("explain", state, context)
    # Every answer uses 2,500 tokens, so at most three fit into any minute of 8,000.
    assert all(sum(at <= other < at + 60 for other in sent) <= 3 for at in sent)
    assert sum(waits) == 180  # these prompts are short; full abstracts take longer


def test_a_429_on_the_second_variant_does_not_stop_the_third(ten_variants):
    state, context, genes, script, asked = ten_variants
    script["GENEB"] = [llm_client._HTTPFailure(429, 3600)] * 9  # too long to wait for
    assert " for 9 of 10 variants" in run_step("explain", state, context)
    assert asked == [*genes, "GENEB"]
    assert used_requests(context) == 9


def saved_verdicts(context):
    with context.store.connect() as conn:
        rows = conn.execute(
            "SELECT sentence, verified, reject_reason FROM claims WHERE job_id = %s",
            (context.job["id"],),
        ).fetchall()
        markdown = conn.execute(
            "SELECT markdown FROM reports WHERE job_id = %s", (context.job["id"],)
        ).fetchone()["markdown"]
    return {row["sentence"]: (row["verified"], row["reject_reason"]) for row in rows}, markdown


def test_verify_step_saves_verdicts_and_reports_only_verified_claims(explain_job, monkeypatch):
    state, context = explain_job
    fake_llm(monkeypatch)
    run_step("explain", state, context)
    with context.store.connect() as conn:
        variant = conn.execute(
            "SELECT id FROM variants WHERE job_id = %s AND pos = 100", (context.job["id"],)
        ).fetchone()["id"]
        for sentence, source, variant_id in (
            ("BRCA1 change is benign.", "VCV:000012345", variant),
            ("BRCA1 and breast tumours.", "PMID:990002", variant),  # a paper of TP53 only
            ("No variant.", "PMID:990001", None),
        ):
            conn.execute(
                "INSERT INTO claims (job_id, variant_id, sentence, source_ids, verified) "
                "VALUES (%s, %s, %s, %s, true)",  # a wrong "verified" must be corrected
                (context.job["id"], variant_id, sentence, json.dumps([source])),
            )
    for _ in range(2):  # idempotent
        message = run_step("verify_report", state, context)
        assert message == "Verified 2 of 5 claims, report ready"
        assert state.n_claims_verified == 2
        verdicts, markdown = saved_verdicts(context)
        assert verdicts[FINDING.format("BRCA1")] == verdicts[FINDING.format("TP53")] == (True, None)
        rejected = {s: reason for s, (ok, reason) in verdicts.items() if not ok}
        assert "significance" in rejected["BRCA1 change is benign."]
        assert "not in the evidence set" in rejected["BRCA1 and breast tumours."]
        assert "not in the evidence set" in rejected["No variant."]
        assert all(sentence not in markdown for sentence in rejected)
        assert FINDING.format("BRCA1") in markdown and "Research use only" in markdown


def test_report_names_the_model_of_new_and_of_cached_answers(explain_job, monkeypatch):
    """The real client with a fake provider: only the HTTP call is replaced."""
    state, context = explain_job
    provider = llm_client.Provider(
        _env_file=None, name="groq", base_url="https://x.invalid", model="m1", api_key="k"
    )
    monkeypatch.setattr(llm_client, "_providers", lambda: iter([provider]))

    def post(_provider, messages, *_args):
        gene = re.search(r"gene: (\w+)", messages[1]["content"])[1]
        source = {"BRCA1": "PMID:990001", "TP53": "PMID:990002"}[gene]
        claim = {"sentence": FINDING.format(gene), "source_ids": [source]}
        return {"choices": [{"message": {"content": json.dumps({"claims": [claim]})}}]}

    def methods():
        run_step("explain", state, context)
        run_step("verify_report", state, context)
        markdown = saved_verdicts(context)[1]
        assert FINDING.format("BRCA1") in markdown
        with context.store.connect() as conn:  # the next run looks like a new job
            conn.execute("DELETE FROM job_events WHERE job_id = %s", (context.job["id"],))
            conn.execute(
                "UPDATE jobs SET llm_requests = 0, tokens_in = 0, tokens_out = 0 WHERE id = %s",
                (context.job["id"],),
            )
        return markdown.split("## Methods")[1]

    def clear_cache():
        with context.store.connect() as conn:
            conn.execute("DELETE FROM api_cache WHERE key LIKE 'llm:%'")

    clear_cache()
    monkeypatch.setattr(llm_client, "_post", post)
    fresh = methods()
    assert "- AI provider (model): groq (m1)\n" in fresh and "- AI use: 2 requests" in fresh
    monkeypatch.setattr(llm_client, "_post", lambda *_: pytest.fail("the cache must answer"))
    cached = methods()
    assert "- AI provider (model): groq (m1), from cache of an earlier run\n" in cached
    assert "- AI use: 0 new AI requests, 0 tokens" in cached
    clear_cache()


def test_report_without_ai_findings_says_none_used(papers_job):
    state, context = papers_job  # no papers and no ClinVar record, so the AI is never asked
    run_step("explain", state, context)
    run_step("verify_report", state, context)
    assert "- AI provider (model): none used\n" in saved_verdicts(context)[1]


def test_verify_step_keeps_a_repeated_claim_once(explain_job, monkeypatch):
    state, context = explain_job
    fake_llm(monkeypatch)
    run_step("explain", state, context)
    copy = FINDING.format("BRCA1").replace(" ", "  ").replace(".", "!")  # same words
    with context.store.connect() as conn:
        conn.execute(
            "INSERT INTO claims (job_id, variant_id, sentence, source_ids, verified) "
            "SELECT job_id, variant_id, %s, source_ids, true FROM claims "
            "WHERE job_id = %s AND sentence = %s",
            (copy, context.job["id"], FINDING.format("BRCA1")),
        )
    run_step("verify_report", state, context)
    verdicts, _ = saved_verdicts(context)
    assert verdicts[FINDING.format("BRCA1")] == (True, None)
    assert verdicts[copy][0] is False and verdicts[copy][1].startswith("DUPLICATE_CLAIM")
    assert state.n_claims_verified == 2  # BRCA1 once, TP53 once


def test_claim_rejected_in_explain_is_saved_but_never_reported(explain_job, monkeypatch):
    state, context = explain_job
    fake_llm(monkeypatch, {BRCA1: BUDGET_ERROR}, wrong=[BRCA1])  # "Made up." is never fixed
    run_step("explain", state, context)
    assert state.n_claims == 3
    assert run_step("verify_report", state, context) == (
        "Verified 2 of 3 claims, report ready"
    )
    verdicts, markdown = saved_verdicts(context)
    assert verdicts["Made up."][0] is False
    assert verdicts["Made up."][1].startswith("SOURCE_NOT_IN_EVIDENCE")
    assert "Made up." not in markdown and state.n_claims_verified == 2


def test_verify_step_never_turns_a_claim_rejected_in_explain_into_verified(
    explain_job, monkeypatch,
):
    state, context = explain_job
    fake_llm(monkeypatch)
    run_step("explain", state, context)
    sentence = FINDING.format("BRCA1")  # passes the verifier, but explain rejected it earlier
    with context.store.connect() as conn:
        conn.execute(
            "UPDATE claims SET reject_reason = 'SOURCE_NOT_IN_EVIDENCE: evidence changed' "
            "WHERE job_id = %s AND sentence = %s",
            (context.job["id"], sentence),
        )
    for _ in range(2):  # idempotent
        run_step("verify_report", state, context)
        verdicts, markdown = saved_verdicts(context)
        assert verdicts[sentence] == (False, "SOURCE_NOT_IN_EVIDENCE: evidence changed")
        assert sentence not in markdown and state.n_claims_verified == 1


def test_claim_rejected_by_verify_stays_rejected_on_a_rerun(explain_job, monkeypatch):
    state, context = explain_job
    fake_llm(monkeypatch)
    run_step("explain", state, context)
    sentence = FINDING.format("BRCA1")
    with context.store.connect() as conn:
        good = conn.execute(
            "SELECT source_ids FROM claims WHERE job_id = %s AND sentence = %s",
            (context.job["id"], sentence),
        ).fetchone()["source_ids"]
        conn.execute(  # a bad citation that only verify can catch
            "UPDATE claims SET source_ids = %s WHERE job_id = %s AND sentence = %s",
            (json.dumps(["PMID:999999"]), context.job["id"], sentence),
        )
    run_step("verify_report", state, context)
    first = saved_verdicts(context)[0][sentence]
    assert first[0] is False and first[1].startswith("SOURCE_NOT_IN_EVIDENCE")
    with context.store.connect() as conn:  # evidence fixed before the rerun
        conn.execute(
            "UPDATE claims SET source_ids = %s WHERE job_id = %s AND sentence = %s",
            (json.dumps(good), context.job["id"], sentence),
        )
    run_step("verify_report", state, context)
    verdicts, markdown = saved_verdicts(context)
    assert verdicts[sentence] == first  # a stored rejection is final
    assert sentence not in markdown


def test_report_shows_llm_text_as_plain_text():
    claim = {"sentence": "See [this](http://x) <img> `c`.\n# Big", "source_ids": ["PMID:1"]}
    claims = [Claim(**claim, variant_key="1:1:A:G", verified=True), Claim(**claim)]
    markdown = report.report_markdown(PipelineState(job_id="j", file_path="f"), "f", claims)
    assert "- See \\[this\\](http://x) \\<img\\> \\`c\\`. \\# Big (PMID:1)\n" in markdown
    assert markdown.count("PMID:1") == 1  # the second claim is not verified

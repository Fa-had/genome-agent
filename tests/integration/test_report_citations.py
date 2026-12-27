"""Must always pass (T-25): the report cites no source ID outside the evidence set.

A full pipeline run, from the VCF to the saved report, with a fake LLM that also lies.
"""

import json
import os
import re

import pytest
from alembic import command
from alembic.config import Config

from agents import explain, pipeline
from tests.helpers_vcf import row, write_vcf
from worker.main import process_one
from worker.store import JobStore

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")

EVIDENCE = {"VCV:000012345", "PMID:990001"}
TRUE_CLAIMS = [
    ("ClinVar lists this GENE1 change as pathogenic.", ["VCV:000012345"]),
    ("GENE1 was sequenced in families with breast tumours.", ["PMID:990001"]),
]
WRONG_CLAIMS = [
    ("GENE1 was sequenced in twins with breast tumours.", ["PMID:999999"]),  # invented paper
    ("GENE1 is pathogenic in two records.", ["VCV:000012345", "VCV:000099999"]),
    ("GENE1 breast tumours in families, see PMID:888888.", ["PMID:990001"]),  # ID in the prose
    ("ClinVar lists this GENE1 change as benign.", ["VCV:000012345"]),
    ("GENE1 controls sleep in zebrafish.", ["PMID:990001"]),
]


@pytest.fixture
def store(monkeypatch, offline_annotations):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    monkeypatch.setenv("DATABASE_URL", URL)
    command.upgrade(Config("alembic.ini"), "head")
    store = JobStore(URL)
    with store.connect() as conn:
        conn.execute("TRUNCATE users, jobs RESTART IDENTITY CASCADE")
        conn.execute(
            "INSERT INTO clinvar_local (build, chrom, pos, ref, alt, variation_id, clnsig, "
            "review_status, gene) VALUES ('GRCh38', '1', 100, 'A', 'G', '12345', 'Pathogenic', "
            "'reviewed_by_expert_panel', 'GENE1') ON CONFLICT DO NOTHING"
        )
    yield store
    with store.connect() as conn:
        conn.execute("DELETE FROM clinvar_local WHERE variation_id = '12345'")
        conn.execute("TRUNCATE users, jobs RESTART IDENTITY CASCADE")
        conn.execute("DELETE FROM papers WHERE pmid = '990001'")


def test_report_has_no_claim_with_a_source_outside_the_evidence(store, monkeypatch, tmp_path):
    paper = {
        "pmid": "990001", "title": "T", "year": 2020, "journal": "J", "score": 0.5,
        "summary": "S", "abstract": "We sequenced GENE1 in families with breast tumours.",
    }
    monkeypatch.setattr(pipeline, "find_papers", lambda *_: [paper])
    calls = []

    async def lying_llm(_store, _job_id, schema, **kwargs):
        calls.append(kwargs["prompt"])
        claims = [{"sentence": s, "source_ids": ids} for s, ids in TRUE_CLAIMS + WRONG_CLAIMS]
        return schema.model_validate_json(json.dumps({"claims": claims}), strict=True)

    monkeypatch.setattr(pipeline, "explain_variant", explain.explain_variant)
    monkeypatch.setattr(explain.client, "complete_json", lying_llm)
    path = write_vcf(
        tmp_path / "d.vcf", [row(pos=100)], ["##fileformat=VCFv4.2", "##reference=GRCh38"]
    )
    with store.connect() as conn:
        job_id = conn.execute(
            "WITH u AS (INSERT INTO users (email, password_hash) VALUES ('a@b.c', 'x') "
            "RETURNING id) INSERT INTO jobs (user_id, filename, file_path) "
            "SELECT id, 'demo.vcf', %s FROM u RETURNING id",
            (str(path),),
        ).fetchone()["id"]

    assert process_one(store, pipeline.run_job) is True

    with store.connect() as conn:
        job = conn.execute(
            "SELECT state, state_json FROM jobs WHERE id = %s", (job_id,)
        ).fetchone()
        markdown = conn.execute(
            "SELECT markdown FROM reports WHERE job_id = %s", (job_id,)
        ).fetchone()["markdown"]
    assert job["state"] == "done"
    assert len(calls) == 3  # the first answer and two retries
    cited = set(re.findall(r"\b(?:PMID|PMCID|VCV|DOI):[A-Za-z0-9._-]+", markdown))
    assert cited == EVIDENCE  # nothing from outside, and the true claims are there
    assert all(sentence in markdown for sentence, _ in TRUE_CLAIMS)
    assert all(sentence not in markdown for sentence, _ in WRONG_CLAIMS)
    assert job["state_json"]["n_claims_verified"] == len(TRUE_CLAIMS)

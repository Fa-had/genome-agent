"""The fake sources and the fake AI together must carry the demo file through the real pipeline."""

import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from agents import pipeline
from agents.literature_agent import find_papers
from app.core.config import settings
from app.main import app
from llm import client as llm
from tests.e2e import fake_ai, fake_sources
from tools import europepmc, myvariant, pubmed, vep
from worker.main import process_one
from worker.store import JobStore

URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def fakes(monkeypatch):
    for module, name in ((llm, "_post"), (myvariant, "annotate"), (vep, "annotate"),
                         (pubmed, "search"), (europepmc, "search")):
        monkeypatch.setattr(module, name, getattr(module, name))  # restored after the test
    fake_ai.install()
    fake_sources.install()


def test_a_demo_gene_gets_one_paper_and_an_unknown_gene_none(fakes):
    gene = fake_sources.GENES[0]
    papers = find_papers(gene, None, "NM_000000.1:c.100A>G")
    assert [paper["title"] for paper in papers] == [f"Fixture study of {gene} variants"]
    assert find_papers("NOTAGENE", None, None) == []


@pytest.fixture
def demo_user(fakes, tmp_path, monkeypatch):
    if not URL:
        pytest.skip("TEST_DATABASE_URL not set")
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setattr(settings, "database_url", URL)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "jwt_secret", "local-e2e-test-signing-key-32-bytes")
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    # Not from a developer's .env. The high TPM keeps our own pacing from making the test wait.
    provider = llm.Provider(_env_file=None, name="fake", base_url="https://fake.invalid",
                            api_key="fixture", model="fake-model", tpm=10_000_000)
    monkeypatch.setattr(llm, "_providers", lambda: iter([provider]))
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, papers, api_cache, clinvar_local CASCADE")
        fake_sources.load_clinvar(conn)
        with TestClient(app) as user:
            body = {"email": "e2e@example.com", "password": "correct horse battery"}
            assert user.post("/api/auth/register", json=body).status_code == 201
            yield user
        conn.execute("TRUNCATE users, jobs, papers, api_cache, clinvar_local CASCADE")


def test_the_demo_job_ends_with_verified_claims_from_both_kinds_of_source(demo_user):
    job_id = demo_user.post("/api/jobs/demo").json()["id"]
    assert process_one(JobStore(URL), pipeline.run_job)
    events = demo_user.get(f"/api/jobs/{job_id}/events").json()
    assert events["state"] == "done", events["error"]
    with psycopg.connect(URL) as conn:
        claims = conn.execute(
            "SELECT c.verified, c.reject_reason, c.source_ids->>0, v.id FROM claims c "
            "JOIN variants v ON v.id = c.variant_id WHERE v.job_id = %s", (job_id,)).fetchall()
        missing = conn.execute(
            "SELECT count(*) FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id "
            "WHERE v.job_id = %s AND v.passed_qc AND (a.gene IS NULL OR a.consequence IS NULL "
            "OR a.clinvar_sig IS NULL OR a.cadd IS NULL)", (job_id,)).fetchone()[0]
    assert missing == 0
    assert [reason for verified, reason, *_ in claims if not verified] == []
    assert {source.split(":")[0] for _, _, source, _ in claims} == {"VCV", "PMID"}
    assert len({variant for *_, variant in claims}) == 10  # every explained variant

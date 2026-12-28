"""T-34: citation validity and the ablation on a small fake job. No AI and no internet."""

import asyncio
import json
import os
from unittest.mock import patch

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg.types.json import Jsonb

from agents.explain import explain_variant
from agents.pipeline import _load_sources
from evaluation.saved_claims import ReadOnlyStore, cites_only, measure
from llm import client

URL = os.environ.get("TEST_DATABASE_URL")
KEY = "1:100:A:G"
ANSWER = {"claims": [
    {"sentence": "GENE1 causes severe kidney disease.", "source_ids": ["PMID:1"]},
    {"sentence": "GENE1 causes severe kidney disease.", "source_ids": ["PMID:9"]},
    {"sentence": "GENE1 causes the severe kidney disease.", "source_ids": ["PMID:1"]},
]}


def test_an_id_in_the_sentence_counts_as_a_citation():
    evidence = {"PMID:1", "VCV:000000012"}
    assert cites_only("Benign (VCV000000012).", ["PMID:1"], evidence)
    assert not cites_only("See PMID 2.", ["PMID:1"], evidence)
    assert not cites_only("x", ["PMID:2"], evidence)
    assert not cites_only("x", [], evidence)


@pytest.fixture()
def jobs(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, papers, api_cache RESTART IDENTITY CASCADE")

        def one(sql, *args):
            return conn.execute(sql + " RETURNING id", args).fetchone()[0]

        user = one("INSERT INTO users (email, password_hash) VALUES ('t34@example.test', 'x')")
        paper = one(
            "INSERT INTO papers (pmid, title, abstract) "
            "VALUES ('1', 't', 'GENE1 causes severe kidney disease.')"
        )
        ids = []
        for _ in range(2):  # the same file twice: one cached answer
            job = one("INSERT INTO jobs (user_id, filename, file_path, state) "
                      "VALUES (%s, 'f', 'f', 'done')", user)
            variant = one("INSERT INTO variants (job_id, chrom, pos, ref, alt, rank, shortlisted) "
                          "VALUES (%s, '1', 100, 'A', 'G', 1, true)", job)
            conn.execute("INSERT INTO annotations (variant_id, gene) VALUES (%s, 'GENE1')", (variant,))
            conn.execute("INSERT INTO variant_papers (variant_id, paper_id, score) VALUES (%s, %s, 1)",
                         (variant, paper))
            conn.execute(
                "INSERT INTO claims (job_id, variant_id, sentence, source_ids, verified) VALUES "
                "(%(j)s, %(v)s, 's', '[\"PMID:1\"]', true), (%(j)s, %(v)s, 's', '[\"PMID:9\"]', true), "
                "(%(j)s, %(v)s, 's', '[\"PMID:9\"]', false)",  # not shown, so not counted
                {"j": job, "v": variant},
            )
            ids.append(job)
        yield conn, ids


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
def test_shown_claims_and_first_answers(jobs):
    conn, ids = jobs
    store = ReadOnlyStore(URL)
    with patch.object(client, "_post", side_effect=AssertionError("live AI call")):
        empty = asyncio.run(measure([store]))
        assert (empty["shown"], empty["shown_valid"], empty["jobs"]) == (4, 2, 2)
        assert (empty["answers"], empty["missing"]) == (0, 2)

        # Save an answer under the key of the real prompt, as the pipeline does.
        source = _load_sources(store, ids[0], [KEY])[KEY]
        row, papers = source["row"], source["papers"]
        with (
            patch.object(client, "_run_chain", side_effect=client.LLMError("x")) as chain,
            pytest.raises(client.LLMError),
        ):
            asyncio.run(explain_variant(store, ids[0], row, row, None, papers))
        key = next(arg for arg in chain.call_args.args if str(arg).startswith("llm:answer:"))
        conn.execute("INSERT INTO api_cache (key, response) VALUES (%s, %s)",
                     (key, Jsonb({"model": "fake (m)", "content": json.dumps(ANSWER)})))
        full = asyncio.run(measure([store]))
    assert (full["answers"], full["missing"], full["models"]) == (1, 0, {"fake (m)": 1})
    assert (full["claims"], full["valid_ids"]) == (3, 2)
    assert (full["rejected"], full["duplicates"]) == (1, 1)


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
def test_the_store_can_not_write(jobs):
    denied = pytest.raises(psycopg.errors.ReadOnlySqlTransaction)
    with ReadOnlyStore(URL).connect() as conn, denied:
        conn.execute("DELETE FROM api_cache")

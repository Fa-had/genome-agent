"""Gate-1 check: a queued job goes through all 8 steps to done (needs Postgres).

Steps 1-3 are real since T-12, so the job needs a real VCF. The detailed step tests are in
tests/integration/test_ingest_steps.py.
"""

import os
from types import SimpleNamespace
from urllib.error import HTTPError

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from agents import pipeline
from agents.state import STEPS
from tests.helpers_vcf import row, write_vcf
from tools import myvariant, vep
from worker.http_cache import cached_call
from worker.main import load_pipeline, process_one
from worker.store import JobStore

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture()
def db(monkeypatch, offline_annotations):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    os.environ["DATABASE_URL"] = URL
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, job_events RESTART IDENTITY CASCADE")
        conn.execute("DELETE FROM api_cache WHERE key LIKE 'annotation:%'")
        yield conn


def test_fake_job_goes_from_queued_to_done_through_all_steps(db, tmp_path, monkeypatch):
    def primary(ids, build):
        assert ids == ["chr1:g.100A>G", "chr11:g.5227002T>A"] and build == "GRCh38"
        return {ids[1]: {"snpeff": {"ann": {"genename": "HBB", "effect": "missense_variant"}}}}

    def fallback(ids, build):
        assert ids == ["1 100 . A G . . .", "11 5227002 . T A . . ."] and build == "GRCh38"
        return {
            ids[0]: {"transcript_consequences": [
                {"gene_symbol": "EXAMPLE", "consequence_terms": ["intron_variant"]},
            ]},
            ids[1]: {"transcript_consequences": [
                {"gene_symbol": "OTHER", "consequence_terms": ["intron_variant"], "cadd_phred": 14.4},
            ]},
        }

    monkeypatch.setattr(myvariant, "annotate", primary)
    monkeypatch.setattr(vep, "annotate", fallback)
    vcf = write_vcf(tmp_path / "demo.vcf", [
        row(), row(chrom="11", pos=5227002, ref="T", alt="A"), row(pos=101, qual="1"),
    ])
    db.execute("""
        INSERT INTO clinvar_local (build, chrom, pos, ref, alt, variation_id, clnsig)
        VALUES ('GRCh38', '11', 5227002, 'T', 'A', '15333', 'Pathogenic'),
               ('GRCh37', '11', 5227002, 'T', 'A', '999', 'Benign')
        ON CONFLICT (build, chrom, pos, ref, alt) DO NOTHING
    """)
    uid = db.execute(
        "INSERT INTO users (email, password_hash) VALUES ('a@b.c','x') RETURNING id"
    ).fetchone()[0]
    jid = db.execute(
        "INSERT INTO jobs (user_id, filename, file_path) VALUES (%s,'demo.vcf',%s) RETURNING id",
        (uid, str(vcf)),
    ).fetchone()[0]

    assert load_pipeline() is pipeline.run_job  # the worker picks up the real pipeline
    assert process_one(JobStore(URL), pipeline.run_job) is True

    state, step, sj = db.execute(
        "SELECT state, step, state_json FROM jobs WHERE id=%s", (jid,)
    ).fetchone()
    assert (state, step) == ("done", STEPS[-1])
    assert sj["report_ready"] is True
    assert sj["n_annotated"] == 2
    query = """
        SELECT gene, consequence, clinvar_id, clinvar_sig, source, cadd FROM annotations a
        JOIN variants v ON v.id = a.variant_id WHERE v.job_id = %s ORDER BY v.chrom
    """
    expected = [
        ("EXAMPLE", "intron_variant", None, None, "vep", None),
        ("HBB", "missense_variant", "VCV000015333", "Pathogenic", "myvariant", 14.4),
    ]
    assert db.execute(query, (jid,)).fetchall() == expected

    def fail_on_request(*_args):
        pytest.fail("Repeat analysis should use the shared annotation cache")

    monkeypatch.setattr(myvariant, "annotate", fail_on_request)
    monkeypatch.setattr(vep, "annotate", fail_on_request)
    repeat_id = db.execute(
        "INSERT INTO jobs (user_id, filename, file_path) VALUES (%s,'repeat.vcf',%s) RETURNING id",
        (uid, str(vcf)),
    ).fetchone()[0]
    assert process_one(JobStore(URL), pipeline.run_job) is True
    assert db.execute(query, (repeat_id,)).fetchall() == expected
    assert pipeline.annotate_job(JobStore(URL), jid, "GRCh38") == (2, 2, 2, 0)
    assert db.execute(query, (jid,)).fetchall() == expected
    steps_with_events = {
        r[0] for r in db.execute("SELECT step FROM job_events WHERE step IS NOT NULL")
    }
    assert steps_with_events == set(STEPS)


def test_provider_retry_after_does_not_cache_failure(db):
    def reject(*_args):
        raise HTTPError("https://example.test", 429, "Limited", {"Retry-After": "30"}, None)

    provider = SimpleNamespace(__name__="fixture", annotate=reject)
    store = JobStore(URL)
    with pytest.raises(HTTPError):
        cached_call(store, provider, ["A"], "GRCh38")
    assert db.execute("SELECT count(*) FROM api_cache WHERE key LIKE 'annotation:v2:%'").fetchone() == (0,)
    provider.annotate = lambda *_args: {"A": {}}
    with pytest.raises(OSError, match="rate limit"):
        cached_call(store, provider, ["B"], "GRCh38")
    db.execute("UPDATE api_cache SET expires_at=now() WHERE key = 'annotation:rate:fixture'")
    assert cached_call(store, provider, ["A"], "GRCh38") == {"A": {}}

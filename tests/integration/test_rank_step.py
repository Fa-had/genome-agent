"""T-16: the rank step against a real Postgres. All variants are synthetic."""

import asyncio
import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg.types.json import Jsonb

from agents import pipeline
from agents.state import PipelineState
from bio import annotation
from worker.store import JobStore

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
SPIKED = "9:999:A:G"
COLUMNS = "chrom, pos, priority_score, score_breakdown, flags, rank, shortlisted"


@pytest.fixture()
def db(monkeypatch):
    monkeypatch.setattr(pipeline, "STUB_DELAY", 0)
    monkeypatch.setenv("DATABASE_URL", URL)
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, job_events RESTART IDENTITY CASCADE")
        yield conn


def add_variant(db, job_id, chrom, pos, passed_qc=True, **annotation):
    variant_id = db.execute(
        "INSERT INTO variants (job_id, chrom, pos, ref, alt, qual, passed_qc) "
        "VALUES (%s, %s, %s, 'A', 'G', 50, %s) RETURNING id",
        (job_id, chrom, pos, passed_qc),
    ).fetchone()[0]
    if annotation:
        db.execute(
            "INSERT INTO annotations (variant_id, consequence, gnomad_af, clinvar_sig, "
            "clinvar_review, cadd) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                variant_id,
                *map(
                    annotation.get,
                    ("consequence", "gnomad_af", "clinvar_sig", "clinvar_review", "cadd"),
                ),
            ),
        )


def new_job(db, **params):
    user_id = db.execute(
        "INSERT INTO users (email, password_hash) VALUES (gen_random_uuid()::text, 'x') RETURNING id"
    ).fetchone()[0]
    return db.execute(
        "INSERT INTO jobs (user_id, filename, file_path, params) VALUES (%s, 'd.vcf', 'd.vcf', %s) "
        "RETURNING id",
        (user_id, Jsonb(params)),
    ).fetchone()[0]


def run_rank(job_id, **params):
    state = PipelineState(job_id=str(job_id), file_path="d.vcf")
    context = pipeline.StepContext({"id": job_id, "params": params}, JobStore(URL))
    asyncio.run(pipeline.rank(state, context))
    return state.shortlist


def saved(db, job_id):
    return db.execute(
        f"SELECT {COLUMNS} FROM variants WHERE job_id = %s ORDER BY rank, chrom, pos", (job_id,)
    ).fetchall()


@pytest.fixture()
def spiked_job(db):
    """100 background variants (30 rare and damaging-looking) and one known pathogenic."""
    job_id = new_job(db)
    for pos in range(1, 31):
        add_variant(db, job_id, "1", pos, consequence="missense_variant", gnomad_af=0.0005, cadd=22)
    for pos in range(31, 100):
        add_variant(db, job_id, "1", pos, consequence="synonymous_variant", gnomad_af=0.2)
    add_variant(db, job_id, "1", 100)  # passed QC but has no annotation row
    add_variant(
        db, job_id, "9", 999, consequence="missense_variant", gnomad_af=0.00001,
        clinvar_sig="Pathogenic", clinvar_review="reviewed_by_expert_panel", cadd=27,
    )
    return job_id


def test_spiked_pathogenic_variant_is_saved_in_the_top_20(db, spiked_job):
    shortlist = run_rank(spiked_job, shortlist_size=20)
    rows = saved(db, spiked_job)

    assert len(shortlist) == 20 and SPIKED in shortlist
    assert [row[5] for row in rows] == list(range(1, 102))
    assert [f"{row[0]}:{row[1]}:A:G" for row in rows if row[6]] == shortlist
    spiked = next(row for row in rows if row[0] == "9")
    assert spiked[2] == sum(spiked[3].values()) == 13 and spiked[4] == []


def test_running_rank_twice_gives_the_same_result(db, spiked_job):
    first = run_rank(spiked_job)
    rows = saved(db, spiked_job)
    assert len(first) == 10
    assert run_rank(spiked_job) == first
    assert saved(db, spiked_job) == rows


def test_rerun_clears_old_ranks_and_leaves_other_jobs_alone(db, spiked_job):
    other = new_job(db)
    add_variant(db, other, "1", 1, consequence="stop_gained")
    run_rank(other)
    before = saved(db, other)
    run_rank(spiked_job)

    db.execute("UPDATE variants SET passed_qc = false WHERE job_id = %s AND chrom = '9'", (spiked_job,))
    assert SPIKED not in run_rank(spiked_job)
    failed = next(row for row in saved(db, spiked_job) if row[0] == "9")
    assert failed[2:] == (None, None, None, None, False)
    assert saved(db, other) == before


def test_old_mitochondrial_variants_are_never_looked_up_so_they_get_no_rarity_points(
    db, monkeypatch
):
    monkeypatch.setattr(annotation, "cached_call", lambda *_: {})  # the sources answer: not found
    job_id = new_job(db)
    for chrom in ("1", "MT"):
        add_variant(db, job_id, chrom, 100)
    db.execute(
        "INSERT INTO annotations (variant_id, raw) SELECT id, '{\"rsid\": \"rs7\"}' FROM variants "
        "WHERE chrom = 'MT'"
    )
    counts = annotation.annotate_job(JobStore(URL), job_id, "GRCh37", legacy_mitochondria=True)
    assert counts == (0, 2, 1, 0)
    run_rank(job_id)
    assert {row[0]: (row[3]["rarity"], row[4]) for row in saved(db, job_id)} == {
        "1": (3, ["missing_gnomad"]), "MT": (0, ["gnomad_not_checked"]),
    }
    rsid = "SELECT raw->>'rsid' FROM annotations a JOIN variants v ON v.id = variant_id"
    assert db.execute(rsid + " WHERE chrom = 'MT'").fetchone() == ("rs7",)

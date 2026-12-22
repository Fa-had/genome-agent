"""E-02: the metrics script on a small fake job in a real Postgres. No AI and no internet."""

import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from evaluation.pipeline_benchmark import caveats, load_job, render, score_job

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
# Position -> rank. 25 variants; 100 is top, 2300 is rank 24, 2500 failed QC so it has no rank.
RANKS = {pos * 100: pos if pos < 25 else None for pos in range(1, 26)}
POSITIVES = {100, 200, 2300, 2500}
TRUTH = {
    f"1:{pos}:A:G": {"label": "pathogenic" if pos in POSITIVES else "benign"} for pos in RANKS
}


@pytest.fixture()
def fake(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, papers RESTART IDENTITY CASCADE")
        user = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES ('e02@example.test', 'x') RETURNING id"
        ).fetchone()[0]
        job = conn.execute(
            "INSERT INTO jobs (user_id, filename, file_path, state, llm_requests, tokens_in, "
            "tokens_out, started_at, finished_at) VALUES (%s, 'b.vcf', 'b.vcf', 'done', 3, 700, 90, "
            "now(), now() + interval '42 seconds') RETURNING id",
            (user,),
        ).fetchone()[0]
        for pos, rank in reversed(RANKS.items()):  # stored worst first: the order must come from rank
            conn.execute(
                "INSERT INTO variants (job_id, chrom, pos, ref, alt, passed_qc, rank, shortlisted) "
                "VALUES (%s, '1', %s, 'A', 'G', %s, %s, %s)",
                (job, pos, rank is not None, rank, rank is not None and rank <= 2),
            )
        # One paper linked to two variants is one paper.
        conn.execute("INSERT INTO papers (pmid, title) VALUES ('1', 't')")
        conn.execute(
            "INSERT INTO variant_papers (variant_id, paper_id) "
            "SELECT v.id, p.id FROM variants v, papers p WHERE v.shortlisted"
        )
        conn.execute(
            "INSERT INTO annotations (variant_id, cadd) SELECT id, 30 FROM variants WHERE rank = 1"
        )
        conn.execute(
            "INSERT INTO job_events (job_id, step, message, created_at) VALUES "
            "(%(j)s, 'annotate', 'a', now()), (%(j)s, 'annotate', 'b', now() + interval '30 s')",
            {"j": job},
        )
        for verified, reason in ((True, None), (True, None), (False, "not in evidence")):
            conn.execute(
                "INSERT INTO claims (job_id, variant_id, sentence, verified, reject_reason) "
                "SELECT job_id, id, 's', %s, %s FROM variants WHERE job_id = %s AND rank = 1",
                (verified, reason, job),
            )
        conn.execute(
            "INSERT INTO job_events (job_id, step, message, created_at) VALUES "
            "(%(j)s, 'explain', 'Stopped explaining at 1:1:A:G: x', now() + interval '40 s')",
            {"j": job},
        )
        add_other_job(conn, user)
        yield conn, job


def add_other_job(conn, user):
    """A second job with everything in it: nothing of it may be counted for the first one."""
    other = conn.execute(
        "INSERT INTO jobs (user_id, filename, file_path, state) VALUES (%s, 'o', 'o', 'done') "
        "RETURNING id",
        (user,),
    ).fetchone()[0]
    variant = conn.execute(
        "INSERT INTO variants (job_id, chrom, pos, ref, alt, rank, shortlisted) "
        "VALUES (%s, '2', 5, 'A', 'G', 1, true) RETURNING id",
        (other,),
    ).fetchone()[0]
    paper = conn.execute(
        "INSERT INTO papers (pmid, title) VALUES ('2', 't') RETURNING id"
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO variant_papers (variant_id, paper_id) VALUES (%s, %s)", (variant, paper)
    )
    conn.execute("INSERT INTO annotations (variant_id, cadd) VALUES (%s, 30)", (variant,))
    conn.execute(
        "INSERT INTO claims (job_id, variant_id, sentence, verified, reject_reason) VALUES "
        "(%(j)s, %(v)s, 's', true, NULL), (%(j)s, %(v)s, 's', false, 'x')",
        {"j": other, "v": variant},
    )
    conn.execute(
        "INSERT INTO job_events (job_id, step, message, created_at) "
        "VALUES (%s, 'annotate', 'a', now() + interval '1 hour')",
        (other,),
    )


def test_metrics_and_counts_of_a_fake_job(fake):
    job, rows = load_job(*fake)
    scores = score_job(rows, TRUTH)
    # Top 20 holds 100 and 200, top 30 also 2300; 2500 failed QC and stays missed.
    assert scores == {"recall@20": 0.5, "recall@30": 0.75, "precision@20": 0.1}
    text = render("fake", job, {"clinvar_on": scores, "full pipeline job": scores}, caveats(job, 4, (2, 3, 1), 7))
    for line in (
        "| time | 42 s |",
        "| QC passed | 24 of 25 |",
        "| shortlist | 2 |",
        "| papers | 1 |",
        "| claims made / verified / rejected | 3 / 2 / 1 |",
        "| AI requests | 3 |",
        "| AI tokens in / out | 700 / 90 |",
        "Research use only",
        "| full pipeline job | 0.500 | 0.750 | 0.100 |",
        "recall@20 can be at most 1.00, because there are 4 pathogenic",
        "At rank 20, 2 of 3 variants with an equal score made the cut (1 of the 3 are pathogenic)",
        "CADD is incomplete: 1 of 25 variants in the pipeline job, 7 in the E-01 rows",
        "Annotation took 30 of 42 s",
        "- 1 of 2 shortlisted variants have accepted claims, after 3 AI requests. The AI step stopped",
    ):
        assert line in text
    assert "VEP" not in text  # the log note belongs to one real job


def test_notes_that_do_not_apply_are_left_out(fake):
    job = {**load_job(*fake)[0], "cadd": 25, "ai_stopped": False}
    text = render("fake", job, {}, caveats(job, 30, None, 25))
    assert "at most 0.67" in text
    assert "CADD" not in text and "At rank 20" not in text and "stopped" not in text


def test_unfinished_job_is_an_error(fake):
    conn, job = fake
    conn.execute("UPDATE jobs SET state = 'running'")
    with pytest.raises(ValueError, match="not done"):
        load_job(conn, job)


def test_job_from_another_vcf_is_an_error(fake):
    _, rows = load_job(*fake)
    with pytest.raises(ValueError, match="not the benchmark"):
        score_job(rows[1:], TRUTH)

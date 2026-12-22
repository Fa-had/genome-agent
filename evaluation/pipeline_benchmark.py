"""E-02: score a finished benchmark job from the real pipeline and compare it with E-01.

  python -m evaluation.pipeline_benchmark <job_id>      (in the api container: needs DATABASE_URL)

Read-only. It uses the database because the API hides rejected claims on purpose.
"""

import argparse
import os
from collections.abc import Mapping
from typing import Any

import psycopg
from psycopg.rows import dict_row

from bio.keys import make_key
from evaluation.benchmark_io import load_rows, read_annotations, read_truth
from evaluation.run_benchmark import DATA, METRICS, evaluate

COUNTS = """
SELECT j.state, j.finished_at - j.started_at AS job_time, j.llm_requests, j.tokens_in, j.tokens_out,
  (SELECT count(*) FROM variants WHERE job_id = j.id) AS variants,
  (SELECT count(*) FROM variants WHERE job_id = j.id AND passed_qc) AS passed_qc,
  (SELECT count(*) FROM variants WHERE job_id = j.id AND shortlisted) AS shortlist,
  (SELECT count(DISTINCT vp.paper_id) FROM variant_papers vp
     JOIN variants v ON v.id = vp.variant_id WHERE v.job_id = j.id) AS papers,
  (SELECT count(*) FROM claims WHERE job_id = j.id) AS claims,
  (SELECT count(*) FROM claims WHERE job_id = j.id AND verified) AS verified,
  (SELECT count(*) FROM claims WHERE job_id = j.id AND reject_reason IS NOT NULL) AS rejected
FROM jobs j WHERE j.id = %s
"""


def load_job(conn: psycopg.Connection, job_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The job's counts and all its variants, best rank first (failed QC has no rank: last)."""
    with conn.cursor(row_factory=dict_row) as cur:
        job = cur.execute(COUNTS, (job_id,)).fetchone()
        if job is None or job["state"] != "done":
            raise ValueError(f"job {job_id} does not exist or is not done")
        rows = cur.execute(
            "SELECT chrom, pos, ref, alt, rank FROM variants WHERE job_id = %s "
            "ORDER BY rank NULLS LAST",
            (job_id,),
        ).fetchall()
    return job, rows


def score_job(rows: list[dict[str, Any]], truth: Mapping[str, Mapping[str, str]]) -> dict[str, float]:
    """E-01's metrics on the job's own ranking. A positive that failed QC counts as missed."""
    keys = [make_key(r["chrom"], r["pos"], r["ref"], r["alt"]) for r in rows]
    if set(keys) != set(truth):
        raise ValueError("the job's variants are not the benchmark's variants")
    ranked = [key for key, r in zip(keys, rows, strict=True) if r["rank"] is not None]
    positives = {key for key, row in truth.items() if row["label"] == "pathogenic"}
    return {name: fn(ranked, positives, k) for name, fn, k in METRICS}


def render(job: Mapping[str, Any], scores: dict[str, float], e01: dict[str, float]) -> str:
    lines = [
        "Research use only. Research priority score, not a clinical classification.",
        "",
        "| metric | E-01 clinvar_on | pipeline job |",
        "| --- | --- | --- |",
        *(f"| {name} | {e01[name]:.3f} | {scores[name]:.3f} |" for name in scores),
        "",
        "| job | value |",
        "| --- | --- |",
        f"| time | {job['job_time'].total_seconds():.0f} s |",
        f"| QC passed | {job['passed_qc']} of {job['variants']} |",
        f"| shortlist | {job['shortlist']} |",
        f"| papers | {job['papers']} |",
        f"| claims made / verified / rejected | {job['claims']} / {job['verified']} / {job['rejected']} |",
        f"| AI requests | {job['llm_requests']} |",
        f"| AI tokens in / out | {job['tokens_in']} / {job['tokens_out']} |",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("job_id")
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    a = ap.parse_args()

    truth = read_truth(DATA / "benchmark_grch38.truth.tsv")
    snapshot = read_annotations(DATA / "benchmark_grch38.annotations.tsv")
    positives = {key for key, row in truth.items() if row["label"] == "pathogenic"}
    e01 = evaluate(load_rows(DATA / "benchmark_grch38.vcf", truth, snapshot), positives)
    with psycopg.connect(a.database_url) as conn:
        job, rows = load_job(conn, a.job_id)
    print(render(job, score_job(rows, truth), e01["clinvar_on"]))


if __name__ == "__main__":
    main()

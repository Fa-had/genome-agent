"""E-02: score a finished benchmark job from the real pipeline and compare it with E-01.

  uv run python -m evaluation.pipeline_benchmark <job_id> \
    --database-url postgresql://genome:genome@localhost:5432/genome

Writes pipeline_results.md and pipeline_metrics.png. It only reads the saved job, so it can be
run again without AI quota. It uses the database because the API hides rejected claims on purpose.
"""

import argparse
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from bio.keys import make_key
from evaluation.benchmark_io import load_rows, read_annotations, read_truth
from evaluation.pipeline_chart import save_chart
from evaluation.run_benchmark import DATA, METRICS, coverage, evaluate, ties

Table = Mapping[str, Mapping[str, float]]
# Seen in the worker log, which is not in the database, so a note belongs to one job only.
LOG_NOTES = {
    "850e259e-d2de-4be5-a454-c1848ec26681": (
        "In this run 8 VEP requests timed out after about 30 s each: about 245 s of the "
        "annotation time, and the reason why 570 variants have no CADD."
    )
}

COUNTS = """
SELECT j.state, j.finished_at - j.started_at AS job_time, j.llm_requests, j.tokens_in, j.tokens_out,
  (SELECT count(*) FROM variants WHERE job_id = j.id) AS variants,
  (SELECT count(*) FROM variants WHERE job_id = j.id AND passed_qc) AS passed_qc,
  (SELECT count(*) FROM variants WHERE job_id = j.id AND shortlisted) AS shortlist,
  (SELECT count(DISTINCT vp.paper_id) FROM variant_papers vp
     JOIN variants v ON v.id = vp.variant_id WHERE v.job_id = j.id) AS papers,
  (SELECT count(*) FROM claims WHERE job_id = j.id) AS claims,
  (SELECT count(*) FROM claims WHERE job_id = j.id AND verified) AS verified,
  (SELECT count(*) FROM claims WHERE job_id = j.id AND reject_reason IS NOT NULL) AS rejected,
  (SELECT count(DISTINCT variant_id) FROM claims
     WHERE job_id = j.id AND reject_reason IS NULL) AS explained,
  (SELECT count(a.cadd) FROM annotations a
     JOIN variants v ON v.id = a.variant_id WHERE v.job_id = j.id) AS cadd,
  (SELECT max(created_at) - min(created_at) FROM job_events
     WHERE job_id = j.id AND step = 'annotate') AS annotate_time,
  EXISTS (SELECT 1 FROM job_events WHERE job_id = j.id AND step = 'explain'
     AND (message LIKE 'Could not explain%%' OR message LIKE 'Stopped explaining at%%')
  ) AS ai_stopped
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


def caveats(
    job: Mapping[str, Any], n_pos: int, tie: tuple[int, int, int] | None, e01_cadd: int
) -> list[str]:
    """What a reader must know before quoting the table."""
    notes = [
        (f"recall@20 can be at most {min(20, n_pos) / n_pos:.2f}, because there are {n_pos} "
        "pathogenic variants and only 20 places."),
        ("`clinvar_on` and the full pipeline job are optimistic: the score reads the same ClinVar "
        "labels that the answer key is made from."),
        ("`clinvar_off` is the fairer number: the ClinVar labels are hidden from the score. It uses "
        "the saved E-01 annotations, not this job's."),
    ]
    if tie:
        notes[-1] += (
            f" At rank 20, {tie[0]} of {tie[1]} variants with an equal score made the cut "
            f"({tie[2]} of the {tie[1]} are pathogenic), so genome position partly decides it."
        )
    if min(job["cadd"], e01_cadd) < job["variants"]:
        notes.append(
            f"CADD is incomplete: {job['cadd']} of {job['variants']} variants in the pipeline job, "
            f"{e01_cadd} in the E-01 rows. `cadd_only` is not a fair baseline yet, because mostly "
            "coding variants have a value and that alone favours them. Fix planned in T-34."
        )
    return notes


def render(job_id: str, job: Mapping[str, Any], table: Table, notes: list[str]) -> str:
    names = [name for name, _, _ in METRICS]
    seconds = f"{job['job_time'].total_seconds():.0f}"
    lines = [
        "# E-02 pipeline benchmark results",
        "",
        "Research use only. Research priority score, not a clinical classification.",
        "",
        "| ranking | " + " | ".join(names) + " |",
        "| --- | " + " | ".join("---" for _ in names) + " |",
        *(f"| {k} | " + " | ".join(f"{v[n]:.3f}" for n in names) + " |" for k, v in table.items()),
        "",
        "![Bar chart of the table above](pipeline_metrics.png)",
        "",
        *(f"- {note}" for note in notes),
        "",
        f"## The job ({job_id})",
        "",
        "| job | value |",
        "| --- | --- |",
        f"| time | {seconds} s |",
        f"| QC passed | {job['passed_qc']} of {job['variants']} |",
        f"| shortlist | {job['shortlist']} |",
        f"| papers | {job['papers']} |",
        f"| claims made / verified / rejected | {job['claims']} / {job['verified']} / {job['rejected']} |",
        f"| AI requests | {job['llm_requests']} |",
        f"| AI tokens in / out | {job['tokens_in']} / {job['tokens_out']} |",
        "",
        "## What this run showed",
        "",
        f"- Annotation took {job['annotate_time'].total_seconds():.0f} of {seconds} s.",
        *([f"- {LOG_NOTES[job_id]}"] if job_id in LOG_NOTES else []),
        (
            f"- {job['explained']} of {job['shortlist']} shortlisted variants have accepted claims, "
            f"after {job['llm_requests']} AI requests."
            + (" The AI gave no answer for some variants (A-02)." if job["ai_stopped"] else "")
        ),
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("job_id")
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    ap.add_argument("--out", type=Path, default=Path(__file__).parent)
    a = ap.parse_args()

    truth = read_truth(DATA / "benchmark_grch38.truth.tsv")
    snapshot = read_annotations(DATA / "benchmark_grch38.annotations.tsv")
    positives = {key for key, row in truth.items() if row["label"] == "pathogenic"}
    e01_rows = load_rows(DATA / "benchmark_grch38.vcf", truth, snapshot)
    with psycopg.connect(a.database_url) as conn:
        job, rows = load_job(conn, a.job_id)
    table = {**evaluate(e01_rows, positives), "full pipeline job": score_job(rows, truth)}
    tie = ties(e01_rows, positives)["clinvar_off"][20]
    notes = caveats(job, len(positives), tie, coverage(e01_rows)["cadd"])
    text = render(a.job_id, job, table, notes)
    (a.out / "pipeline_results.md").write_text(text, encoding="utf-8", newline="\n")
    save_chart(table, len(positives), len(truth), a.out / "pipeline_metrics.png")
    print(text)


if __name__ == "__main__":
    main()

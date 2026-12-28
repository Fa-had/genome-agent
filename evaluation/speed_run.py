"""T-34: run the 100 / 1,000 / 5,000 variant files through the real pipeline, cold and warm.

  uv run python scripts/make_speed_vcfs.py
  uv run python -m evaluation.speed_run --database-url postgresql://.../genome_speed

LIVE: calls MyVariant, VEP, the paper search and the free AI providers. All jobs together may use
at most 45 AI requests. "Cold" empties api_cache, so the database must be a throwaway one with
ClinVar loaded and a name that ends with _speed. Writes speed_results.json after every job, and
then speed_results.md.
"""

import argparse
import json
import logging
import os
import re
from collections.abc import Iterable, Mapping
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from unittest.mock import patch

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

SIZES = (100, 1_000, 5_000)
MAX_REQUESTS = 45
JOB_REQUESTS = 15  # the limit of one job, see llm.client.JobBudget
ANSWER = re.compile(r"LLM answer from( cache)?: (.+)")


def allowed(used: int, cold_left: int) -> int:
    """AI requests the next warm job may send, so that every later cold job keeps its full 15."""
    return max(0, min(JOB_REQUESTS, MAX_REQUESTS - used - JOB_REQUESTS * cold_left))


def step_seconds(events: Iterable[Mapping[str, Any]]) -> dict[str, float]:
    """Seconds from "<step> started" to the last event of that step."""
    start, end = {}, {}
    for event in events:
        step = event["step"]
        if not step:
            continue
        if event["message"] == f"{step} started":
            start[step] = event["created_at"]
        end[step] = event["created_at"]
    return {step: round((end[step] - at).total_seconds(), 1) for step, at in start.items()}


def models(events: Iterable[Mapping[str, Any]]) -> tuple[dict[str, int], dict[str, int]]:
    """Valid answers per exact model: (asked now, from the cache)."""
    asked: dict[str, int] = {}
    cached: dict[str, int] = {}
    for event in events:
        if match := ANSWER.fullmatch(event["message"]):
            counts = cached if match[1] else asked
            counts[match[2]] = counts.get(match[2], 0) + 1
    return asked, cached


def run_one(conn, store, size: int, path: Path, cache: str, requests: int) -> dict[str, Any]:
    from agents.pipeline import run_job
    from llm import client
    from worker.main import process_one

    if cache == "cold":  # keep today's provider counters: the daily limits are real
        conn.execute("DELETE FROM api_cache WHERE key NOT LIKE 'llm:provider:%'")
    user = conn.execute(
        "INSERT INTO users (email, password_hash) VALUES ('speed@example.test', 'x') "
        "ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email RETURNING id"
    ).fetchone()["id"]
    job = conn.execute(
        "INSERT INTO jobs (user_id, filename, file_path) VALUES (%s, %s, %s) RETURNING id",
        (user, path.name, str(path)),
    ).fetchone()["id"]
    os.environ["LLM_MAX_REQUESTS_PER_JOB"] = str(max(1, requests))
    blocked = patch.object(client, "_run_chain", side_effect=client.LLMError("test limit reached"))
    with nullcontext() if requests else blocked:
        process_one(store, run_job)
    row = conn.execute(
        "SELECT state, error, started_at, finished_at - started_at AS took, llm_requests, "
        "tokens_in, tokens_out, "
        "(SELECT count(*) FROM variants WHERE job_id = jobs.id AND passed_qc) AS passed_qc, "
        "(SELECT count(a.cadd) FROM annotations a JOIN variants v ON v.id = a.variant_id "
        " WHERE v.job_id = jobs.id) AS cadd, "
        "(SELECT count(*) FROM claims WHERE job_id = jobs.id AND verified) AS verified, "
        "(SELECT count(*) FROM claims WHERE job_id = jobs.id AND reject_reason IS NOT NULL) "
        " AS rejected FROM jobs WHERE id = %s",
        (job,),
    ).fetchone()
    events = conn.execute(
        "SELECT step, level, message, created_at FROM job_events WHERE job_id = %s ORDER BY id",
        (job,),
    ).fetchall()
    asked, cached = models(events)
    return {
        "variants": size, "cache": cache, "job_id": str(job), "state": row["state"],
        "error": row["error"], "started": row["started_at"].isoformat(timespec="seconds"),
        "seconds": round(row["took"].total_seconds(), 1), "steps": step_seconds(events),
        "passed_qc": row["passed_qc"], "cadd": row["cadd"],
        "requests": row["llm_requests"], "request_limit": requests,
        "tokens_in": row["tokens_in"], "tokens_out": row["tokens_out"],
        "models": asked, "cached_models": cached,
        "verified": row["verified"], "rejected": row["rejected"],
        "warnings": [event["message"] for event in events if event["level"] == "warning"],
    }


def _names(counts: Mapping[str, int]) -> str:
    return ", ".join(f"{name}: {n}" for name, n in counts.items()) or "none"


def render(runs: list[dict[str, Any]]) -> str:
    total = sum(run["requests"] for run in runs)
    return "\n".join([
        "# T-34 speed and AI usage",
        "",
        "Research use only. Real runs of the full pipeline, one after the other, on one laptop. One",
        "run per row, so there is no average. The time depends on the public servers that day.",
        "",
        "| variants | cache | seconds | annotate s | papers s | explain s | with CADD | state |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        *(
            f"| {r['variants']:,} | {r['cache']} | {r['seconds']} | "
            f"{r['steps'].get('annotate', '-')} | {r['steps'].get('papers', '-')} | "
            f"{r['steps'].get('explain', '-')} | "
            f"{r['cadd']} of {r['passed_qc']} | {r['state']} |"
            for r in runs
        ),
        "",
        "## AI usage per job",
        "",
        (
            "| variants | cache | requests | tokens in / out | answers by model | "
            "answers from cache | claims verified / rejected |"
        ),
        "| --- | --- | --- | --- | --- | --- | --- |",
        *(
            f"| {r['variants']:,} | {r['cache']} | {r['requests']} | "
            f"{r['tokens_in']} / {r['tokens_out']} | {_names(r['models'])} | "
            f"{_names(r['cached_models'])} | {r['verified']} / {r['rejected']} |"
            for r in runs
        ),
        "",
        f"- AI requests in total: {total}. The limit for the whole test was {MAX_REQUESTS}.",
        (
            "- Every file holds the same 10 pathogenic benchmark variants, so the AI step has work "
            "at every size. The rest is a random sample of the public genome HG001."
        ),
        "- Cold: the cache was emptied before the job. Warm: the same file again, right after it.",
        *(
            f"- {r['variants']:,} {r['cache']}: only {r['request_limit']} AI requests were left for "
            "this job, so corrections that a normal job may still ask for were not sent. Its time "
            "and requests are those of the saved answers only."
            for r in runs
            if r["request_limit"] < JOB_REQUESTS
        ),
        "",
        "## Jobs and warnings",
        "",
        *(
            f"- {r['variants']:,} {r['cache']}: job {r['job_id']}, started {r['started']}, "
            f"{len(r['warnings'])} warnings"
            + "".join(f"\n  - {w}" for w in dict.fromkeys(r["warnings"]))
            for r in runs
        ),
        "",
    ])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--files", type=Path, default=Path("data/speed"))
    ap.add_argument("--out", type=Path, default=Path(__file__).parent)
    a = ap.parse_args()
    if not str(conninfo_to_dict(a.database_url).get("dbname")).endswith("_speed"):
        ap.error("the database name must end with _speed: this test empties its cache")
    os.environ["DATABASE_URL"] = a.database_url  # before the app's settings are imported
    from worker.store import JobStore

    logging.basicConfig(level=logging.WARNING)
    store = JobStore(a.database_url)
    runs: list[dict[str, Any]] = []
    with psycopg.connect(a.database_url, autocommit=True, row_factory=dict_row) as conn:
        for index, size in enumerate(SIZES):
            for cache in ("cold", "warm"):
                used = sum(run["requests"] for run in runs)
                cold_left = len(SIZES) - index - 1
                requests = JOB_REQUESTS if cache == "cold" else allowed(used, cold_left)
                path = (a.files / f"speed_{size}.vcf").resolve()
                runs.append(run_one(conn, store, size, path, cache, requests))
                (a.out / "speed_results.json").write_text(
                    json.dumps(runs, indent=1) + "\n", encoding="utf-8", newline="\n"
                )
                last = runs[-1]
                print(size, cache, last["state"], last["seconds"], "s,", last["requests"],
                      "AI requests", last["error"] or "", flush=True)
    (a.out / "speed_results.md").write_text(render(runs), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()

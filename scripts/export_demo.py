"""Write a finished demo job as JSON, for scripts/seed_demo.py (T-38, O-01).

  docker compose exec -T api python scripts/export_demo.py JOB_ID > data/sample/demo_job.json

Only for a job of the public demo VCF. The user, all IDs and the file path are left out.
Rebuild the image afterwards (make up): make seed reads the copy inside it.
"""

import datetime as dt
import json
import sys
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agents.chat_agent import ChatTools, cache_key
from app.core.config import settings
from scripts import seed_demo as s

NAME = "Demo analysis (pre-computed)"
_KEY = "concat_ws(':', v.chrom, v.pos, v.ref, v.alt)"


def _plain(value):
    if isinstance(value, dt.datetime):
        return value.astimezone(dt.UTC).isoformat()
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(type(value).__name__)


def _cols(columns: tuple[str, ...], table: str) -> str:
    return ", ".join(f"{table}.{c}" for c in columns)


def _ai_answers(conn: psycopg.Connection, tools: ChatTools, questions: list[str]) -> list[dict]:
    """The cached AI answers of the chat questions, so they can be asked again without internet."""
    answers = []
    for question in dict.fromkeys(questions):
        if (key := cache_key(tools, question)) is None:
            continue
        row = conn.execute("SELECT key, response FROM api_cache WHERE key = %s", (key,)).fetchone()
        if row is None:
            raise SystemExit(f"No cached AI answer for the chat question: {question}")
        answers.append(row)
    return answers


def export(conn: psycopg.Connection, job_id: str) -> str:
    """The JSON text. `conn` must use dict_row."""
    def rows(sql: str) -> list[dict]:
        return conn.execute(sql, (job_id,)).fetchall()

    found = rows(
        f"SELECT {_cols(s.JOB, 'j')}, j.user_id, j.file_path, u.email "
        "FROM jobs j JOIN users u ON u.id = j.user_id WHERE j.id = %s"
    )
    if not found or found[0]["state"] != "done":
        raise SystemExit("There is no finished job with this ID")
    job = found[0]
    if job["filename"] != Path(settings.demo_vcf_path).name:
        raise SystemExit("This is not a job of the public demo VCF: its data must not go into git")
    user_id = job.pop("user_id")
    private = [str(user_id), job.pop("file_path"), job.pop("email"), str(job_id)]
    job["state_json"] = {
        k: v for k, v in job["state_json"].items() if k not in ("job_id", "file_path")
    }
    job["params"] = {**job["params"], "name": NAME}

    variants = rows(
        f"SELECT v.id, {_KEY} AS key, {_cols(s.VARIANT, 'v')} FROM variants v WHERE v.job_id = %s "
        "ORDER BY v.rank NULLS LAST, v.chrom, v.pos, v.ref, v.alt"
    )
    annotations = {row.pop("variant_id"): row for row in rows(
        f"SELECT a.variant_id, {_cols(s.ANNOTATION, 'a')} FROM annotations a "
        "JOIN variants v ON v.id = a.variant_id WHERE v.job_id = %s"
    )}
    for variant in variants:
        variant["annotation"] = annotations.get(variant.pop("id"))
    links = "FROM variant_papers vp JOIN variants v ON v.id = vp.variant_id " \
            "JOIN papers p ON p.id = vp.paper_id WHERE v.job_id = %s"
    data = {
        "job": job,
        "variants": variants,
        "papers": rows(f"SELECT DISTINCT {_cols(s.PAPER, 'p')} {links} ORDER BY p.pmid"),
        "variant_papers": rows(
            f"SELECT {_KEY} AS variant, p.pmid, vp.score, vp.summary {links} "
            "ORDER BY v.rank, vp.score DESC, p.pmid"
        ),
        "claims": rows(
            f"SELECT {_KEY} AS variant, {_cols(s.CLAIM[1:], 'c')} FROM claims c "
            "LEFT JOIN variants v ON v.id = c.variant_id WHERE c.job_id = %s "
            "ORDER BY c.created_at, c.id"
        ),
        "events": rows(
            f"SELECT {_cols(s.EVENT, 'e')} FROM job_events e WHERE e.job_id = %s ORDER BY e.id"
        ),
        "chat": rows(
            f"SELECT {_cols(s.CHAT, 'm')} FROM chat_messages m WHERE m.job_id = %s "
            "ORDER BY m.created_at, m.role DESC"
        ),
        "report": rows(f"SELECT {_cols(s.REPORT, 'r')} FROM reports r WHERE r.job_id = %s")[0],
    }
    questions = [m["content"] for m in data["chat"] if m["role"] == "user"]
    data["ai_answers"] = _ai_answers(conn, ChatTools(conn, job_id, user_id), questions)
    text = json.dumps(data, default=_plain, ensure_ascii=False, indent=1, sort_keys=True)
    if any(value in text for value in private):
        raise SystemExit("The export holds the user's email, an ID or the file path: not written")
    return text


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: export_demo.py JOB_ID")
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        text = export(conn, sys.argv[1])
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()

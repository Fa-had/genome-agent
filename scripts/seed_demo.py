"""Load the pre-computed demo job, so the demo works without internet and AI (T-38, O-01, X-10).

  make seed        # after make up; the same as: docker compose exec api python scripts/seed_demo.py

Reads data/sample/demo_job.json, written by scripts/export_demo.py. Creates the demo user and one
finished job with its variants, papers, claims, report and chat. The AI answers of that chat go into
api_cache, so the same questions can be asked again, word for word. Running it again replaces only
that job (new chat questions go) and sets the password again. Other users' jobs stay as they are.
"""

import json
import secrets
import sys
import uuid
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import settings
from app.core.security import MAX_PASSWORD_BYTES, hash_password

DEMO_FILE = ROOT / "data" / "sample" / "demo_job.json"
DEMO_EMAIL = "demo@example.com"
DEMO_JOB_ID = uuid.UUID("de300000-0000-4000-8000-000000000038")  # fixed: a new seed finds the old job

# What the file holds for each table. IDs, the user and the file path are left out: they are made here.
JOB = (
    "filename", "genome_build", "state", "step", "state_json", "params", "attempts", "llm_requests",
    "tokens_in", "tokens_out", "cost_usd", "created_at", "updated_at", "started_at", "finished_at",
)
VARIANT = (
    "chrom", "pos", "ref", "alt", "qual", "dp", "filter", "passed_qc", "priority_score",
    "score_breakdown", "flags", "rank", "shortlisted",
)
ANNOTATION = (
    "gene", "consequence", "hgvs", "gnomad_af", "clinvar_id", "clinvar_sig", "clinvar_review",
    "sift", "polyphen", "cadd", "source", "raw",
)
PAPER = ("pmid", "title", "abstract", "journal", "year", "url", "source")
VARIANT_PAPER = ("variant", "pmid", "score", "summary")
CLAIM = ("variant", "sentence", "source_ids", "verified", "reject_reason", "created_at")
EVENT = ("step", "level", "message", "created_at")
CHAT = ("role", "content", "source_ids", "created_at")
REPORT = ("markdown", "created_at")
AI_ANSWER = ("key", "response")
_JSON = {"state_json", "params", "score_breakdown", "flags", "raw", "source_ids", "response"}


def _insert(conn: psycopg.Connection, table: str, rows: list[dict], end: str = "") -> None:
    if not rows:
        return
    columns = list(rows[0])
    values = [
        [Jsonb(row[c]) if c in _JSON and row[c] is not None else row[c] for c in columns]
        for row in rows
    ]
    with conn.cursor() as cur:
        cur.executemany(
            f"INSERT INTO {table} ({', '.join(columns)}) "
            f"VALUES ({', '.join(['%s'] * len(columns))}) {end}",
            values,
        )


def _pick(row: dict, columns: tuple[str, ...], **extra) -> dict:
    return {**extra, **{c: row[c] for c in columns}}


def demo_password() -> str:
    """DEMO_PASSWORD, or a new random one. There is no default: it would be public in git."""
    password = settings.demo_password or secrets.token_urlsafe(12)
    if not 8 <= len(password.encode()) <= MAX_PASSWORD_BYTES:
        raise SystemExit(f"DEMO_PASSWORD must be 8 to {MAX_PASSWORD_BYTES} bytes long")
    return password


def seed(conn: psycopg.Connection, data: dict, password: str) -> None:
    """All or nothing: if anything fails, the earlier demo job stays."""
    job, job_id = data["job"], DEMO_JOB_ID
    variant_ids = {v["key"]: uuid.uuid5(job_id, v["key"]) for v in data["variants"]}
    # No file is stored: the job looks like one whose upload was deleted after the retention time.
    file_path = str(Path(settings.upload_dir) / f"{job_id}.vcf")
    state = {**job["state_json"], "job_id": str(job_id), "file_path": file_path}

    with conn.transaction():
        user_id = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, %s) "
            "ON CONFLICT (email) DO UPDATE SET password_hash = EXCLUDED.password_hash RETURNING id",
            (DEMO_EMAIL, hash_password(password)),
        ).fetchone()[0]
        conn.execute("DELETE FROM jobs WHERE id = %s", (job_id,))
        _insert(conn, "jobs", [
            {**_pick(job, JOB), "id": job_id, "user_id": user_id, "file_path": file_path,
             "state_json": state}
        ])
        _insert(conn, "variants", [
            _pick(v, VARIANT, id=variant_ids[v["key"]], job_id=job_id) for v in data["variants"]
        ])
        _insert(conn, "annotations", [
            _pick(v["annotation"], ANNOTATION, variant_id=variant_ids[v["key"]])
            for v in data["variants"] if v["annotation"]
        ])
        # Papers are shared by all jobs: only fill what is missing, never change a saved one.
        _insert(
            conn, "papers", [_pick(p, PAPER) for p in data["papers"]],
            "ON CONFLICT (pmid) DO UPDATE SET " + ", ".join(
                f"{c} = COALESCE(papers.{c}, EXCLUDED.{c})" for c in PAPER if c != "pmid"
            ),
        )
        paper_ids = dict(conn.execute(
            "SELECT pmid, id FROM papers WHERE pmid = ANY(%s)", ([p["pmid"] for p in data["papers"]],)
        ).fetchall())
        _insert(conn, "variant_papers", [
            {"variant_id": variant_ids[link["variant"]], "paper_id": paper_ids[link["pmid"]],
             "score": link["score"], "summary": link["summary"]}
            for link in data["variant_papers"]
        ])
        _insert(conn, "claims", [
            _pick(c, CLAIM[1:], job_id=job_id, variant_id=variant_ids.get(c["variant"]))
            for c in data["claims"]
        ])
        _insert(conn, "job_events", [_pick(e, EVENT, job_id=job_id) for e in data["events"]])
        _insert(conn, "chat_messages", [
            _pick(m, CHAT, job_id=job_id, user_id=user_id) for m in data["chat"]
        ])
        _insert(conn, "reports", [_pick(data["report"], REPORT, job_id=job_id)])
        # The key is a hash of the whole prompt, so an answer can only be used for this same question.
        _insert(
            conn, "api_cache", [_pick(a, AI_ANSWER) for a in data["ai_answers"]],
            "ON CONFLICT (key) DO UPDATE SET response = EXCLUDED.response",
        )


def main() -> None:
    data = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    password = demo_password()
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        seed(conn, data, password)
    shown = "the DEMO_PASSWORD from .env" if settings.demo_password else password
    print(f"Demo job ready: {len(data['variants'])} variants, {len(data['chat'])} chat messages.")
    print(f"Open http://localhost:3000/jobs/{DEMO_JOB_ID}")
    print(f"Email:    {DEMO_EMAIL}\nPassword: {shown}")


if __name__ == "__main__":
    main()

"""T-38, O-01: `make seed` gives a finished job that every screen can show without internet or AI."""

import json
import re

import psycopg
import pytest
from psycopg.rows import dict_row

from app.core.config import settings
from llm import client as llm_client
from scripts import export_demo, seed_demo
from tests.api.conftest import PASSWORD, URL, make_client, upload, vcf_bytes

JOB = f"/api/jobs/{seed_demo.DEMO_JOB_ID}"
TEXT = seed_demo.DEMO_FILE.read_text(encoding="utf-8")
DATA = json.loads(TEXT)
TABLES = ("jobs", "variants", "annotations", "variant_papers", "claims", "job_events",
          "chat_messages", "reports", "users")
CITED = re.compile(r"PMID:\d+|VCV:?\d{9}")


def known_sources(variants) -> set[str]:
    """The evidence set of these variants: their saved papers and ClinVar records."""
    keys = {v["key"] for v in variants}
    ids = {f"PMID:{p['pmid']}" for p in DATA["variant_papers"] if p["variant"] in keys}
    found = (v["annotation"] and v["annotation"]["clinvar_id"] for v in variants)
    return ids | {f"VCV:{int(c.removeprefix('VCV')):09d}" for c in found if c}


@pytest.fixture
def seeded(client, db, monkeypatch):
    """The demo user, logged in after `make seed`. Any AI call fails the test."""
    def no_ai(*_args, **_kwargs):
        raise AssertionError("the offline demo asked the AI")

    monkeypatch.setattr(llm_client, "_run_chain", no_ai)
    db.execute("DELETE FROM papers")
    seed_demo.seed(db, DATA, PASSWORD)
    login = {"email": seed_demo.DEMO_EMAIL, "password": PASSWORD}
    assert client.post("/api/auth/login", json=login).status_code == 200
    return client


def counts(db) -> dict:
    return {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}


# --- the file in git ---


def test_the_file_is_a_complete_run_with_ai_claims_and_chat():
    assert DATA["job"]["state"] == "done" and DATA["job"]["step"] == "verify_report"
    assert len(DATA["variants"]) == 100
    assert DATA["job"]["llm_requests"] > 0
    assert sum(c["verified"] for c in DATA["claims"]) >= 20
    assert [m["role"] for m in DATA["chat"]] == ["user", "assistant"] * (len(DATA["chat"]) // 2)
    assert len(DATA["chat"]) >= 8
    assert 2 <= len(DATA["ai_answers"]) <= 3  # O-01: questions only an AI can answer


def test_the_file_holds_no_private_data():
    assert not re.search(r"[\w.]+@[\w-]+\.\w+", TEXT)
    assert not re.search(r"user_id|password|api_key|/data/uploads|/tmp/", TEXT, re.IGNORECASE)


def test_every_claim_and_chat_source_is_in_the_evidence_set():
    """Must always pass (AGENTS.md rule 7), also for the saved demo."""
    by_key = {v["key"]: v for v in DATA["variants"]}
    for claim in DATA["claims"]:
        if claim["verified"]:
            assert set(claim["source_ids"]) <= known_sources([by_key[claim["variant"]]])
    everything = known_sources(DATA["variants"])
    for message in DATA["chat"]:
        assert set(message["source_ids"] or []) <= everything
    cited = {re.sub(r"VCV:?", "VCV:", s) for s in CITED.findall(DATA["report"]["markdown"])}
    assert cited and cited <= everything


# --- make seed ---


def test_every_screen_of_the_demo_job_works(seeded):
    job = seeded.get(JOB).json()
    assert (job["state"], job["steps_done"], job["name"]) == ("done", 8, export_demo.NAME)
    assert [j["id"] for j in seeded.get("/api/jobs").json()] == [str(seed_demo.DEMO_JOB_ID)]
    assert job["n_variants"] == 100 and job["n_passed_qc"] == 90

    page = seeded.get(f"{JOB}/variants").json()
    top = page["items"][0]
    assert top["gene"] and top["rank"] == 1
    assert seeded.get(f"{JOB}/variants/{top['id']}").status_code == 200
    verified = sum(c["verified"] for c in DATA["claims"])
    assert len(seeded.get(f"{JOB}/claims").json()["items"]) == verified
    for path in ("stats", "variants.csv", "events"):
        assert seeded.get(f"{JOB}/{path}").status_code == 200, path

    report = seeded.get(f"{JOB}/report")
    assert report.text == DATA["report"]["markdown"] and "Research use only" in report.text


def test_the_pdf_is_made_without_internet(seeded):
    pytest.importorskip("weasyprint", exc_type=OSError)
    pdf = seeded.get(f"{JOB}/report?format=pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_the_chat_shows_the_saved_answers(seeded):
    items = seeded.get(f"{JOB}/chat").json()["items"]
    asked = [m["content"] for m in DATA["chat"] if m["role"] == "user"]
    assert [m["question"] for m in items if m["role"] == "user"] == asked
    replies = [m["reply"] for m in items if m["role"] == "assistant"]
    assert len(replies) == len(asked)
    assert all(r["disclaimer"] == "Research use only" and r["kind"] != "failed" for r in replies)
    assert any(s["source_ids"] for r in replies for s in r["sentences"])


def test_asking_a_saved_question_again_gives_the_same_answer_without_ai(seeded):
    items = seeded.get(f"{JOB}/chat").json()["items"]
    for question, answer in zip(items[::2], items[1::2], strict=True):
        body = seeded.post(f"{JOB}/chat", json={"question": question["question"]}).text
        events = [json.loads(x[6:]) for x in body.splitlines() if x.startswith("data: ")]
        assert events[-1]["type"] == "done"
        assert events[-1]["reply"]["sentences"] == answer["reply"]["sentences"]
        assert events[-1]["reply"]["message"] == answer["reply"]["message"]


def test_seeding_again_resets_the_demo_job_and_nothing_else(seeded, db):
    other = make_client("other@example.com")
    other_job = upload(other, vcf_bytes()).json()["id"]
    before = counts(db)
    seeded.post(f"{JOB}/chat", json={"question": "How many variants passed QC?"})

    seed_demo.seed(db, DATA, "another password")

    assert counts(db) == before
    assert other.get(f"/api/jobs/{other_job}").status_code == 200
    assert other.get(JOB).json()["error"]["code"] == "NOT_OWNER"
    login = {"email": seed_demo.DEMO_EMAIL, "password": "another password"}
    assert seeded.post("/api/auth/login", json=login).status_code == 200
    login["password"] = PASSWORD
    assert seeded.post("/api/auth/login", json=login).status_code == 401


def test_a_saved_paper_of_another_job_is_not_changed(seeded, db):
    pmid = DATA["papers"][0]["pmid"]
    db.execute("UPDATE papers SET title = 'Kept', abstract = NULL WHERE pmid = %s", (pmid,))
    seed_demo.seed(db, DATA, PASSWORD)
    row = db.execute("SELECT title, abstract FROM papers WHERE pmid = %s", (pmid,)).fetchone()
    assert row == ("Kept", DATA["papers"][0]["abstract"])


def test_a_failed_seed_keeps_the_earlier_demo_job(seeded, db):
    before = counts(db)
    with pytest.raises(psycopg.Error):
        seed_demo.seed(db, {**DATA, "events": [{**DATA["events"][0], "message": None}]}, PASSWORD)
    assert counts(db) == before


def test_the_export_of_the_seeded_job_is_the_same_file(seeded):
    with psycopg.connect(URL, row_factory=dict_row) as conn:
        assert json.loads(export_demo.export(conn, str(seed_demo.DEMO_JOB_ID))) == DATA


def test_export_needs_the_ai_answer_of_every_chat_question(seeded, db):
    db.execute("DELETE FROM api_cache WHERE key = %s", (DATA["ai_answers"][0]["key"],))
    with (
        psycopg.connect(URL, row_factory=dict_row) as conn,
        pytest.raises(SystemExit, match="No cached AI answer"),
    ):
        export_demo.export(conn, str(seed_demo.DEMO_JOB_ID))


def test_an_ai_question_that_is_not_saved_fails_with_a_clear_message(seeded, monkeypatch):
    def no_internet(*_args, **_kwargs):
        raise llm_client.LLMError("no provider answered")

    monkeypatch.setattr(llm_client, "_run_chain", no_internet)
    body = seeded.post(f"{JOB}/chat", json={"question": "How does the MYBPC3 variant affect the heart?"})
    events = [json.loads(x[6:]) for x in body.text.splitlines() if x.startswith("data: ")]
    assert [e["type"] for e in events[-2:]] == ["error", "done"]
    assert events[-1]["reply"]["sentences"] == [] and seeded.get(f"{JOB}/report").status_code == 200


def test_export_refuses_other_files_and_unfinished_jobs(user, db):
    job_id = upload(user, vcf_bytes(), name="patient.vcf").json()["id"]
    with psycopg.connect(URL, row_factory=dict_row, autocommit=True) as conn:
        with pytest.raises(SystemExit, match="no finished job"):
            export_demo.export(conn, job_id)
        db.execute("UPDATE jobs SET state = 'done' WHERE id = %s", (job_id,))
        with pytest.raises(SystemExit, match="public demo VCF"):
            export_demo.export(conn, job_id)


# --- the password ---


def test_an_empty_password_gives_a_new_random_one(monkeypatch):
    monkeypatch.setattr(settings, "demo_password", "")
    first, second = seed_demo.demo_password(), seed_demo.demo_password()
    assert first != second and len(first) >= 16


def test_the_password_comes_from_the_settings_and_is_not_printed(client, monkeypatch, capsys):
    monkeypatch.setattr(settings, "demo_password", "from the env file")
    seed_demo.main()
    printed = capsys.readouterr().out
    assert "from the env file" not in printed and seed_demo.DEMO_EMAIL in printed
    login = {"email": seed_demo.DEMO_EMAIL, "password": "from the env file"}
    assert client.post("/api/auth/login", json=login).status_code == 200


@pytest.mark.parametrize("password", ["short", "x" * 73])
def test_a_bad_password_is_refused(monkeypatch, password):
    monkeypatch.setattr(settings, "demo_password", password)
    with pytest.raises(SystemExit, match="DEMO_PASSWORD"):
        seed_demo.demo_password()

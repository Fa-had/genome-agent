"""T-30 chat API with a fake AI: no real AI or internet calls."""

import json
import uuid

import pytest

from agents.chat_agent import FAILED, MAX_QUESTION
from agents.chat_agent import client as llm
from app.api import chat
from tests.api.conftest import make_client, upload, vcf_bytes

SENTENCE = {"text": "BRCA1 was sequenced in families.", "source_ids": ["PMID:1"]}
INVENTED = {"text": "BRCA1 invented finding.", "source_ids": ["PMID:999"]}
QUESTION = "What do the records say about BRCA1?"


@pytest.fixture
def job(user, db):
    """A finished job with one BRCA1 variant and one paper."""
    db.execute("TRUNCATE papers CASCADE")
    jid = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'done' WHERE id = %s", (jid,))
    variant = db.execute(
        "INSERT INTO variants (job_id, chrom, pos, ref, alt, rank) "
        "VALUES (%s, '17', 100, 'A', 'G', 1) RETURNING id", (jid,),
    ).fetchone()[0]
    db.execute("INSERT INTO annotations (variant_id, gene) VALUES (%s, 'BRCA1')", (variant,))
    paper = db.execute(
        "INSERT INTO papers (pmid, title, abstract) VALUES ('1', 'T', %s) RETURNING id",
        (SENTENCE["text"],),
    ).fetchone()[0]
    db.execute("INSERT INTO variant_papers (variant_id, paper_id) VALUES (%s, %s)", (variant, paper))
    return jid


@pytest.fixture(autouse=True)
def ai(monkeypatch):
    """The fake AI: gives one supported and one invented sentence, or raises `ai["error"]`."""
    fake = {"error": None}

    async def complete_json(_store, _job_id, schema, **_kwargs):
        if fake["error"]:
            raise fake["error"]
        return schema.model_validate({"sentences": [SENTENCE, INVENTED]})

    monkeypatch.setattr(llm, "complete_json", complete_json)
    return fake


def ask(who, jid, question=QUESTION):
    return who.post(f"/api/jobs/{jid}/chat", json={"question": question})


def events_of(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "no-transform" in response.headers["cache-control"]
    return [json.loads(x[6:]) for x in response.text.splitlines() if x.startswith("data: ")]


def assert_error(response, status, code):
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)


def test_owner_streams_events_and_the_history_is_saved(user, job, db):
    response = ask(user, job, f"  {QUESTION} ")
    events = events_of(response)
    assert events[0] == {"type": "status", "status": "searching"}
    assert [e for e in events if e["type"] == "sentence"] == [{"type": "sentence", **SENTENCE}]
    assert events[-1]["type"] == "done" and events[-1]["reply"]["sentences"] == [SENTENCE]
    ask(user, job, "How many variants?")

    history = user.get(f"/api/jobs/{job}/chat").json()
    assert history["disclaimer"] == "Research use only"
    items = history["items"]
    assert [m["role"] for m in items] == ["user", "assistant"] * 2
    assert items[0]["question"] == QUESTION and items[1]["reply"] == events[-1]["reply"]
    assert items[3]["reply"]["message"] == "This job has 1 variants."

    stored = db.execute("SELECT content, source_ids FROM chat_messages").fetchall()
    assert [ids for _, ids in stored if ids] == [["PMID:1"]]
    # Rejected text is in no event, not in the history and not in the table.
    for text in (response.text, json.dumps(history), str(stored)):
        assert "invented" not in text and "reject" not in text
    # Only the source fields: a random job ID may contain "999".
    replies = [events[-1]["reply"], *(m["reply"] for m in items if m["reply"])]
    assert {i for r in replies for s in r["sentences"] for i in s["source_ids"]} == {"PMID:1"}


@pytest.mark.parametrize("error", [llm.LLMError("down"), RuntimeError("bug")])
def test_ai_failure_is_an_event_and_is_saved(user, job, ai, error):
    ai["error"] = error
    events = events_of(ask(user, job))
    assert [e["type"] for e in events[-2:]] == ["error", "done"]
    reply = user.get(f"/api/jobs/{job}/chat").json()["items"][1]["reply"]
    assert (reply["kind"], reply["message"]) == ("failed", FAILED)


def test_job_deleted_during_the_answer_still_ends_with_done(user, job, db, monkeypatch):
    save = chat._save_reply

    def delete_then_save(*args):
        db.execute("DELETE FROM jobs WHERE id = %s", (job,))
        save(*args)

    monkeypatch.setattr(chat, "_save_reply", delete_then_save)
    events = events_of(ask(user, job))
    assert events[-2] == {"type": "error", "reason": "not_saved", "message": chat.NOT_SAVED}
    assert events[-1]["type"] == "done"


def test_only_the_owner_of_a_known_job_may_chat(user, job):
    other = make_client("other@example.com")
    unknown = uuid.uuid4()
    for call in (ask, lambda who, jid: who.get(f"/api/jobs/{jid}/chat")):
        assert_error(call(other, job), 403, "NOT_OWNER")
        assert_error(call(user, unknown), 404, "NOT_FOUND")
    user.cookies.clear()
    assert_error(ask(user, job), 401, "NOT_AUTHENTICATED")
    assert_error(user.get(f"/api/jobs/{job}/chat"), 401, "NOT_AUTHENTICATED")


@pytest.mark.parametrize("state", ["queued", "running", "failed"])
def test_unfinished_job_is_refused(user, job, db, state):
    db.execute("UPDATE jobs SET state = %s WHERE id = %s", (state, job))
    assert_error(ask(user, job), 404, "NOT_FOUND")
    assert user.get(f"/api/jobs/{job}/chat").json()["items"] == []


@pytest.mark.parametrize("body", [
    b"{}", b"no json", b'{"question": null}', b'{"question": ""}', b'{"question": " \\n "}',
    b'{"question": "' + b"x" * 100_000 + b'"}',  # refused before the JSON is read
    b'{"question": "a\\u0000b"}', b'{"question": "\\ud800"}',
    json.dumps({"question": "x" * (MAX_QUESTION + 1)}).encode(),
])
def test_bad_question_is_422_and_saves_nothing(user, job, db, body):
    response = user.post(
        f"/api/jobs/{job}/chat", content=body, headers={"content-type": "application/json"}
    )
    assert_error(response, 422, "VALIDATION_ERROR")
    assert db.execute("SELECT count(*) FROM chat_messages").fetchone() == (0,)


def test_longest_question_is_accepted(user, job):
    assert events_of(ask(user, job, "x" * MAX_QUESTION))[-1]["type"] == "done"

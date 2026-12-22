"""X-05: 20 chat questions per hour and 2 active jobs per user, counted in the database."""

import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from agents.chat_agent import ChatEvent
from app.api import chat, jobs
from app.core.config import settings
from app.main import app
from tests.api.conftest import make_client, upload, vcf_bytes


def _refused(response, reason=None):
    assert response.status_code == 429
    error = response.json()["error"]
    assert (error["code"], error.get("reason")) == ("RATE_LIMITED", reason)


def _ask(who, jid):
    # A count question is answered by code, so no AI is needed.
    return who.post(f"/api/jobs/{jid}/chat", json={"question": "How many variants?"})


def test_question_21_is_refused_until_the_hour_is_over(user, db):
    jid = upload(user, vcf_bytes()).json()["id"]
    second = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'done'")
    for _ in range(20):
        assert _ask(user, jid).status_code == 200
    _refused(_ask(user, jid), "hourly_limit")
    _refused(_ask(user, second), "hourly_limit")  # per user, not per job
    assert len(user.get(f"/api/jobs/{jid}/chat").json()["items"]) == 40

    other = make_client("other@example.com")
    theirs = upload(other, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'done'")
    assert _ask(other, theirs).status_code == 200

    db.execute("UPDATE chat_messages SET created_at = created_at - interval '61 minutes'")
    assert _ask(user, jid).status_code == 200


def test_a_question_counts_from_its_start_even_if_the_page_is_closed(user, db, monkeypatch):
    jid = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'done'")
    monkeypatch.setattr(settings, "chat_limit_per_hour", 2)
    assert _ask(user, jid).status_code == 200
    saved_at_start = []

    async def closed(*_args):  # the stream stops before "done", as when the page is closed
        saved_at_start.append(db.execute("SELECT count(*) FROM chat_messages").fetchone()[0])
        yield ChatEvent(type="status", status="searching")

    monkeypatch.setattr(chat, "stream_answer", closed)
    assert _ask(user, jid).status_code == 200
    assert saved_at_start == [3]  # one pair and the new question
    _refused(_ask(user, jid), "hourly_limit")
    items = user.get(f"/api/jobs/{jid}/chat").json()["items"]
    assert [item["role"] for item in items] == ["user", "assistant"]


def test_parallel_questions_cannot_pass_the_limit(user, db, monkeypatch):
    jid = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'done'")
    monkeypatch.setattr(settings, "chat_limit_per_hour", 3)
    with ThreadPoolExecutor(8) as pool:
        codes = [r.status_code for r in pool.map(lambda _: _ask(user, jid), range(8))]
    answered = codes.count(200)  # others may be refused because one was being answered
    assert 1 <= answered <= 3 and codes.count(429) == 8 - answered
    items = user.get(f"/api/jobs/{jid}/chat").json()["items"]
    assert [item["role"] for item in items] == ["user", "assistant"] * answered


def test_closing_the_page_stops_the_answer_and_the_user_can_ask_again(user, db, monkeypatch):
    jid = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'done'")
    seen = []

    async def slow(*_args):
        yield ChatEvent(type="status", status="writing")
        # A second question of the same user, while this one is being answered.
        seen.append(await asyncio.to_thread(_ask, user, jid))
        page_open.clear()
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            seen.append("stopped")
            raise

    async def open_and_close_the_page():
        body = [{"type": "http.request", "body": json.dumps({"question": "Q"}).encode()}]

        async def receive():
            if body:
                return body.pop()
            while page_open.is_set():
                await asyncio.sleep(0.02)
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        cookie = "; ".join(f"{name}={value}" for name, value in user.cookies.items())
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
            "path": f"/api/jobs/{jid}/chat", "raw_path": b"", "query_string": b"",
            "root_path": "", "scheme": "http", "server": ("test", 80), "client": ("test", 1),
            "headers": [(b"content-type", b"application/json"), (b"cookie", cookie.encode())],
        }
        await asyncio.wait_for(app(scope, receive, send), 10)

    sent, page_open = [], threading.Event()
    page_open.set()
    with monkeypatch.context() as patch:
        patch.setattr(chat, "stream_answer", slow)
        asyncio.run(open_and_close_the_page())
    assert sent[0]["status"] == 200
    _refused(seen[0], "busy")
    assert seen[1] == "stopped"
    assert db.execute("SELECT role FROM chat_messages").fetchall() == [("user",)]
    assert _ask(user, jid).status_code == 200  # the lock is gone


def test_parallel_uploads_cannot_pass_the_job_limit(user, monkeypatch):
    # Without the early check, so that only the one in the transaction decides.
    check, calls = jobs.check_job_limit, []
    barrier = threading.Barrier(4)

    def second_check_only(db, user_id):
        if threading.get_ident() in calls:
            return check(db, user_id)
        calls.append(threading.get_ident())
        barrier.wait(10)

    monkeypatch.setattr(jobs, "check_job_limit", second_check_only)
    with ThreadPoolExecutor(4) as pool:
        codes = [r.status_code for r in pool.map(lambda _: upload(user, vcf_bytes()), range(4))]
    assert sorted(codes) == [202, 202, 429, 429]


@pytest.mark.parametrize("state", ["queued", "running"])
def test_third_active_job_is_refused_until_one_finishes(user, db, tmp_path, monkeypatch, state):
    demo = tmp_path / "demo.vcf"
    demo.write_bytes(vcf_bytes())
    monkeypatch.setattr(settings, "demo_vcf_path", str(demo))
    failed = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'failed'")
    first = upload(user, vcf_bytes()).json()["id"]
    assert user.post("/api/jobs/demo").status_code == 202
    db.execute("UPDATE jobs SET state = %s WHERE state = 'queued'", (state,))

    _refused(upload(user, vcf_bytes()))
    _refused(user.post("/api/jobs/demo"))
    _refused(user.post(f"/api/jobs/{failed}/retry"))
    assert len(list((tmp_path / "uploads").glob("*.vcf"))) == 3  # refused files are removed
    assert upload(make_client("other@example.com"), vcf_bytes()).status_code == 202

    db.execute("UPDATE jobs SET state = 'done' WHERE id = %s", (first,))
    assert user.post(f"/api/jobs/{failed}/retry").status_code == 200

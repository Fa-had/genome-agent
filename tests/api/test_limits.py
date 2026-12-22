"""X-05: 20 chat questions per hour and 2 active jobs per user, counted in the database."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from agents.chat_agent import ChatEvent
from app.api import chat
from app.core.config import settings
from tests.api.conftest import make_client, upload, vcf_bytes


def _refused(response):
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"


def _ask(who, jid):
    # A count question is answered by code, so no AI is needed.
    return who.post(f"/api/jobs/{jid}/chat", json={"question": "How many variants?"})


def test_question_21_is_refused_until_the_hour_is_over(user, db):
    jid = upload(user, vcf_bytes()).json()["id"]
    second = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'done'")
    for _ in range(20):
        assert _ask(user, jid).status_code == 200
    _refused(_ask(user, jid))
    _refused(_ask(user, second))  # per user, not per job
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
    _refused(_ask(user, jid))
    items = user.get(f"/api/jobs/{jid}/chat").json()["items"]
    assert [item["role"] for item in items] == ["user", "assistant"]


def test_parallel_questions_cannot_pass_the_limit(user, db, monkeypatch):
    jid = upload(user, vcf_bytes()).json()["id"]
    db.execute("UPDATE jobs SET state = 'done'")
    monkeypatch.setattr(settings, "chat_limit_per_hour", 3)
    with ThreadPoolExecutor(8) as pool:
        codes = [r.status_code for r in pool.map(lambda _: _ask(user, jid), range(8))]
    assert sorted(codes) == [200] * 3 + [429] * 5
    items = user.get(f"/api/jobs/{jid}/chat").json()["items"]
    assert [item["role"] for item in items] == ["user", "assistant"] * 3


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

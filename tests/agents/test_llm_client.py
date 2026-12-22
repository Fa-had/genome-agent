import asyncio
import json
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import BaseModel

from agents.state import Claim
from llm import client
from worker.store import JobStore


class Answer(BaseModel):
    count: int


def _reply(content='{"count":2}'):
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 9},
    }


def test_fixture_ai_answer_validates_claims_without_marking_them_verified(
    llm_job, monkeypatch, fixture_ai_answer,
):
    class ClaimAnswer(BaseModel):
        claims: list[Claim]

    store, job, _, _ = llm_job
    monkeypatch.setattr(client, "_post", lambda *_: _reply(json.dumps(fixture_ai_answer["answer"])))
    answer = asyncio.run(client.complete_json(
        store, job, ClaimAnswer, system="Explain the fixture", prompt=f"Fixture evidence {job}",
    ))

    assert [claim.source_ids for claim in answer.claims] == [["PMID:1001"], ["VCV:999999999"]]
    assert all(not claim.verified for claim in answer.claims)


def test_provider_order_and_empty_slots(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith("LLM_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("LLM_3_BASE_URL", "https://third.example")
    monkeypatch.setenv("LLM_3_API_KEY", "fixture")
    monkeypatch.setenv("LLM_3_MODEL", "third-model")
    (tmp_path / ".env").write_text(
        "LLM_1_BASE_URL=https://first.example/v1\nLLM_1_API_KEY=fixture\n"
        "LLM_1_MODEL=first-model\nLLM_2_MODEL=unused\n"
    )
    assert [p.model for p in client._providers()] == ["first-model", "third-model"]
    monkeypatch.setenv("LLM_2_BASE_URL", "https://second.example")
    monkeypatch.setenv("LLM_2_API_KEY", "fixture")
    with pytest.raises(client.LLMError, match=":free"):
        list(client._providers())


@pytest.fixture
def llm_job(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    store = JobStore(url)
    stamp = uuid4().hex
    providers = [
        client.Provider(_env_file=None, name=f"fixture-{stamp}-{i}", model=f"model-{i}")
        for i in range(2)
    ]
    budget = client.JobBudget(_env_file=None, max_requests_per_job=15, max_tokens_per_job=60_000)
    monkeypatch.setattr(client, "JobBudget", lambda: budget)
    monkeypatch.setattr(client, "_providers", lambda: iter(providers))
    monkeypatch.setattr(client, "_post", lambda *_: pytest.fail("LLM response fixture required"))
    with store.connect() as conn:
        user = conn.execute(
            "INSERT INTO users (email, password_hash) VALUES (%s, 'fixture') RETURNING id",
            (f"{stamp}@example.test",),
        ).fetchone()["id"]
        job = conn.execute(
            "INSERT INTO jobs (user_id, filename, file_path) VALUES (%s, 'fixture', 'fixture') RETURNING id",
            (user,),
        ).fetchone()["id"]
    yield store, job, providers, budget
    with store.connect() as conn:
        conn.execute("DELETE FROM users WHERE id = %s", (user,))
        conn.execute(
            "DELETE FROM api_cache WHERE key LIKE %s", (f"llm:provider:fixture-{stamp}-%",)
        )


def _complete(store, job, suffix=""):
    return asyncio.run(
        client.complete_json(
            store,
            job,
            Answer,
            system="Count items",
            prompt=f"Fixture {job}{suffix}",
        )
    )


def test_rate_limit_fallback_cache_and_usage(llm_job, monkeypatch):
    store, job, providers, _ = llm_job
    providers[0].daily_requests = 1
    waits, calls = [], []

    def post(provider, *_args):
        calls.append(provider.name)
        if provider is providers[0]:
            raise client._HTTPFailure(429)
        return _reply()

    monkeypatch.setattr(client, "sleep", waits.append)
    monkeypatch.setattr(client, "_post", post)
    assert _complete(store, job).count == _complete(store, job).count == 2
    assert calls == [provider.name for provider in providers] and waits == [1]  # then the daily limit
    with store.connect() as conn:
        assert conn.execute(
            "SELECT llm_requests, tokens_in, tokens_out FROM jobs WHERE id = %s", (job,)
        ).fetchone() == {"llm_requests": 2, "tokens_in": 5, "tokens_out": 4}
        day = datetime.now(UTC).date()
        assert client._read(conn, f"llm:provider:{providers[0].name}:{day}") == {
            "requests": 1,
            "tokens": 0,
        }
        assert client._read(conn, f"llm:provider:{providers[1].name}:{day}") == {
            "requests": 1,
            "tokens": 9,
        }
        assert (
            providers[1].name
            in conn.execute(
                "SELECT message FROM job_events WHERE job_id = %s ORDER BY id DESC LIMIT 1", (job,)
            ).fetchone()["message"]
        )
        # Only the provider that answered is named for the report, not the one that sent 429.
        answers = conn.execute(
            "SELECT message FROM job_events WHERE job_id = %s AND message LIKE 'LLM answer from:%%'",
            (job,),
        ).fetchall()
        assert [row["message"] for row in answers] == [
            f"LLM answer from: {providers[1].name} ({providers[1].model})"
        ]


def test_our_daily_limit_fails_at_once_without_a_request(llm_job, monkeypatch):
    store, job, providers, _ = llm_job
    providers[0].daily_requests = providers[1].daily_tokens = 1
    with store.connect() as conn:
        client._reserve(conn, providers[0], 1)
    monkeypatch.setattr(client, "sleep", lambda _seconds: pytest.fail("no retry"))
    # The fixture's _post fails the test if anything is sent.
    with pytest.raises(client.LLMError, match="our daily limit is reached") as failure:
        _complete(store, job)
    assert failure.value.reason == "ai_daily_limit"


def test_our_limit_per_minute_waits_and_then_says_busy(llm_job, monkeypatch):
    store, job, providers, _ = llm_job
    with store.connect() as conn:
        for provider in providers:
            provider.rpm = 1
            assert client._reserve(conn, provider, 1)
    waits = []
    monkeypatch.setattr(client, "sleep", waits.append)
    # The fixture's _post fails the test if anything is sent.
    with pytest.raises(client.LLMError) as failure:
        _complete(store, job)
    assert (failure.value.reason, waits) == ("ai_busy", [1, 2, 4, 8] * 2)


@pytest.mark.parametrize("status, second_daily_tokens, reason", [
    (429, None, "ai_busy"),
    (429, 1, "ai_busy"),  # one provider is busy, the other one is done for today
    (500, 1, None),
])
def test_the_reason_covers_all_providers(
    llm_job, monkeypatch, status, second_daily_tokens, reason
):
    store, job, providers, _ = llm_job
    providers[1].daily_tokens = second_daily_tokens
    waits = []

    def post(*_args):
        raise client._HTTPFailure(status)

    monkeypatch.setattr(client, "sleep", waits.append)
    monkeypatch.setattr(client, "_post", post)
    with pytest.raises(client.LLMError) as failure:
        _complete(store, job)
    assert failure.value.reason == reason
    assert waits[:4] == ([1, 2, 4, 8] if status == 429 else [])


def test_a_cached_answer_names_the_model_that_wrote_it(llm_job, monkeypatch):
    store, job, providers, _ = llm_job
    model = f"{providers[0].name} ({providers[0].model})"
    monkeypatch.setattr(client, "_post", lambda *_: _reply())
    with store.connect() as conn:
        second = conn.execute(
            "INSERT INTO jobs (user_id, filename, file_path) "
            "SELECT user_id, 'fixture', 'fixture' FROM jobs WHERE id = %s RETURNING id", (job,),
        ).fetchone()["id"]

    def ask_from_second_job():
        answer = asyncio.run(client.complete_json(
            store, second, Answer, system="Count items", prompt=f"Fixture {job}",
        ))
        with store.connect() as conn:
            return answer.count, conn.execute(
                "SELECT message FROM job_events WHERE job_id = %s ORDER BY id DESC LIMIT 1",
                (second,),
            ).fetchone()["message"]

    _complete(store, job)
    monkeypatch.setattr(client, "_post", lambda *_: pytest.fail("the cache must answer"))
    assert ask_from_second_job() == (2, f"LLM answer from cache: {model}")
    with store.connect() as conn:  # an entry from before the model was stored: only the text
        conn.execute(
            "UPDATE api_cache SET response = response->'content' "
            "WHERE key LIKE 'llm:answer:%%' AND response->>'model' = %s", (model,),
        )
    assert ask_from_second_job() == (2, "LLM answer from cache: model not recorded")


@pytest.mark.parametrize("entry, message", [
    ({"content": '{"count":7}', "model": 5}, "LLM answer from cache: model not recorded"),
    ({"content": 5, "model": "m"}, None), ({}, None), ([1], None), ("no json", None),
])
def test_a_damaged_cache_entry_never_crashes(llm_job, monkeypatch, entry, message):
    store, job, providers, _ = llm_job
    monkeypatch.setattr(client, "_post", lambda *_: _reply())
    _complete(store, job)
    with store.connect() as conn:
        conn.execute(
            "UPDATE api_cache SET response = %s WHERE response->>'model' = %s",
            (client.Jsonb(entry), f"{providers[0].name} ({providers[0].model})"),
        )
    assert _complete(store, job).count == (7 if message else 2)
    with store.connect() as conn:
        last = conn.execute(
            "SELECT message FROM job_events WHERE job_id = %s ORDER BY id DESC LIMIT 1", (job,)
        ).fetchone()["message"]
    assert last == (message or f"LLM answer from: {providers[0].name} ({providers[0].model})")


def test_invalid_json_retries_and_payment_error(llm_job, monkeypatch):
    store, job, providers, _ = llm_job
    providers.pop()
    calls = []

    def post(*_args):
        calls.append(1)
        return _reply('{"count":"invalid"}')

    monkeypatch.setattr(client, "_post", post)
    with pytest.raises(client.LLMError, match="after two retries"):
        _complete(store, job)
    assert len(calls) == 3

    def payment_required(*_args):
        raise client._HTTPFailure(402)

    monkeypatch.setattr(client, "_post", payment_required)
    with pytest.raises(client.LLMError, match="402: free credits unavailable"):
        _complete(store, job)


def test_provider_pacing_and_job_caps(llm_job, monkeypatch):
    store, job, providers, budget = llm_job
    providers[0].rpm = 1
    providers[1].daily_tokens = 20
    with store.connect() as conn:
        assert client._reserve(conn, providers[0], 2)
        assert client._reserve(conn, providers[0], 2) is None
        assert client._reserve(conn, providers[1], 19)
        with pytest.raises(client._DailyLimit):
            client._reserve(conn, providers[1], 2)

    providers[0].rpm = None
    monkeypatch.setattr(client, "_post", lambda *_: _reply())
    budget.max_requests_per_job = 1
    assert _complete(store, job).count == 2
    with pytest.raises(client.LLMError, match="budget exhausted"):
        _complete(store, job, "different prompt")
    budget.max_requests_per_job = 15
    budget.max_tokens_per_job = 512
    with pytest.raises(client.LLMError, match="budget exhausted"):
        _complete(store, job, "different prompt")


def test_kept_budget_blocks_new_requests_but_not_cached_answers(llm_job, monkeypatch):
    store, job, _, budget = llm_job
    monkeypatch.setattr(client, "_post", lambda *_: _reply())
    budget.max_requests_per_job = 3

    def ask(prompt, **keep):
        return asyncio.run(client.complete_json(
            store, job, Answer, system="Count", prompt=f"{prompt} {job}", **keep,
        ))

    assert ask("first", keep_requests=2).count == 2  # uses 1 of 3 and leaves 2
    for keep in ({"keep_requests": 2}, {"keep_tokens": 59_900}):
        with pytest.raises(client.LLMError, match="budget exhausted"):
            ask("second", **keep)
    assert ask("first", keep_requests=15, keep_tokens=60_000).count == 2
    assert ask("second", keep_requests=1).count == 2

import asyncio
import json
import os
from datetime import UTC, datetime
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError, URLError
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
            "DELETE FROM api_cache WHERE key LIKE %s OR key LIKE %s",
            (f"llm:provider:fixture-{stamp}-%", f"llm:job:{job}:%"),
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
    assert calls == [provider.name for provider in providers] and waits == [4]  # then the daily limit
    with store.connect() as conn:
        assert conn.execute(
            "SELECT llm_requests, tokens_in, tokens_out FROM jobs WHERE id = %s", (job,)
        ).fetchone() == {"llm_requests": 1, "tokens_in": 5, "tokens_out": 4}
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
    assert failure.value.reason == "ai_busy"
    assert len(waits) == 4 and all(59 < seconds <= 60 for seconds in waits)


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
    assert waits[:4] == ([4, 8, 16, 32] if status == 429 else [])


def _events(store, job):
    with store.connect() as conn:
        return [row["message"] for row in conn.execute(
            "SELECT message FROM job_events WHERE job_id = %s ORDER BY id", (job,)
        ).fetchall()]


@pytest.mark.parametrize("wait", ["tokens per minute", "retry-after", "daily limit"])
def test_the_next_provider_answers_instead_of_a_long_wait(llm_job, monkeypatch, clock, wait):
    store, job, providers, budget = llm_job
    budget.switch_after_seconds = 10
    first, second = providers
    first.tpm = 1_000
    if wait == "daily limit":
        first.daily_requests = 1
    if wait != "retry-after":
        with store.connect() as conn:
            client._reserve(conn, first, 1, 900)
    asked = []

    def post(provider, *_args):
        asked.append(provider)
        if provider is first:
            raise client._HTTPFailure(429, 45)
        return _reply()

    monkeypatch.setattr(client, "_post", post)
    assert _complete(store, job).count == 2
    assert clock == [] and asked[-1] is second and _requests(store, job) == 1
    why = {"tokens per minute": "it would wait 60 s", "retry-after": "it would wait 45 s"}
    assert (
        f"LLM request to {first.name} ({first.model}): fallback to {second.name}, "
        f"{why.get(wait, wait)}"
    ) in _events(store, job)


def test_the_last_provider_left_waits_and_never_falls_back_to_itself(llm_job, monkeypatch, clock):
    store, job, providers, _ = llm_job
    first, second = providers
    first.daily_requests, second.tpm = 1, 1_000
    with store.connect() as conn:
        for provider in providers:
            client._reserve(conn, provider, 1, 900)
    monkeypatch.setattr(client, "_post", lambda *_: _reply())
    assert _complete(store, job).count == 2
    assert clock == [60]
    assert [event for event in _events(store, job) if "fallback" in event] == [
        f"LLM request to {first.name} ({first.model}): fallback to {second.name}, daily limit"
    ]


def test_max_wait_limits_all_waits_of_one_call(llm_job, monkeypatch, clock):
    store, job, providers, _ = llm_job
    providers[0].tpm = 1_000
    with store.connect() as conn:
        client._reserve(conn, providers[0], 1, 900)

    def post(*_args):
        raise client._HTTPFailure(429)

    monkeypatch.setattr(client, "_post", post)
    with pytest.raises(client.LLMError) as failure:
        asyncio.run(client.complete_json(
            store, job, Answer, system="Count", prompt=f"Chat {job}", max_wait=20,
        ))
    assert failure.value.reason == "ai_busy"
    assert clock == [4, 8]  # not 60 s for our own limit, and not the 16 s after the third 429


@pytest.mark.parametrize("wait, waits", [(60, [60]), (61, [])])
def test_only_a_wait_over_the_setting_switches(llm_job, monkeypatch, clock, wait, waits):
    store, job, providers, _ = llm_job
    replies = [client._HTTPFailure(429, wait), _reply()]
    asked = []

    def post(provider, *_args):
        asked.append(provider)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(client, "_post", post)
    assert _complete(store, job).count == 2
    assert clock == waits
    assert asked == [providers[0], providers[0] if waits else providers[1]]


def test_a_provider_with_two_cut_off_answers_becomes_the_last_resort(llm_job, monkeypatch):
    store, job, providers, _ = llm_job
    first, second = providers
    cut_off = _reply("")
    cut_off["choices"][0]["finish_reason"] = "length"
    asked = []

    def post(provider, *_args):
        asked.append(provider)
        return cut_off if provider is first else _reply()

    monkeypatch.setattr(client, "_post", post)
    for number in range(2):
        with pytest.raises(client.LLMError, match="invalid JSON"):
            asyncio.run(client.complete_json(
                store, job, Answer, system="Count", prompt=f"{number} {job}", json_retries=0,
            ))
    assert _complete(store, job).count == 2
    assert asked == [first, first, second]


@pytest.mark.parametrize("setting", [
    '{"reasoning_effort":"low","include_reasoning":false}',  # Groq
    '{"reasoning":{"enabled":false}}',  # OpenRouter
    "",
])
def test_each_provider_gets_its_own_reasoning_fields(tmp_path, monkeypatch, setting):
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith("LLM_"):
            monkeypatch.delenv(name)
    for name, value in {
        "BASE_URL": "https://first.example/v1", "API_KEY": "fixture-key", "MODEL": "m",
        "REASONING": setting,
    }.items():
        monkeypatch.setenv(f"LLM_1_{name}", value)
    sent = []

    class Opener:
        def open(self, request, timeout):
            sent.append(json.loads(request.data))
            return BytesIO(b"{}")

    monkeypatch.setattr(client, "build_opener", lambda *_: Opener())
    [provider] = client._providers()
    client._post(provider, [], 7)
    assert sent == [{**json.loads(setting or "{}"), "model": "m", "messages": [], "max_tokens": 7}]
    monkeypatch.setenv("LLM_1_REASONING", "low")  # not JSON
    with pytest.raises(client.LLMError, match=r"The LLM_1_\* settings are invalid") as failure:
        list(client._providers())
    assert "fixture-key" not in str(failure.value)


def test_we_wait_for_the_first_provider_if_the_next_one_fails(llm_job, monkeypatch, clock):
    store, job, providers, budget = llm_job
    budget.switch_after_seconds = 10
    first, second = providers
    first.tpm = 1_000
    asked = []

    def post(provider, *_args):
        asked.append(provider)
        if provider is second:
            raise client._HTTPFailure(401)
        return _reply()

    monkeypatch.setattr(client, "_post", post)
    for number in range(4):
        with store.connect() as conn:
            client._write(conn, f"llm:provider:{first.name}:recent", [
                [client.datetime.now(UTC).timestamp(), 900],
            ])
        assert _complete(store, job, number).count == 2
    # After two failures the second provider is not tried any more: it only costs requests.
    assert asked == [second, first, second, first, first, first]
    assert len(clock) == 4 and _requests(store, job) == 6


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
    with pytest.raises(client.LLMError, match=r"invalid JSON \(tries: 3\)"):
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
        with pytest.raises(client._TooEarly):
            client._reserve(conn, providers[0], 2)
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


def test_kept_budget_blocks_retries_but_not_first_requests(llm_job, monkeypatch):
    store, job, _, budget = llm_job
    replies = []
    monkeypatch.setattr(client, "_post", lambda *_: _reply(*replies))
    budget.max_requests_per_job = 4

    def ask(prompt, **keep):
        return asyncio.run(client.complete_json(
            store, job, Answer, system="Count", prompt=f"{prompt} {job}", **keep,
        ))

    assert ask("first", keep_requests=15, keep_tokens=60_000).count == 2
    replies.append("not json")
    for keep in ({"keep_requests": 2}, {"keep_tokens": 59_900}):
        with pytest.raises(client.LLMError, match="budget exhausted"):
            ask("second", **keep)
    assert _requests(store, job) == 3  # one each, no retry
    with pytest.raises(client.LLMError, match=r"tries: 1"):
        ask("third", json_retries=0)


def test_an_empty_answer_is_not_cached(llm_job, monkeypatch):
    class Claims(BaseModel):
        claims: list[str]

    store, job, _, _ = llm_job
    replies = ['{"claims":[]}', '{"claims":["found"]}']
    monkeypatch.setattr(client, "_post", lambda *_: _reply(replies.pop(0)))

    def ask():
        return asyncio.run(client.complete_json(
            store, job, Claims, system="List", prompt=f"Claims {job}",
        )).claims

    assert [ask(), ask(), ask()] == [[], ["found"], ["found"]]  # the third is from the cache
    with store.connect() as conn:  # an empty answer that an older version did cache
        conn.execute(
            "UPDATE api_cache SET response = %s WHERE response->>'content' = %s",
            (client.Jsonb({"content": '{"claims":[]}'}), '{"claims":["found"]}'),
        )
    replies.append('{"claims":["again"]}')
    assert ask() == ["again"]


@pytest.fixture
def clock(monkeypatch):
    """A clock that only `sleep` moves. Returns the list of waits."""
    waits = []

    class Clock:
        @staticmethod
        def now(tz):
            return datetime.fromtimestamp(1_800_000_000 + sum(waits), tz)

    monkeypatch.setattr(client, "datetime", Clock)
    monkeypatch.setattr(client, "sleep", waits.append)
    return waits


REAL_POST = client._post


@pytest.fixture
def http_provider(llm_job, monkeypatch):
    """A fake HTTP layer below the real `_post`. Sends `replies` in order, the last one again."""
    replies, seen = [], []

    class Opener:
        def open(self, request, timeout):
            reply = replies[min(len(seen), len(replies) - 1)]
            if isinstance(reply, Exception):
                seen.append("error")
                raise reply
            status, headers, body = reply
            seen.append(status)
            if status == 200:
                return BytesIO(json.dumps(body).encode())
            message = Message()
            for name, value in headers.items():
                message[name] = value
            raise HTTPError(request.full_url, status, "fixture", message, BytesIO())

    _, _, providers, _ = llm_job
    providers.pop()
    providers[0].base_url = "https://provider.invalid"
    monkeypatch.setattr(client, "_post", REAL_POST)
    monkeypatch.setattr(client, "build_opener", lambda *_: Opener())
    return replies, seen


OK = (200, {}, _reply())


def _requests(store, job):
    with store.connect() as conn:
        return conn.execute("SELECT llm_requests FROM jobs WHERE id = %s", (job,)).fetchone()[
            "llm_requests"
        ]


def _outcomes(store, job):
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT message FROM job_events WHERE job_id = %s AND message LIKE 'LLM request to%%' "
            "ORDER BY id", (job,),
        ).fetchall()
    return [row["message"].split(": ", 1)[1].rsplit(" (", 1)[0] for row in rows]


def test_429_follows_retry_after_and_does_not_use_the_job_budget(llm_job, http_provider, clock):
    store, job, _, budget = llm_job
    replies, seen = http_provider
    budget.max_requests_per_job = 1
    date = {"Retry-After": "Tue, 22 Dec 2026 12:00:00 GMT"}
    replies += [(429, {"Retry-After": "7.5"}, {}), (429, date, {}), OK]
    assert _complete(store, job).count == 2
    assert seen == [429, 429, 200] and clock == [7.5, 8]  # a date falls back to the backoff
    assert _requests(store, job) == 1
    assert _outcomes(store, job) == ["429, retry in 7.5 s", "429, retry in 8 s", "success"]


@pytest.mark.parametrize("retry_after, retries", [
    ("1", 10),  # the number of retries is the limit
    ("50", 2),  # the time is the limit
    ("3600", 0),  # a daily limit of the provider: no wait at all
])
def test_the_caps_stop_endless_429_retries(llm_job, http_provider, clock, retry_after, retries):
    store, job, _, _ = llm_job
    replies, seen = http_provider
    replies.append((429, {"Retry-After": retry_after}, {}))
    for number in range(4):  # the caps are for the job, not for one call
        with pytest.raises(client.LLMError) as failure:
            _complete(store, job, number)
        assert failure.value.reason == "ai_busy"
    assert len(clock) == retries and len(seen) == retries + 4
    assert _requests(store, job) == 0


def test_tokens_per_minute_pacing_waits_without_using_the_backoff(llm_job, http_provider, clock):
    store, job, providers, _ = llm_job
    replies, seen = http_provider
    providers[0].tpm = 1_000  # one request is estimated at about 600 tokens and really uses 9
    with store.connect() as conn:
        client._reserve(conn, providers[0], 1, 900)
    replies += [(429, {}, {}), OK]
    assert _complete(store, job).count == 2
    assert clock == [60, 4]  # our own pacing first, then the first backoff wait
    assert _complete(store, job, "next").count == 2  # paced by the 9 tokens, not the estimate
    assert clock == [60, 4] and seen == [429, 200, 200]


def test_every_outcome_is_logged_without_prompt_or_answer(llm_job, http_provider, clock):
    store, job, _, _ = llm_job
    replies, _ = http_provider
    cut_off = _reply('{"count":')
    cut_off["choices"][0]["finish_reason"] = "length"
    replies += [(200, {}, cut_off), (200, {}, _reply("secret")), (200, {}, _reply('{"count":"x"}'))]
    with pytest.raises(client.LLMError, match=r"invalid JSON \(tries: 3\)"):
        _complete(store, job)
    replies.append((200, {}, _reply("")))
    replies += [OK, URLError(TimeoutError())]
    assert _complete(store, job).count == 2
    with pytest.raises(client.LLMError, match="no answer in time"):
        _complete(store, job, "slow")
    assert _outcomes(store, job) == [
        "invalid JSON, cut off at the output limit", "invalid JSON, not JSON",
        "invalid JSON, does not match the schema", "invalid JSON, empty answer",
        "success", "timeout",
    ]
    with store.connect() as conn:
        log = str(conn.execute(
            "SELECT message FROM job_events WHERE job_id = %s", (job,)
        ).fetchall())
    assert "secret" not in log and "Fixture" not in log


def test_failed_requests_give_their_tokens_back(llm_job, http_provider, clock):
    store, job, providers, budget = llm_job
    replies, seen = http_provider
    budget.max_tokens_per_job = 2_000  # room for one reservation at a time
    replies.append(URLError(TimeoutError()))
    for number in range(4):
        with pytest.raises(client.LLMError, match="no answer in time"):
            _complete(store, job, number)
    replies[:] = [(503, {}, {})]
    with pytest.raises(client.LLMError, match="HTTP 503"):
        _complete(store, job)
    replies[:] = [OK]
    assert _complete(store, job).count == 2  # the timeouts did not starve this one
    assert len(seen) == 6
    with store.connect() as conn:
        used = conn.execute(
            "SELECT llm_requests, tokens_in, tokens_out FROM jobs WHERE id = %s", (job,)
        ).fetchone()
        day = client._read(conn, client._day_key(providers[0], client.datetime.now(UTC)))
    assert used == {"llm_requests": 6, "tokens_in": 5, "tokens_out": 4}  # total_tokens is 9
    assert day == {"requests": 6, "tokens": 9}


def test_an_answer_without_usage_counts_a_likely_estimate(llm_job, monkeypatch):
    store, job, _, _ = llm_job
    reply = _reply('{"count": 2}')
    del reply["usage"]
    monkeypatch.setattr(client, "_post", lambda *_: reply)
    assert _complete(store, job).count == 2
    with store.connect() as conn:
        used = conn.execute(
            "SELECT tokens_in, tokens_out FROM jobs WHERE id = %s", (job,)
        ).fetchone()
    assert 0 < used["tokens_in"] < 200 and used["tokens_out"] == 4  # 12 bytes


@pytest.mark.parametrize("mode, expected", [
    ("json_schema", {"type": "json_schema",
                     "json_schema": {"name": "Answer", "schema": Answer.model_json_schema()}}),
    ("json_object", {"type": "json_object"}),
    (None, None),  # off, the default
])
def test_json_mode_is_sent_only_by_a_provider_that_has_it_on(llm_job, monkeypatch, mode, expected):
    store, job, providers, _ = llm_job
    providers[0].base_url, providers[0].json_mode = "https://provider.invalid", mode
    sent = []

    class Opener:
        def open(self, request, timeout):
            sent.append(json.loads(request.data))
            return BytesIO(json.dumps(_reply()).encode())

    monkeypatch.setattr(client, "_post", REAL_POST)
    monkeypatch.setattr(client, "build_opener", lambda *_: Opener())
    assert _complete(store, job).count == 2
    assert [body.get("response_format") for body in sent] == [expected]


def test_json_mode_comes_from_the_settings_and_a_wrong_value_is_refused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for value, expected in (("json_schema", "json_schema"), ("", None)):
        monkeypatch.setenv("LLM_2_JSON_MODE", value)
        assert client.Provider(_env_prefix="LLM_2_").json_mode == expected
    monkeypatch.setenv("LLM_2_JSON_MODE", "yes")
    with pytest.raises(client.LLMError, match=r"The LLM_2_\* settings are invalid"):
        list(client._providers())

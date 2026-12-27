"""Free-tier chat completions with validated JSON and durable usage budgets."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from http.client import HTTPException
from time import sleep
from typing import Literal
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from psycopg.types.json import Jsonb
from pydantic import Field, PositiveInt, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMError(RuntimeError):
    """The client could not produce a schema-valid response within its limits.

    `reason` is set when a limit is the cause: every provider reached our daily limit, a provider
    is busy for the moment, or the job used up its budget.
    """

    def __init__(
        self,
        message: str,
        reason: Literal["ai_daily_limit", "ai_busy", "job_budget"] | None = None,
    ):
        super().__init__(message)
        self.reason = reason


class Provider(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")
    name: str = ""
    base_url: str = ""
    api_key: SecretStr = SecretStr("")
    model: str = ""
    rpm: PositiveInt | None = None
    daily_requests: PositiveInt | None = None
    daily_tokens: PositiveInt | None = None


class JobBudget(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="LLM_", extra="ignore")
    max_requests_per_job: int = Field(default=15, ge=1, le=15)
    max_tokens_per_job: PositiveInt = 60_000


def _providers():
    for slot in (1, 2, 3):
        provider = Provider(_env_prefix=f"LLM_{slot}_")
        if not all(
            part.strip()
            for part in (provider.base_url, provider.model, provider.api_key.get_secret_value())
        ):
            continue
        url = urlsplit(provider.base_url)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
        ):
            raise LLMError(f"LLM_{slot}_BASE_URL must be an HTTPS API base URL")
        if slot == 2 and not provider.model.endswith(":free"):
            raise LLMError("LLM_2_MODEL must end in :free")
        provider.name = provider.name.strip() or url.hostname
        yield provider


class _HTTPFailure(Exception):
    def __init__(self, status):
        self.status = status


class _DailyLimit(Exception):
    """Our own limit for this UTC day. Waiting a few seconds does not help."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _post(provider, messages, max_output):
    request = Request(
        provider.base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(
            {
                "model": provider.model,
                "messages": messages,
                "max_tokens": max_output,
            }
        ).encode(),
        headers={
            "Authorization": f"Bearer {provider.api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "User-Agent": "llm-client/1.0",  # Groq's firewall blocks the urllib default with 403
        },
    )
    try:
        with build_opener(_NoRedirect()).open(request, timeout=20) as response:
            raw = response.read(1_048_577)
    except HTTPError as exc:
        exc.close()
        raise _HTTPFailure(exc.code) from None
    except (HTTPException, OSError):
        raise _HTTPFailure(0) from None
    try:
        payload = json.loads(raw) if len(raw) <= 1_048_576 else None
    except (ValueError, RecursionError):
        payload = None
    return payload if isinstance(payload, dict) else {}


# Job events that name the model of every valid answer; the report's Methods reads them.
ANSWER_EVENT = "LLM answer from: "
CACHED_EVENT = "LLM answer from cache: "
NOT_RECORDED = "model not recorded"


def _lock(conn, key, *, transaction=False):
    sql = "SELECT pg_advisory_xact_lock" if transaction else "SELECT pg_advisory_lock"
    conn.execute(sql + "(hashtextextended(%s, 0))", (key,))


def _read(conn, key):
    row = conn.execute("SELECT response FROM api_cache WHERE key = %s", (key,)).fetchone()
    return row["response"] if row else None


def _write(conn, key, value):
    conn.execute(
        "INSERT INTO api_cache (key, response) VALUES (%s, %s) "
        "ON CONFLICT (key) DO UPDATE SET response = EXCLUDED.response",
        (key, Jsonb(value)),
    )


def _day_key(provider, now):
    return f"llm:provider:{provider.name}:{now.date()}"


def daily_usage(conn):
    """Today's (UTC) used requests and tokens plus the daily limits, per configured provider."""
    now = datetime.now(UTC)
    usage = []
    for provider in _providers():
        counts = _read(conn, _day_key(provider, now)) or {"requests": 0, "tokens": 0}
        usage.append(
            {
                "provider": provider.name,
                **counts,
                "daily_requests": provider.daily_requests,
                "daily_tokens": provider.daily_tokens,
            }
        )
    return usage


def _reserve(conn, provider, tokens):
    """Count the request before it is sent. None if it is too early for the provider's rpm."""
    key = f"llm:provider:{provider.name}"
    with conn.transaction():
        _lock(conn, key, transaction=True)
        now = datetime.now(UTC)
        day = _day_key(provider, now)
        counts = _read(conn, day) or {"requests": 0, "tokens": 0}
        if (provider.daily_requests and counts["requests"] >= provider.daily_requests) or (
            provider.daily_tokens and counts["tokens"] + tokens > provider.daily_tokens
        ):
            raise _DailyLimit
        previous = _read(conn, key)
        if (
            provider.rpm
            and previous is not None
            and now.timestamp() - previous < 60 / provider.rpm
        ):
            return None
        counts["requests"] += 1
        counts["tokens"] += tokens
        _write(conn, day, counts)
        _write(conn, key, now.timestamp())
        return day


def _settle(conn, store, job_id, provider, day, reserved, actual):
    delta_in, delta_out = actual[0] - reserved[0], actual[1] - reserved[1]
    with conn.transaction():
        _lock(conn, f"llm:provider:{provider.name}", transaction=True)
        counts = _read(conn, day)
        counts["tokens"] += delta_in + delta_out
        _write(conn, day, counts)
    store.add_usage(job_id, tokens_in=delta_in, tokens_out=delta_out)


def _answer(reply):
    try:
        return reply["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        return ""


def _complete(store, job_id, schema, system, prompt, max_output, keep):
    instruction = f"{system}\nReturn JSON matching this schema:\n"
    instruction += json.dumps(schema.model_json_schema(), sort_keys=True)
    messages = [{"role": "system", "content": instruction}, {"role": "user", "content": prompt}]
    digest = hashlib.sha256(json.dumps([messages, max_output], sort_keys=True).encode()).hexdigest()
    key = f"llm:answer:{digest}"
    with store.connect() as conn:
        _lock(conn, key)
        cached = _read(conn, key)
        # Entries written before the model was stored are only the answer text.
        entry = {"content": cached} if isinstance(cached, str) else cached
        if isinstance(entry, dict):
            try:
                value = schema.model_validate_json(entry.get("content") or "", strict=True)
            except ValidationError:
                pass
            else:
                model = entry.get("model")
                named = isinstance(model, str) and model
                store.add_event(job_id, None, CACHED_EVENT + (model if named else NOT_RECORDED))
                return value
        _lock(conn, f"llm:job:{job_id}")
        return _run_chain(conn, store, job_id, schema, messages, max_output, key, keep)


def _run_chain(conn, store, job_id, schema, messages, max_output, key, keep):
    budget = JobBudget()
    keep_requests, keep_tokens = keep
    invalid = 0
    failures, reasons = [], set()
    for provider in _providers():
        delays = iter((1, 2, 4, 8))
        while True:
            used = conn.execute(
                "SELECT llm_requests, tokens_in + tokens_out AS tokens FROM jobs WHERE id = %s",
                (job_id,),
            ).fetchone()
            prompt_tokens = 32 + sum(len(item["content"].encode()) for item in messages)
            reserved = prompt_tokens, max_output
            if used is None:
                raise LLMError("Job not found")
            if (
                used["llm_requests"] + keep_requests >= budget.max_requests_per_job
                or used["tokens"] + sum(reserved) + keep_tokens > budget.max_tokens_per_job
            ):
                raise LLMError("Job LLM budget exhausted", "job_budget")
            status = 429
            try:
                day = _reserve(conn, provider, sum(reserved))
            except _DailyLimit:
                day, status = None, "daily"
            if day:
                store.add_usage(job_id, requests=1, tokens_in=prompt_tokens, tokens_out=max_output)
                store.add_event(
                    job_id, None, f"LLM provider used: {provider.name} ({provider.model})"
                )
                try:
                    reply = _post(provider, messages, max_output)
                except _HTTPFailure as exc:
                    status = exc.status
                    if status in (402, 429):
                        _settle(conn, store, job_id, provider, day, reserved, (0, 0))
                else:
                    usage = reply.get("usage")
                    if isinstance(usage, dict):
                        actual = usage.get("prompt_tokens"), usage.get("completion_tokens")
                        if all(isinstance(n, int) and n >= 0 for n in actual):
                            total = usage.get("total_tokens")
                            if isinstance(total, int) and total > sum(actual):
                                actual = actual[0], total - actual[0]
                            _settle(conn, store, job_id, provider, day, reserved, actual)
                    content = _answer(reply)
                    try:
                        value = schema.model_validate_json(content, strict=True)
                    except ValidationError:
                        invalid += 1
                        if invalid == 3:
                            raise LLMError(
                                "Provider returned invalid JSON after two retries"
                            ) from None
                        if invalid == 1:
                            messages[0]["content"] += (
                                "\nReturn only a JSON value matching the schema."
                            )
                        continue
                    model = f"{provider.name} ({provider.model})"
                    _write(conn, key, {"content": content, "model": model})
                    # The report's Methods names only providers that gave a valid answer.
                    store.add_event(job_id, None, ANSWER_EVENT + model)
                    return value
            if status == 429:
                delay = next(delays, None)
                if delay is not None:
                    sleep(delay)
                    continue
            detail = {
                0: "connection failed",
                402: "HTTP 402: free credits unavailable",
                429: "HTTP 429 or too many requests per minute",
                "daily": "our daily limit is reached",
            }.get(status, f"HTTP {status}")
            reasons.add({429: "ai_busy", "daily": "ai_daily_limit"}.get(status))
            failures.append(f"{provider.name}: {detail}")
            store.add_event(
                job_id, None, f"LLM provider unavailable: {failures[-1]}", level="warning"
            )
            break
    if not failures:
        raise LLMError("No free LLM providers are configured")
    # A busy provider can answer in a minute, so "tomorrow" is only true if none is just busy.
    if "ai_busy" in reasons:
        reason = "ai_busy"
    else:
        reason = "ai_daily_limit" if reasons == {"ai_daily_limit"} else None
    raise LLMError("; ".join(failures), reason)


async def complete_json(
    store, job_id, schema, *, system, prompt, max_output_tokens=512, keep_requests=0, keep_tokens=0
):
    """Return a Pydantic model validated against the supplied schema.

    `keep_requests` and `keep_tokens` are the part of the job budget this call must leave unused,
    so that optional work cannot starve the calls that follow. A cached answer ignores them.
    """
    if max_output_tokens < 1:
        raise ValueError("max_output_tokens must be positive")
    keep = keep_requests, keep_tokens
    return await asyncio.to_thread(
        _complete, store, job_id, schema, system, prompt, max_output_tokens, keep
    )

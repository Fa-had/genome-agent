"""Free-tier chat completions with validated JSON and durable usage budgets.

A 429 does not count toward the job's request budget (15 by default), because the provider did no
work. It has its own caps instead: one job gets at most MAX_RATE_LIMIT_RETRIES retries after a 429
and waits at most MAX_RATE_LIMIT_WAIT seconds for them. After that a 429 means the next provider.

The chat has its own budget (ChatBudget) and never touches the pipeline's: other counters, other 429
caps and no change to the jobs row.
"""

import asyncio
import hashlib
import json
import math
from datetime import UTC, datetime
from functools import partial
from http.client import HTTPException
from time import monotonic, sleep
from typing import Any, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from psycopg.types.json import Jsonb
from pydantic import Field, PositiveInt, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict, SettingsError

MAX_RATE_LIMIT_RETRIES = 10  # per job, over all calls and providers
MAX_RATE_LIMIT_WAIT = 120  # seconds per job
BACKOFF = (4, 8, 16, 32)  # after a 429 without Retry-After: 60 s, so a per-minute window has passed
BYTES_PER_TOKEN = 3  # English text has about 4; 3 leaves a margin
CANCEL_CHECK_SECONDS = 5  # how often a waiting pipeline run looks if its job was cancelled
MAX_PACING_WAIT = 120  # seconds one call waits for our own limits per minute, for each provider
# Per job. A provider with this many errors, timeouts or cut-off answers is only the last resort.
MAX_FAILURES = 2


class LLMError(RuntimeError):
    """The client could not produce a schema-valid response within its limits.

    `reason` is set when a limit is the cause: every provider reached our daily limit, a provider
    is busy for the moment, or the job used up its budget (for a chat question: its chat budget).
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
    tpm: PositiveInt = 8_000  # tokens per minute; Groq's free limit for gpt-oss-20b
    daily_requests: PositiveInt | None = None
    daily_tokens: PositiveInt | None = None
    # Extra JSON fields of the request that limit the model's reasoning. Reasoning uses up the output
    # limit, and every provider has its own format for it, see .env.example.
    reasoning: dict[str, Any] = {}
    # Ask the provider itself for JSON. Off by default: not every model supports it.
    json_mode: Literal["json_schema", "json_object"] | None = None


class JobBudget(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="LLM_", extra="ignore")
    max_requests_per_job: int = Field(default=15, ge=1, le=15)
    max_tokens_per_job: PositiveInt = 60_000
    explain_output_tokens: PositiveInt = 1_500  # output limit of one explain answer
    switch_after_seconds: PositiveInt = 60  # for a longer wait the next provider is asked first


class ChatBudget(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="LLM_CHAT_", extra="ignore")
    max_answers_per_question: PositiveInt = 2  # answers of the AI, also invalid ones, but no empty replies
    max_requests_per_job_per_day: PositiveInt = 30  # UTC day


class ChatUsage:
    """What one chat question has used. Give the same object to every call for that question."""

    def __init__(self):
        self.budget = ChatBudget()
        self.requests = 0  # requests that providers accepted, so no 429s
        self.answers = 0  # answers received, valid or not, but no cached or empty ones

    def may_ask_again(self):
        return self.answers < self.budget.max_answers_per_question


def _providers():
    for slot in (1, 2, 3):
        try:
            provider = Provider(_env_prefix=f"LLM_{slot}_")
        except (SettingsError, ValidationError):  # the details could hold the key
            raise LLMError(f"The LLM_{slot}_* settings are invalid") from None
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
    def __init__(self, status, retry_after=None):
        self.status = status
        self.retry_after = retry_after


class _TooEarly(Exception):
    """Our own limit per minute. The request fits after `seconds`."""

    def __init__(self, seconds):
        self.seconds = seconds


class _DailyLimit(Exception):
    """Our own limit for this UTC day. Waiting a few seconds does not help."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _response_format(provider, schema):
    """The request field for the provider's JSON mode, if it is on. We still validate every answer."""
    if schema is None or provider.json_mode is None:
        return {}
    form = {"type": provider.json_mode}
    if provider.json_mode == "json_schema":
        form["json_schema"] = {"name": schema.__name__, "schema": schema.model_json_schema()}
    return {"response_format": form}


def _post(provider, messages, max_output, schema=None):
    request = Request(
        provider.base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(
            {
                **provider.reasoning,
                **_response_format(provider, schema),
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
        header = (exc.headers.get("Retry-After") if exc.headers else None) or ""
        exc.close()
        # The header can also be a date. Then the normal backoff is used.
        seconds = float(header) if header.replace(".", "", 1).isdecimal() else None
        raise _HTTPFailure(exc.code, seconds) from None
    except (HTTPException, OSError) as exc:
        cause = exc.reason if isinstance(exc, URLError) else exc
        raise _HTTPFailure("timeout" if isinstance(cause, TimeoutError) else 0) from None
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


def _pacing_wait(provider, recent, now, tokens):
    """Seconds until a request of `tokens` fits. `recent` is [time, tokens] of the last minute."""
    wait = recent[-1][0] + 60 / provider.rpm - now if provider.rpm and recent else 0
    # A request above the whole limit is sent alone; the provider decides about it.
    room = provider.tpm - min(tokens, provider.tpm)
    used = sum(spent for _, spent in recent)
    for at, spent in recent:
        if used <= room:
            break
        used -= spent
        wait = max(wait, at + 60 - now)
    return wait


def _reserve(conn, provider, tokens, likely_tokens=0):
    """Count the request before it is sent. Returns the day key and the time, for _settle.

    `tokens` is the safe upper limit for the daily count, `likely_tokens` the estimate for pacing.
    """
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
        at = now.timestamp()
        recent = [item for item in _read(conn, f"{key}:recent") or [] if at - item[0] < 60]
        if (wait := _pacing_wait(provider, recent, at, likely_tokens)) > 0:
            raise _TooEarly(wait)
        counts["requests"] += 1
        counts["tokens"] += tokens
        _write(conn, day, counts)
        _write(conn, f"{key}:recent", [*recent, [at, likely_tokens]])
        return day, at


def _settle(conn, add_usage, provider, slot, reserved, actual, requests=0):
    """Replace the reserved tokens by the actual ones. `requests=-1` gives the job one back."""
    day, sent_at = slot
    key = f"llm:provider:{provider.name}"
    delta_in, delta_out = actual[0] - reserved[0], actual[1] - reserved[1]
    with conn.transaction():
        _lock(conn, key, transaction=True)
        counts = _read(conn, day)
        counts["tokens"] += delta_in + delta_out
        _write(conn, day, counts)
        recent = _read(conn, f"{key}:recent") or []
        _write(
            conn, f"{key}:recent",
            [[at, sum(actual) if at == sent_at else tokens] for at, tokens in recent],
        )
    add_usage(requests=requests, tokens_in=delta_in, tokens_out=delta_out)


def _add_chat_usage(conn, scope, chat, requests=0, tokens_in=0, tokens_out=0):
    """Count for the question and for the job's day; the caller holds the lock of the scope."""
    chat.requests += requests
    counts = _read(conn, scope) or {"requests": 0, "tokens": 0}
    counts["requests"] += requests
    counts["tokens"] += tokens_in + tokens_out
    _write(conn, scope, counts)


def _allow_retry(conn, scope, delay):
    """Count one retry after a 429. False if none is left; the caller holds the lock of the scope."""
    key = f"{scope}:rate_limits"
    retries, waited = _read(conn, key) or (0, 0)
    if retries >= MAX_RATE_LIMIT_RETRIES or waited + delay > MAX_RATE_LIMIT_WAIT:
        return False
    _write(conn, key, [retries + 1, waited + delay])
    return True


def _real_usage(reply, reserved, content):
    """(input, output) tokens as the provider counted them. Without numbers, a likely estimate."""
    usage = reply.get("usage")
    if isinstance(usage, dict):
        actual = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if all(isinstance(n, int) and n >= 0 for n in actual):
            total = usage.get("total_tokens")
            if isinstance(total, int) and total > sum(actual):  # hidden reasoning tokens
                return actual[0], total - actual[0]
            return actual
    return reserved[0] // BYTES_PER_TOKEN, len(content.encode()) // BYTES_PER_TOKEN


def _answer(reply):
    try:
        return reply["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        return ""


CUT_OFF = "cut off at the output limit"


def _why_invalid(reply, content, error):
    """The reason for the log. Never the answer itself: it is unverified AI text."""
    try:
        cut_off = reply["choices"][0]["finish_reason"] == "length"
    except (KeyError, IndexError, TypeError):
        cut_off = False
    if cut_off:
        return CUT_OFF
    if not content:
        return "empty answer"
    not_json = error.errors()[0]["type"] == "json_invalid"
    return "not JSON" if not_json else "does not match the schema"


def _is_empty(value):
    """An answer like {"claims": []}. It is not cached, so the next run can get a better one."""
    return all(field == [] for field in value.model_dump().values())


def build_request(schema, system, prompt, max_output):
    """The messages for the provider, and the api_cache key of their answer."""
    instruction = f"{system}\nReturn JSON matching this schema:\n"
    instruction += json.dumps(schema.model_json_schema(), sort_keys=True)
    messages = [{"role": "system", "content": instruction}, {"role": "user", "content": prompt}]
    digest = hashlib.sha256(json.dumps([messages, max_output], sort_keys=True).encode()).hexdigest()
    return messages, f"llm:answer:{digest}"


def _complete(
    store, job_id, schema, system, prompt, max_output, keep, json_retries, cache_empty, max_wait, chat
):
    messages, key = build_request(schema, system, prompt, max_output)
    with store.connect() as conn:
        _lock(conn, key)
        cached = _read(conn, key)
        # Entries written before the model was stored are only the answer text.
        entry = {"content": cached} if isinstance(cached, str) else cached
        if isinstance(entry, dict):
            try:
                value = schema.model_validate_json(entry.get("content") or "", strict=True)
            except ValidationError:
                value = None
            if value is not None and (cache_empty or not _is_empty(value)):
                model = entry.get("model")
                named = isinstance(model, str) and model
                store.add_event(job_id, None, CACHED_EVENT + (model if named else NOT_RECORDED))
                return value
        # Everything that is counted for this job lives under this key: the pipeline and each day of
        # the chat are apart.
        scope = f"llm:chat:{job_id}:{datetime.now(UTC).date()}" if chat else f"llm:job:{job_id}"
        _lock(conn, scope)
        return _run_chain(
            conn, store, job_id, schema, messages, max_output, key, keep, json_retries, cache_empty,
            max_wait, scope, chat,
        )


def _wait(store, job_id, seconds):
    """Sleep. A pipeline run checks its job meanwhile, so a cancel frees the worker soon (JobLost)."""
    while store.run_id and seconds > CANCEL_CHECK_SECONDS:
        sleep(CANCEL_CHECK_SECONDS)
        seconds -= CANCEL_CHECK_SECONDS
        store.check_owned(job_id)
    sleep(seconds)


def _run_chain(
    conn, store, job_id, schema, messages, max_output, key, keep, json_retries, cache_empty, max_wait,
    scope, chat,
):
    """Ask the providers in order until one gives a valid answer.

    A provider that would make us wait longer than `switch_after_seconds` goes to the end of the queue. We
    only wait for it there, when no other provider has answered.
    """
    budget = JobBudget()
    if chat:
        add_usage = partial(_add_chat_usage, conn, scope, chat)
    else:
        add_usage = partial(store.add_usage, job_id)
    failed_key = f"{scope}:failed"
    failed = _read(conn, failed_key) or {}
    providers = list(_providers())
    healthy = [p for p in providers if failed.get(p.name, 0) < MAX_FAILURES]
    # (provider, may switch): with nobody else to ask, waiting is the only choice.
    queue = [(p, len(healthy) > 1) for p in healthy]
    queue += [(p, False) for p in providers if p not in healthy]

    def count_failure(name):
        failed[name] = failed.get(name, 0) + 1
        _write(conn, failed_key, failed)

    keep_requests = keep_tokens = 0  # the first request may use the budget, see complete_json
    invalid = waited = 0
    switch_after = min(budget.switch_after_seconds, max_wait)
    failures, reasons = [], set()
    for position, (provider, may_switch) in enumerate(queue):
        model = f"{provider.name} ({provider.model})"
        delays, paced = iter(BACKOFF), 0
        may_switch = may_switch and any(p is not provider for p, _ in queue[position + 1:])

        def fall_back(why, *, model=model, position=position):
            if position + 1 < len(queue):
                message = f"LLM request to {model}: fallback to {queue[position + 1][0].name}, {why}"
                store.add_event(job_id, None, message, "warning")

        while True:
            used = conn.execute(
                "SELECT llm_requests, tokens_in + tokens_out AS tokens FROM jobs WHERE id = %s",
                (job_id,),
            ).fetchone()
            prompt_tokens = 32 + sum(len(item["content"].encode()) for item in messages)
            reserved = prompt_tokens, max_output
            if used is None:
                raise LLMError("Job not found")
            if chat:
                today = (_read(conn, scope) or {"requests": 0})["requests"]
                if today >= chat.budget.max_requests_per_job_per_day:
                    raise LLMError("Chat LLM budget of this job exhausted", "job_budget")
            elif (
                used["llm_requests"] + keep_requests >= budget.max_requests_per_job
                or used["tokens"] + sum(reserved) + keep_tokens > budget.max_tokens_per_job
            ):
                raise LLMError("Job LLM budget exhausted", "job_budget")
            try:
                likely = prompt_tokens // BYTES_PER_TOKEN + max_output
                slot = _reserve(conn, provider, sum(reserved), likely)
            except _DailyLimit:
                status = "daily"
                fall_back("daily limit")
            except _TooEarly as exc:
                if may_switch and exc.seconds > switch_after:
                    queue.append((provider, False))
                    fall_back(f"it would wait {exc.seconds:.0f} s")
                    break
                paced += exc.seconds
                if paced <= MAX_PACING_WAIT and waited + exc.seconds <= max_wait:
                    waited += exc.seconds
                    _wait(store, job_id, exc.seconds)
                    continue
                status = "paced"
            else:
                try:
                    add_usage(requests=1, tokens_in=prompt_tokens, tokens_out=max_output)
                except Exception:  # job cancelled: not sent, so give the provider its tokens back
                    _settle(conn, lambda **_: None, provider, slot, reserved, (0, 0))
                    raise
                started = monotonic()

                def log(outcome, level="warning", *, model=model, started=started):
                    took = f"{monotonic() - started:.1f} s"
                    store.add_event(
                        job_id, None, f"LLM request to {model}: {outcome} ({took})", level
                    )

                try:
                    reply = _post(provider, messages, max_output, schema)
                except _HTTPFailure as exc:
                    status = exc.status
                    if status != 429:
                        keep_requests, keep_tokens = keep
                    # No answer means no known usage: a timeout must not starve later variants.
                    refund = -1 if status == 429 else 0
                    _settle(conn, add_usage, provider, slot, reserved, (0, 0), refund)
                    if status != 429:
                        log({0: "connection failed"}.get(status, str(status)))
                        count_failure(provider.name)
                    else:
                        delay = next(delays, None)
                        if delay is not None and exc.retry_after is not None:
                            delay = exc.retry_after
                        if may_switch and delay is not None and delay > switch_after:
                            log("429")
                            queue.append((provider, False))
                            fall_back(f"it would wait {delay:.0f} s")
                            break
                        if (
                            delay is not None
                            and waited + delay <= max_wait
                            and _allow_retry(conn, scope, delay)
                        ):
                            waited += delay
                            log(f"429, retry in {delay:g} s")
                            _wait(store, job_id, delay)
                            continue
                        log("429, no retry")
                else:
                    keep_requests, keep_tokens = keep
                    content = _answer(reply)
                    if chat and content.strip():  # an empty reply only counts as a request
                        chat.answers += 1
                    actual = _real_usage(reply, reserved, content)
                    _settle(conn, add_usage, provider, slot, reserved, actual)
                    try:
                        value = schema.model_validate_json(content, strict=True)
                    except ValidationError as exc:
                        why = _why_invalid(reply, content, exc)
                        log(f"invalid JSON, {why}")
                        if why == CUT_OFF:
                            count_failure(provider.name)
                        invalid += 1
                        if invalid > json_retries or (chat and not chat.may_ask_again()):
                            raise LLMError(
                                f"Provider returned invalid JSON (tries: {invalid})"
                            ) from None
                        if invalid == 1:
                            messages[0]["content"] += (
                                "\nReturn only a JSON value matching the schema."
                            )
                        continue
                    log("success", "info")
                    if cache_empty or not _is_empty(value):
                        _write(conn, key, {"content": content, "model": model})
                    # The report's Methods names only providers that gave a valid answer.
                    store.add_event(job_id, None, ANSWER_EVENT + model)
                    return value
            detail = {
                0: "connection failed",
                402: "HTTP 402: free credits unavailable",
                429: "HTTP 429, too many requests or tokens",
                "timeout": "no answer in time",
                "paced": "our limit per minute is reached",
                "daily": "our daily limit is reached",
            }.get(status, f"HTTP {status}")
            reasons.add({429: "ai_busy", "paced": "ai_busy", "daily": "ai_daily_limit"}.get(status))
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
    store, job_id, schema, *, system, prompt, max_output_tokens=512, keep_requests=0, keep_tokens=0,
    json_retries=2, cache_empty=False, max_wait=math.inf, chat=None,
):
    """Return a Pydantic model validated against the supplied schema.

    `keep_requests` and `keep_tokens` are the part of the job budget that this call must leave
    unused after its first request, so that its retries cannot starve the calls that follow.
    `json_retries` is how often it may ask again after invalid JSON. Empty answers are
    cached only with `cache_empty`, for a prompt to which "nothing" is a complete answer.
    `max_wait` is how many seconds the call may wait in total, for a caller with a user behind it.
    With `chat`, the ChatUsage of a question, the call uses the chat budget instead of the pipeline's.
    """
    if max_output_tokens < 1:
        raise ValueError("max_output_tokens must be positive")
    keep = keep_requests, keep_tokens
    return await asyncio.to_thread(
        _complete, store, job_id, schema, system, prompt, max_output_tokens, keep,
        json_retries, cache_empty, max_wait, chat,
    )

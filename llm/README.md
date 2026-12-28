# llm/

One OpenAI-compatible client over an ordered chain of free providers. Configure Groq, OpenRouter
`:free`, and an optional third free provider through `.env` (`LLM_1_*`, `LLM_2_*`, `LLM_3_*`).
Use API credentials and models on a free tier. A slot is skipped if its URL, key, or model is empty.

Must have:

- per-provider rate limiter (requests/min and tokens/min) and daily counters (requests and tokens, UTC day)
- on 429 wait for `Retry-After`, or 4, 8, 16, 32 s without it, and automatic fallback to the next provider; clear handling of 402
- if a provider would make us wait more than 60 s (`LLM_SWITCH_AFTER_SECONDS`), the next one is asked first (logged as "fallback")
- `LLM_n_REASONING`: extra JSON fields that limit reasoning, in the provider's own format
- `LLM_n_JSON_MODE`: `json_schema` or `json_object` asks the provider itself for JSON; empty means off
- after 2 errors, timeouts or cut-off answers in a job, a provider is only the last resort
- response cache by prompt hash (`api_cache`): a repeat run uses 0 new requests
- JSON-schema validation, max 2 retries
- per-job usage: llm_requests, tokens_in, tokens_out, provider (no dollar cost)
- a separate chat budget (`chat=ChatUsage()`): max 2 AI answers per question and 30 requests per job per UTC day (`LLM_CHAT_*`), counted in `api_cache`, never in the job's usage
- keep evidence small: free tiers can cap context at ~8K tokens

Pipeline steps call `await complete_json(store, job_id, Answer, system=..., prompt=...)` from
`llm.client`, where `Answer` is the Pydantic model for the response. Include the evidence in the
prompt and send any resulting claims through the citation verifier before reporting them.

The client shares response caching, provider quotas, and pacing across workers through Postgres.
It reserves a conservative token allowance before a request. After the request it counts the
provider's real usage instead, and nothing after an error or timeout. Failed requests count toward the budgets, except a 429: it does not use the
job's request budget, but one job gets at most 10 retries and 120 s of waiting after 429s. A job
event records the provider, model, outcome and time of every request, never the prompt or answer.

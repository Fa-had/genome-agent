# llm/

One OpenAI-compatible client over an ordered chain of free providers. Configure Groq, OpenRouter
`:free`, and an optional third free provider through `.env` (`LLM_1_*`, `LLM_2_*`, `LLM_3_*`).
Use API credentials and models on a free tier. A slot is skipped if its URL, key, or model is empty.

Must have:

- per-provider rate limiter (requests/min) and daily counters (requests and tokens, UTC day)
- exponential backoff on 429 and automatic fallback to the next provider; clear handling of 402
- response cache by prompt hash (`api_cache`): a repeat run uses 0 new requests
- JSON-schema validation, max 2 retries
- per-job usage: llm_requests, tokens_in, tokens_out, provider (no dollar cost)
- keep evidence small: free tiers can cap context at ~8K tokens

Pipeline steps call `await complete_json(store, job_id, Answer, system=..., prompt=...)` from
`llm.client`, where `Answer` is the Pydantic model for the response. Include the evidence in the
prompt and send any resulting claims through the citation verifier before reporting them.

The client shares response caching, provider quotas, and pacing across workers through Postgres.
It reserves a conservative token allowance before a request and reconciles that allowance when the
provider reports usage. Requests count toward budgets even if they fail. Job events record the
provider and model for every attempted request.

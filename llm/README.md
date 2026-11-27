# llm/

One OpenAI-compatible client over an ordered chain of FREE providers (Cerebras, Groq, OpenRouter `:free`), configured only from `.env` (`LLM_1_*`, `LLM_2_*`, `LLM_3_*`).

Must have:

- per-provider rate limiter (requests/min) and daily counters (requests and tokens, UTC day)
- exponential backoff on 429 and automatic fallback to the next provider; clear handling of 402
- response cache by prompt hash (`api_cache`): a repeat run uses 0 new requests
- JSON-schema validation, max 2 retries
- per-job usage: llm_requests, tokens_in, tokens_out, provider (no dollar cost)
- keep evidence small: free tiers can cap context at ~8K tokens

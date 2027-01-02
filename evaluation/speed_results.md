# T-34 speed and AI usage

Research use only. Real runs of the full pipeline, one after the other, on one laptop. One
run per row, so there is no average. The time depends on the public servers that day.

| variants | cache | seconds | annotate s | papers s | explain s | with CADD | state |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 100 | cold | 162.2 | 33.0 | 67.7 | 61.1 | 82 of 100 | done |
| 100 | warm | 1.8 | 0.1 | 0.4 | 0.7 | 82 of 100 | done |
| 1,000 | cold | 434.7 | 293.1 | 77.6 | 63.4 | 788 of 1000 | done |
| 1,000 | warm | 1.9 | 0.4 | 0.4 | 0.5 | 788 of 1000 | done |
| 5,000 | cold | 1149.6 | 993.3 | 78.1 | 77.0 | 3974 of 5000 | done |
| 5,000 | warm | 3.4 | 1.5 | 0.4 | 0.5 | 3974 of 5000 | done |

## AI usage per job

| variants | cache | requests | tokens in / out | answers by model | answers from cache | claims verified / rejected |
| --- | --- | --- | --- | --- | --- | --- |
| 100 | cold | 15 | 29889 / 3137 | groq (openai/gpt-oss-20b): 5, openrouter (nvidia/nemotron-3.5-super-vl:free): 10 | none | 32 / 5 |
| 100 | warm | 0 | 0 / 0 | none | groq (openai/gpt-oss-20b): 5, openrouter (nvidia/nemotron-3.5-super-vl:free): 10 | 32 / 5 |
| 1,000 | cold | 15 | 25271 / 2819 | groq (openai/gpt-oss-20b): 6, openrouter (nvidia/nemotron-3.5-super-vl:free): 9 | none | 35 / 3 |
| 1,000 | warm | 0 | 0 / 0 | none | groq (openai/gpt-oss-20b): 6, openrouter (nvidia/nemotron-3.5-super-vl:free): 9 | 35 / 3 |
| 5,000 | cold | 15 | 25726 / 2601 | groq (openai/gpt-oss-20b): 7, openrouter (nvidia/nemotron-3.5-super-vl:free): 8 | none | 28 / 3 |
| 5,000 | warm | 0 | 0 / 0 | none | groq (openai/gpt-oss-20b): 7, openrouter (nvidia/nemotron-3.5-super-vl:free): 8 | 28 / 3 |

- AI requests in total: 45. The limit for the whole test was 45.
- Every file holds the same 10 pathogenic benchmark variants, so the AI step has work at every size. The rest is a random sample of the public genome HG001.
- Cold: the cache was emptied before the job. Warm: the same file again, right after it.
- 100 warm: only 0 AI requests were left for this job, so corrections that a normal job may still ask for were not sent. Its time and requests are those of the saved answers only.
- 1,000 warm: only 0 AI requests were left for this job, so corrections that a normal job may still ask for were not sent. Its time and requests are those of the saved answers only.
- 5,000 warm: only 0 AI requests were left for this job, so corrections that a normal job may still ask for were not sent. Its time and requests are those of the saved answers only.

## Jobs and warnings

- 100 cold: job e6aa4452-aabb-4d77-9cb8-bb26953ccf6b, started 2026-12-28T09:52:04+00:00, 14 warnings
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 57 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 50 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 46 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 40 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 41 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 35 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 29 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 28 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 23 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 21 s
  - No more retries for 6:18122137:CCT:C: Job LLM budget exhausted
  - No more retries for 6:64945863:C:A: Job LLM budget exhausted
  - No more retries for 8:91080671:G:T: Job LLM budget exhausted
  - No more retries for 16:16173283:C:A: Job LLM budget exhausted
- 100 warm: job 6d0fdc91-4f7f-46f8-8681-10a83ba1b514, started 2026-12-28T09:54:46+00:00, 4 warnings
  - No more retries for 6:18122137:CCT:C: test limit reached
  - No more retries for 6:64945863:C:A: test limit reached
  - No more retries for 8:91080671:G:T: test limit reached
  - No more retries for 16:16173283:C:A: test limit reached
- 1,000 cold: job 259c76d7-3d85-4c56-b774-2270797e5554, started 2026-12-28T09:54:48+00:00, 11 warnings
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 57 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 48 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 41 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 34 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 27 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 23 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 21 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 17 s
  - No more retries for 8:91080671:G:T: Job LLM budget exhausted
  - No more retries for 16:16173283:C:A: Job LLM budget exhausted
- 1,000 warm: job 2338560b-f1bc-4f43-9701-1a069b6129ad, started 2026-12-28T10:02:03+00:00, 2 warnings
  - No more retries for 8:91080671:G:T: test limit reached
  - No more retries for 16:16173283:C:A: test limit reached
- 5,000 cold: job f136570e-48f9-4dc8-b1bd-3835213dde28, started 2026-12-28T10:02:05+00:00, 10 warnings
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 57 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 29 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 27 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 19 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 21 s
  - LLM request to groq (openai/gpt-oss-20b): fallback to openrouter, it would wait 50 s
  - No more retries for 4:15586169:C:T: Job LLM budget exhausted
  - No more retries for 8:91080671:G:T: Job LLM budget exhausted
- 5,000 warm: job 06b97ed1-8838-46b2-b88c-34b378f51bed, started 2026-12-28T10:21:14+00:00, 2 warnings
  - No more retries for 4:15586169:C:T: test limit reached
  - No more retries for 8:91080671:G:T: test limit reached

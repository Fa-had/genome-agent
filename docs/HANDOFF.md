# Handoff: state of the project (Dec 07, 2026)

Read this once at the start of a session. Rules for working are in `AGENTS.md`; token habits in `docs/AGENT_TOKEN_GUIDE.md`.
Source of truth for tasks is ClickUp (space **Software Development**, id `1100390000164821`). Do not touch the space *temp*.

## 1. The project in 6 lines

Web app (research and education only): a user uploads a VCF; the system cleans it, annotates and ranks variants, finds papers,
writes a report where every sentence has a real source ID (a verifier drops unsupported claims), and offers chat about the job.
Team of 4: **Fahad** (PM + Backend, guides Rimon and Mehedi on agents), **Rimon** (Agents), **Mehedi** (Figma + Frontend), **Arif** (Bioinformatics).
12 weeks, Oct 27 2026 to Jan 19 2027. Gates: G1 Nov 16, **G2 (50% review) Dec 14**, G3 Jan 4 (freeze), G4 Jan 19 (demo).
Hard rules: human GRCh37/GRCh38 only; SNVs and small indels only; public/anonymised data only; **no paid API (no Anthropic)**;
free LLM providers only; runs on an 8 GB laptop with `docker compose up`; call the score a "research priority score", never ACMG.

## 2. What is done

| Area                                                                                                               | State                                             | Verified                          |
| ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------- | --------------------------------- |
| T-05 Docker Compose, 4 containers, `/api/health`                                                                 | Done                                              | by the team                       |
| T-06 Alembic (12 tables) + Postgres job queue worker                                                               | Done                                              | by the team                       |
| T-07 Pipeline state, Claim schema, 8 steps                                                                         | Done (steps 4-8 still stubs)                      | by the team                       |
| T-08 variant keys, ClinVar loader, demo VCF builder                                                                | Done                                              | by the team                       |
| T-09 Next.js setup                                                                                                 | In Review (wireframes = Mehedi's Figma task D-01) | built here                        |
| T-10 VCF parser, build detection, QC                                                                               | In Review                                         | tests + bcftools cross-check here |
| T-11 auth, upload, job API, events                                                                                 | Done                                              | by the team                       |
| T-12 real steps 1-3, crash resume, placeholder report                                                              | In Review                                         | tests + `kill -9` test here     |
| Frontend from the design (T-13 and previews of T-19/23/28/31, F-03, FASTA)                                         | Code complete, not yet run by the team            | browser-tested here               |
| Not confirmed by anyone yet: T-01 (tools installed), T-02 (GitHub repo + branch protection), T-03 (free LLM keys). |                                                   |                                   |

Tests: backend `166 passed, 2 skipped` (needs `TEST_DATABASE_URL`; the 2 skips need the real `data/sample/demo_grch38.vcf`). Frontend: `npm run test:unit` 7 pass; typecheck, lint, build clean.

## 3. Run it

```
make up && make ps              # postgres, api, worker, frontend: all healthy. Frontend http://localhost:3000, API :8000
uv sync
docker compose exec postgres psql -U genome -c "CREATE DATABASE genome_test"     # once
TEST_DATABASE_URL=postgresql://genome:genome@localhost:5433/genome_test uv run pytest -q
make clinvar && make demo-vcf   # loads ClinVar (~200 MB download), builds data/sample/demo_grch38.vcf; commit data/sample
cd frontend && npm ci && npm run dev
```

Postgres is published on **127.0.0.1:5433** (5432 is often taken by a local PostgreSQL). Local API outside Docker:
`DATABASE_URL=postgresql://genome:genome@localhost:5433/genome UPLOAD_DIR=./uploads uv run uvicorn app.main:app --reload --port 8000`.
`PIPELINE_STUB_DELAY` (seconds per step, default 1.0) slows the pipeline for demos; tests set 0.

## 4. Repo map

`app/` FastAPI (Fahad) · `worker/` queue loop (Fahad) · `agents/` pipeline, state, steps (Rimon) · `bio/` VCF, build, QC, keys, ClinVar, demo (Arif)
`tools/` API clients (empty) · `llm/` `rag/` `evaluation/` (empty) · `migrations/` Alembic · `frontend/` Next.js (Mehedi) · `tests/` · `data/` · `docker/`
Each folder has a README with its owner.

## 5. Decisions to keep

- Pipeline: plain async Python; Postgres is the queue (`FOR UPDATE SKIP LOCKED`, heartbeat, stale re-claim, max 3 attempts); 2 s polling.
- 8 steps (`agents/state.py` STEPS): read_vcf, detect_build, qc_filter, annotate, rank, papers, explain, verify_report. Steps 1-3 real; `rank` picks top-10 by QUAL (stub); 4-8 stubs.
- `jobs.state` = lifecycle (queued|running|done|failed), `jobs.step` = last completed step, `jobs.state_json` = saved PipelineState (keep it small). Check against SRS v1.1 wording.
- Every step is idempotent. A new step must survive being run twice and being killed half way.
- Variant key = `chrom:pos:ref:alt`, no `chr`, alleles trimmed (`bio/keys.py`). DB rows and ClinVar rows use the same form.
- VCF parser is pure Python (not cyvcf2) on purpose: errors need line numbers (FR-01) and the gzip-bomb guard needs control (X-04). `parse_vcf(path, keep=False)` only validates.
- QC equals `bcftools view -f PASS -i 'QUAL>=30 && FMT/DP[0]>=10'`; missing FILTER, QUAL or DP fails.
- Unknown genome build: the job assumes GRCh38 with a warning event (B-01 will ask the user to confirm instead).
- LLM: one OpenAI-compatible client in `llm/` (not written yet, task L-01) over an ordered chain of FREE providers: Groq, OpenRouter `:free`, Gemini AI Studio (`LLM_1_*`, `LLM_2_*`, `LLM_3_*` in `.env.example`). Cerebras is NOT used. Budget about 15 requests and a token cap per job; cache answers in `api_cache`; JSON-schema validate; backoff on 429. OpenRouter free allows only 50 requests/day (no $10 top-up). Tests never call a live LLM.
- Source ID format (proposal, confirm with SRS): `PMID:123`, `VCV:000012345`, `UNIPROT:P38398`, `RS:0000000`.
- Errors everywhere: `{"error": {"code", "message", "line"}}`. Codes: NOT_AUTHENTICATED 401, INVALID_CREDENTIALS 401, NOT_OWNER 403, NOT_FOUND 404, EMAIL_TAKEN 409, INVALID_STATE 409, FILE_DELETED 410, FILE_TOO_LARGE 413, INVALID_VCF 400 (+line), CONFIRMATION_REQUIRED 400, INVALID_INPUT 400, DEMO_NOT_AVAILABLE 404, NOT_IMPLEMENTED 501. Still to add: RATE_LIMITED 429 (X-05).
- Job failure messages shown to users come from exceptions with a `user_message` (`VcfError`, `JobFailed`).

## 6. API today

`POST /api/auth/register|login|logout`, `GET /api/auth/me` · `POST /api/jobs` (multipart: file, no_patient_data=true, name, shortlist_size, pass_only, min_qual, min_dp) ·
`POST /api/jobs/demo` · `GET /api/jobs` · `GET /api/jobs/{id}` · `POST /api/jobs/{id}/retry` · `GET /api/jobs/{id}/events?after=` · `GET /api/jobs/{id}/report?format=md` (pdf returns 501) · `GET /api/health`.
Every `/api/jobs/{id}/*` route uses the `owned_job` dependency (403 NOT_OWNER). Not built: `/variants`, `/variants/{vid}`, `/stats`, `/claims`, `/chat`, DELETE job, `/api/tools/fasta-compare`.

## 7. Frontend: what is real and what is preview

See `frontend/README.md`. Preview screens read `frontend/lib/mock/` and show a banner. Replace them as the backend appears:

| Screen                                                                                                                                                                                            | Needs                                                                                        | Task                         |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- | ---------------------------- |
| Variants table + drawer                                                                                                                                                                           | `GET /variants`, `/variants/{vid}` (annotations, score breakdown, flags, papers, claims) | T-17, T-15, T-16, T-20, T-24 |
| Summary charts + top 5                                                                                                                                                                            | `GET /stats` (consequence, AF bins, per chromosome, Ti/Tv, shortlist)                      | T-17, T-23                   |
| Chat                                                                                                                                                                                              | `POST/GET /chat` (streamed, verified, 20 questions/hour)                                   | T-29, T-30, X-05             |
| Report evidence table, PDF                                                                                                                                                                        | claims, PDF builder                                                                          | T-24, T-25, T-27, FR-10      |
| FASTA compare                                                                                                                                                                                     | `POST /api/tools/fasta-compare` (Biopython); the browser aligner is a stand-in             | T-33                         |
| IGV viewer placeholder                                                                                                                                                                            | IGV.js                                                                                       | T-35                         |
| Delete job, cancel job                                                                                                                                                                            | `DELETE /api/jobs/{id}` (B-02); cancel is not planned                                      | B-02                         |
| **Admin screens (5) are not built**: they need roles, user management, an audit log, health monitoring and settings, none of which are in the SRS or backend, and they assume dollar costs. |                                                                                              |                              |

## 8. Lessons learned (do not repeat)

- `useEffect(() => something(), [])` crashes React when `something()` returns a value. Use a block body.
- Next 16 buffers proxied request bodies at 10 MB: uploads broke until `experimental.proxyClientMaxBodySize` was raised.
- Next 16 (`cacheComponents`) needs `<Suspense>` around components that call `usePathname` / `useSearchParams`.
- New React lint rules forbid `setState` directly inside an effect and ref writes during render; use `key` remounts and derived state.
- `bcftools` crashes (segfault) on a VCF without `##FORMAT`/`##INFO` header lines when a filter uses them; test files need them.
- `pkill -f <pattern>` inside a command that contains the pattern kills your own shell. Use PID files.
- Background servers die between tool calls: start servers and run the test in the same command.
- Test helper `upload(client, data, name=...)`: `name` is the FILENAME; use `upload_form` for the analysis name.
- Port 5432 is often taken; use 5433.
- Free LLM limits change often and sources disagree: re-check each provider's console.

## 9. Open questions for the team

1. Exact names of the 8 pipeline steps and the score weights (SRS v1.1 section 4.4).
2. Is `jobs.state` (lifecycle) vs `jobs.step` + `jobs.state_json` what the SRS means?
3. Source ID format.
4. Third free LLM provider: Gemini AI Studio is configured as slot 3; confirm and test JSON output.
5. Embeddings: sentence-tuned model or PubMed relevance + small rerank (T-18); check RAM on 8 GB.
6. Are Friday and Saturday the team's weekend? (ClickUp dates assume Sunday to Thursday.)
7. Admin area: out of scope, or does the faculty expect it?

## 10. Next tasks (critical path to Gate 2, Dec 14)

Dates are due dates in ClickUp (list ids in section 11). Pick the first unblocked task for the person you are working for.

1. Confirm T-09, T-10, T-12 (run the tests, then mark Done) and the frontend (T-13). Generate and commit the demo VCF.
2. **L-01** LLM client in `llm/` (Rimon, W5): provider chain, rate limiter, daily counters, cache, JSON validation. T-20 and T-24 need it.
3. **T-15** annotation (Arif, W4): `tools/myvariant.py` (`assembly=hg38` for GRCh38, 1000 IDs per call), `tools/vep.py` fallback (50-100 per batch), local ClinVar join; replace the `annotate` stub. Done when 95% of demo SNVs get gene + consequence and a known ClinVar variant shows the right VCV ID.
4. **T-17** (Fahad, W4): HTTP cache + rate limiter, `GET /variants` (filter, sort, page), `/stats`; then wire the Variants and Summary screens to it.
5. **T-16** prioritiser (Arif, W5): fixed-rule score, `score_breakdown`, uncertainty flags, `normalize_clnsig`; replace the `rank` stub; spiked-in pathogenic variant ranks in the top 20.
6. **T-18, T-20** literature (Rimon): PubMed/Europe PMC tools, ranking, 0-5 papers per variant. **T-22** usage tracking (`store.add_usage` exists).
7. **T-24** explain, **T-25** verifier (Rimon): JSON-schema claims, citation verifier, retry loop. The test "no report claim cites an ID outside the evidence set" must always pass.
8. Later: T-26 benchmark, T-27 PDF report, T-29..31 chat, B-02 delete + ownership tests, T-30 limits and auto-delete, E-01/E-02 evaluation, T-32 E2E (Playwright), S-01 security tests.

## 11. ClickUp reference

Statuses: To Do, Doing, Review, Done. Task names start with the task ID (`T-15 · ...`); the description holds owner, backup, requirement IDs and the **Done when** check.
Move a task to Review when code and tests are delivered, to Done only when the team confirms the Done-when check. Never mark a task Done on your own claim.

| List                                                                                                                                                                                             | Id                                            | Contents                           |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------- | ---------------------------------- |
| W0                                                                                                                                                                                               | 1100390000220099                              | T-01..T-04                         |
| W1                                                                                                                                                                                               | 1100390000220100                              | T-05..T-09, D-01                   |
| W2                                                                                                                                                                                               | 1100390000220101                              | T-10..T-13, C-01, D-02             |
| W3 (Gate 1)                                                                                                                                                                                      | 1100390000220102                              | I-01, B-01, N-01, A-01             |
| W4                                                                                                                                                                                               | 1100390000220103                              | T-15, T-17, T-18, T-19, D-03       |
| W5                                                                                                                                                                                               | 1100390000220104                              | L-01, T-16, T-20, T-21, T-22, T-23 |
| W6                                                                                                                                                                                               | 1100390000220105                              | T-24, T-26, T-28, B-02             |
| W7 (Gate 2)                                                                                                                                                                                      | 1100390000220106                              | T-25, E-01, B-03, F-02, P-01       |
| W8..W12                                                                                                                                                                                          | ...220107 to ...220111                        | see the project guide              |
| Backlog / Gates / Requirements / Risks                                                                                                                                                           | ...220112 / ...220113 / ...220115 / ...220118 |                                    |
| Task ids already used: T-05 `z8tj1j46ja`, T-06 `...jb`, T-07 `...jc`, T-08 `...jd`, T-09 `...je`, T-10 `...jq`, T-11 `...jr`, T-12 `...jt`, T-13 `...ju`, L-01 `z8tj1j4c93`. |                                               |                                    |
| The full project guide (features, plan, risks, glossary) is a MD  named "PROJECT_DOCUMENTATION.md".                                                                                           |                                               |                                    |

# AI Genome Intelligence Agent: Project Guide

Nov 27, 2026 · @Fahad

A web app that turns a VCF file into a ranked shortlist of variants and a cited PDF report. A team of four builds it in 12 weeks (Oct 27, 2026 to Jan 19, 2027), for research and education only. Every report sentence carries a real source ID.

## 1. Project at a glance

| Item         | Summary                                                                                                                            |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------- |
| Goal         | Upload a VCF, get a prioritised shortlist and a cited PDF report within 5 minutes (100 variants), then chat about the report       |
| Not in scope | Diagnosis, model training, real patient data, structural or copy-number variants                                                   |
| Users        | Students and early researchers, small labs, educators                                                                              |
| Data         | Human genome builds GRCh37 and GRCh38; SNVs and small indels; public or anonymised data only                                       |
| Team         | Fahad (PM + Backend), Rimon (Agents), Mehedi (Figma + Frontend), Arif (Bioinformatics)                                             |
| Stack        | Python (FastAPI, async worker), Postgres as job queue, Next.js, Docker Compose with 4 containers                                   |
| AI           | Free LLM APIs only (Cerebras, Groq, OpenRouter free models). No paid API                                                           |
| Trust rule   | A verifier blocks any claim whose source ID is not in the evidence set                                                             |
| Key dates    | Gate 1 Nov 16 · Gate 2 (50% review) Dec 14 · Gate 3 (feature freeze) Jan 4 · Final demo Jan 19                                  |
| Tracking     | ClickUp space "Software Development": 100+ tasks across 13 weekly lists, 4 gates, a requirement tracker, a risk list and a backlog |
| Status       | Week 5 of 12 (as of Nov 27, 2026). Work planned for Weeks 1 to 4 is not started and is being caught up before Gate 2               |

## 2. How to use this guide

This guide, the full SRS v1.1 and ClickUp each own one thing. Where this guide is silent, the full SRS decides.

| Source        | Owns                                                                                              |
| ------------- | ------------------------------------------------------------------------------------------------- |
| This guide    | Product scope, design, rules, plan, how to work                                                   |
| Full SRS v1.1 | Missing detail, such as the exact score weights (SRS §4.4) and the names of the 8 pipeline steps |
| ClickUp       | Work items, owners, dates, status and each task's "Done when" check                               |
| GitHub repo   | Code; `main` is protected                                                                       |

| Reader         | Start with           | Then                                                     |
| -------------- | -------------------- | -------------------------------------------------------- |
| New teammate   | Sections 1, 3 and 4  | Open your tasks in ClickUp (section 9)                   |
| Coding agent   | Sections 3 to 7 once | Read the ClickUp task and follow the rules in section 11 |
| Course faculty | Sections 1, 5 and 8  | Section 12 for the evidence of results                   |

## 3. The product

A researcher uploads a VCF file and the system does the rest: it cleans the file, annotates and ranks the variants, finds research papers, and writes a report where every sentence points to a real source. The user can then ask follow-up questions about the results.

### What the user does

1. Registers, logs in, and uploads a .vcf or .vcf.gz file (up to 50 MB), confirming it holds no real patient data.
2. Watches live progress while the job runs (the page polls every 2 seconds).
3. Reviews the shortlist: a sortable variant table, three charts, and a drawer per variant with the score breakdown, papers and source chips.
4. Downloads the report as Markdown or PDF. Every page carries the "Research use only" disclaimer.
5. Asks questions in chat. Answers cite sources from the job and decline diagnosis questions.

### Users

| User                        | Goal                                              | Main use                                                                        |
| --------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------- |
| Student or early researcher | Understand what variants mean                     | Upload a VCF, read the shortlist and cited explanation, ask follow-up questions |
| Small lab                   | Fast first-pass interpretation without paid tools | Run a VCF, download the PDF for a lab meeting                                   |
| Educator                    | Explainable genomics demo                         | Run the demo job, walk students through the sources                             |

### Fixed limits

- Human genome only, builds GRCh37 and GRCh38.
- SNVs and small indels only; no structural or copy-number variants.
- Public or anonymised data only (1000 Genomes, ClinVar, synthetic).
- Free public APIs only. There is no paid service of any kind.
- Runs on an 8 GB RAM laptop with `docker compose up`.
- Internet is needed for the APIs; a pre-computed demo job is the offline fallback.

### What the system never does

It does not diagnose, train models or use real patient data. The score is always called a **research priority score**, never an "ACMG classification".

## 4. Architecture and pipeline

&#91;embedded content: architecture · 4 containers, external APIs, 8 steps\]

The worker claims jobs from Postgres, reads the upload, calls the free external APIs and runs the eight steps in order. The browser and the API only add jobs and read status.

### The four containers

| Container | Role                                                                                                                 | Owner        |
| --------- | -------------------------------------------------------------------------------------------------------------------- | ------------ |
| postgres  | All data, plus the job queue (`SELECT ... FOR UPDATE SKIP LOCKED` with a heartbeat so a crashed job is re-claimed) | Fahad        |
| api       | FastAPI: auth, uploads, job status, variants, claims, chat, report download                                          | Fahad        |
| worker    | Runs the pipeline steps; saves `jobs.step` and `jobs.state` after every step                                     | Fahad, Rimon |
| frontend  | Next.js app: upload, progress, table, charts, drawer, chat, report                                                   | Mehedi       |

Heavy work never runs in the API. It adds a job row and reports status.

### Stack decisions

| Topic      | Use                                                 | Do not use      |
| ---------- | --------------------------------------------------- | --------------- |
| Pipeline   | Plain async Python                                  | LangGraph       |
| Job queue  | Postgres                                            | Celery, Redis   |
| Progress   | 2-second polling                                    | WebSocket       |
| Uploads    | Docker volume                                       | MinIO           |
| Annotation | MyVariant.info, with VEP as fallback                | A single source |
| LLM        | Free providers through one OpenAI-compatible client | Any paid API    |

Tooling: Python with uv, cyvcf2, FastAPI, Alembic, pytest, VCR.py, Jinja2 and WeasyPrint; Next.js with Tailwind, shadcn, Plotly, IGV.js and Playwright; GitHub Actions for CI.

### The eight pipeline steps

The simplified SRS names eight steps but does not list them. This order is proposed; confirm it against SRS v1.1 before coding.

| # | Step              | What happens                                                           | Module                  |
| - | ----------------- | ---------------------------------------------------------------------- | ----------------------- |
| 1 | Read VCF          | Validate the upload, parse with cyvcf2, split multiallelic variants    | `bio/`                |
| 2 | Detect build      | Decide GRCh37 or GRCh38 and ask the user to confirm                    | `bio/`                |
| 3 | QC filter         | Keep FILTER=PASS, QUAL >= 30, DP >= 10 (user can change)               | `bio/`                |
| 4 | Annotate          | Gene, consequence, HGVS, gnomAD AF, ClinVar, SIFT, PolyPhen, CADD      | `tools/`              |
| 5 | Rank              | Fixed-rule research priority score and top-N shortlist                 | `bio/`                |
| 6 | Papers            | Search and rank PubMed and Europe PMC papers per shortlisted variant   | `agents/`, `tools/` |
| 7 | Explain           | The LLM writes short claims, each with a source ID                     | `agents/`, `llm/`   |
| 8 | Verify and report | The citation verifier drops unsupported claims; build Markdown and PDF | `agents/`, `app/`   |

Two rules apply to every step. It must be **idempotent** (a retry never duplicates rows), and it writes a `job_events` row so the UI can show progress.

### Repository layout

```text
bio/ tools/ agents/ rag/ llm/ evaluation/  Python packages (Arif, Rimon)
app/ worker/ migrations/ docker/           API, queue loop, Alembic, Dockerfiles (Fahad)
frontend/                                  Next.js app (Mehedi)
data/sample data/benchmark data/clinvar    demo VCF, benchmark VCF, ClinVar files
tests/ scripts/ docs/ uploads/             tests, helper scripts, docs, upload volume
docker-compose.yml Makefile .env.example   run, build and config
```

The starter scaffold (`genome-agent.zip`) already has these folders, a README per folder with its owner, and an `AGENTS.md` rule file for coding agents.

## 5. Features

Every feature has a requirement ID (FR = functional, X = platform) and a "Done when" check. **MVP** must ship, **Should** ships if time allows, **Stretch** starts only after Gate 3. Due dates are the planned finish dates in ClickUp.

### A. Data intake

| ID          | Feature         | What it does                                                                                  | Done when                                                                                                      | Owner       | Due    |
| ----------- | --------------- | --------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- | ----------- | ------ |
| FR-01 (MVP) | VCF upload      | Accepts .vcf and .vcf.gz up to 50 MB and checks the format                                    | Valid file returns 202; too big returns FILE\_TOO\_LARGE; a bad line returns INVALID\_VCF with its line number | Fahad, Arif | Nov 8  |
| FR-02 (MVP) | Build detection | Detects GRCh37 or GRCh38 (headers plus a reference-allele check) and asks the user to confirm | Demo file is GRCh38, test file is GRCh37; unknown contigs return UNSUPPORTED\_BUILD                            | Arif        | Nov 15 |
| FR-03 (MVP) | QC filter       | Keeps FILTER=PASS, QUAL >= 30, DP >= 10; the user can change the limits                       | Passed count equals the same `bcftools view` filter on the test VCF                                          | Arif        | Nov 8  |

### B. Analysis and AI

| ID          | Feature                      | What it does                                                                               | Done when                                                                                               | Owner | Due    |
| ----------- | ---------------------------- | ------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------- | ----- | ------ |
| FR-04 (MVP) | Annotation                   | Adds gene, consequence, HGVS, gnomAD AF, ClinVar, SIFT, PolyPhen and CADD                  | At least 95% of demo SNVs get gene and consequence; a known ClinVar test variant shows the right VCV ID | Arif  | Nov 22 |
| FR-05 (MVP) | Priority score and shortlist | Fixed-rule research priority score, top-N shortlist, score breakdown and uncertainty flags | Same input gives the same order; a spiked-in pathogenic variant ranks in the top 20                     | Arif  | Nov 29 |
| FR-06 (MVP) | Paper search and ranking     | Finds and ranks PubMed and Europe PMC papers per shortlisted variant or gene               | Each shortlisted variant gets 0 to 5 papers with a valid PMID and score, sorted by score                | Rimon | Nov 29 |
| FR-07 (MVP) | AI explanation               | The free LLM writes short claims, each with a source ID                                    | Every explanation sentence carries a valid source ID                                                    | Rimon | Dec 20 |
| FR-08 (MVP) | Citation verifier            | Blocks any claim that is not backed by the evidence                                        | Automated test: 0 claims cite an ID outside the evidence set; injected wrong claims are rejected        | Rimon | Dec 20 |

### C. User experience

| ID               | Feature                  | What it does                                                                                                       | Done when                                                                       | Owner         | Due           |
| ---------------- | ------------------------ | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------- | ------------- | ------------- |
| FR-09 (MVP)      | Live progress            | Shows each pipeline step as it happens (polls every 2 seconds)                                                     | UI shows a step change within 4 seconds; a page refresh keeps the history       | Fahad, Mehedi | Nov 8         |
| X-02 (MVP)       | Dashboard and job list   | Lists the user's jobs and lets them delete a job and its file                                                      | Dashboard lists the jobs; delete removes the job and its file                   | Fahad, Mehedi | Dec 6         |
| T-19, T-28 (MVP) | Variant table and drawer | Sortable, filterable table with a ClinVar chip; a drawer per variant with score breakdown, claims and source chips | A 100-variant VCF shows a sorted table; clicking a chip opens the real source   | Mehedi        | Nov 22, Dec 6 |
| FR-12 (Should)   | Charts                   | Consequence, allele frequency and chromosome charts                                                                | Three charts render and their totals match the variant table                    | Mehedi        | Nov 29        |
| FR-10 (MVP)      | Report                   | Markdown and PDF with evidence table and disclaimer                                                                | PDF opens, has the evidence table and the disclaimer on every page              | Fahad         | Dec 20        |
| FR-11 (MVP)      | Chat                     | Ask questions about the job; streamed answers pass the verifier                                                    | Answers cite source IDs from the job; a diagnosis question is politely declined | Rimon, Mehedi | Dec 27        |
| FR-13 (Should)   | IGV.js viewer            | Genome viewer for the selected variant                                                                             | Drawer shows the variant position +/- 50 bp                                     | Mehedi        | Jan 10        |

### D. Extra tools

| ID              | Feature            | What it does                           | Done when                                                                        | Owner | Due          |
| --------------- | ------------------ | -------------------------------------- | -------------------------------------------------------------------------------- | ----- | ------------ |
| FR-14 (Should)  | FASTA comparison   | Pairwise comparison of two FASTA files | Identity % and difference list match a Biopython reference run                   | Arif  | Jan 10       |
| FR-15 (Stretch) | FASTQ to VCF       | Calls variants for a small region      | A demo FASTQ produces a VCF the pipeline accepts                                 | Arif  | After Gate 3 |
| FR-16 (Stretch) | Reactome and CIViC | Pathway and cancer evidence per gene   | Each shortlisted gene lists pathways with Reactome IDs, all passing the verifier | Rimon | After Gate 3 |

### E. Platform, security and reliability

| ID   | Requirement                                                                   | Done when                                                            | Owner         | Due    |
| ---- | ----------------------------------------------------------------------------- | -------------------------------------------------------------------- | ------------- | ------ |
| X-01 | Register, login, logout with a JWT in an httpOnly cookie and bcrypt passwords | Login sets the cookie; `/api/auth/me` returns the user             | Fahad         | Nov 8  |
| X-03 | Ownership check on every `/api/jobs/{id}/*` route                           | Another user's job returns NOT\_OWNER (403)                          | Fahad         | Dec 6  |
| X-04 | Upload safety: extension and header check, gzip-bomb guard                    | `test_gzip_bomb_rejected` passes                                   | Fahad, Arif   | Nov 8  |
| X-05 | Rate limits: 20 chat questions per hour, 2 running jobs per user              | Over the limit returns RATE\_LIMITED (429)                           | Fahad         | Dec 27 |
| X-06 | Job resume after a worker crash                                               | Kill the worker mid-job, restart it, and the job finishes            | Rimon, Fahad  | Nov 8  |
| X-07 | Uploads auto-deleted after 7 days                                             | Old files are removed by the cleanup task                            | Fahad         | Dec 27 |
| X-08 | Usage tracking per job (LLM requests and tokens)                              | The job object shows `llm_requests`, `tokens_in`, `tokens_out` | Fahad         | Nov 29 |
| X-09 | "Research use only" disclaimer on every page and report                       | Visible on every screen and every PDF page                           | Mehedi, Fahad | Dec 20 |
| X-10 | Pre-computed demo job (`make seed`) and a backup video                      | Demo works with the internet off                                     | Everyone      | Jan 17 |

## 6. AI, scoring and trust

### Research priority score

A fixed-rule score, not a model. It adds points for a damaging consequence, a rare or unseen variant, a ClinVar pathogenic label, and high CADD, SIFT and PolyPhen scores. It takes points away for benign labels and common variants. The same input always gives the same order. Exact weights are in SRS §4.4.

Each variant also stores a **score breakdown** (points per factor) and **uncertainty flags**: variant of uncertain significance (VUS), conflicting ClinVar interpretations, low review stars, missing gnomAD data, gnomAD not checked (no source answered, so no rarity points). The UI shows both. This is the honest answer to "why not ACMG?".

### How a claim reaches the report

1. The papers step gathers evidence: PMIDs and abstracts, plus the ClinVar record, for each shortlisted variant.
2. The LLM receives only that evidence, inside tags, and returns claims as JSON: a sentence and its source ID(s).
3. The verifier checks each claim. The ID must be in the evidence set, ClinVar-derived claims must match the stored record, and paper-based claims must be supported by the cited abstract (deterministic checks first).
4. A failed claim is retried with feedback, at most twice, then dropped.
5. Only verified claims enter the report and the chat.

The test that must always pass: *the report contains no claim whose source\_id is missing from the evidence set.* No code merges without it. Paper abstracts are untrusted input, so the prompt carries an ignore-instructions rule and AI output can never write data.

### Free LLM setup

There is no paid API. One OpenAI-compatible client in `llm/` tries free providers in order and falls back on a 429.

| Order | Provider               | Free limits (checked Nov 26, 2026; verify in each console)                         | Role          |
| ----- | ---------------------- | ---------------------------------------------------------------------------------- | ------------- |
| 1     | Cerebras               | About 1M tokens per day, 30 requests per minute, context capped near 8K            | Main provider |
| 2     | Groq                   | Per-model limits on requests per minute, requests per day and tokens per day       | Fallback      |
| 3     | OpenRouter free models | 20 requests per minute and only 50 per day without a $10 top-up (we do not top up) | Last resort   |

- **Budget per job:** at most about 15 LLM requests and a token cap. Explain only the top 10 shortlisted variants.
- **Chat budget:** separate from the job's 15 requests. At most 2 AI answers per question (`LLM_CHAT_MAX_ANSWERS_PER_QUESTION`; an empty reply is not an answer, but it is a request, so one question can take up to 6 requests, or more if a provider fails) and 30 AI requests per job per UTC day (`LLM_CHAT_MAX_REQUESTS_PER_JOB_PER_DAY`). Chat does not change `llm_requests` or the job's token counts. It has no token cap of its own and shares the providers' daily limits with the pipeline. Simple counts, "Which papers discuss <gene>?" and "What is known about the <gene> variant?" (from its verified claims, if it has any) are answered by code from the job's data, without the AI.
- **Cache:** answers are cached by prompt hash in `api_cache`, so a repeat run costs no requests. Empty answers are not cached, so those variants are asked again.
- **Format:** ask for JSON, validate it with a schema, retry at most twice.
- **On a 429:** wait as long as `Retry-After` says (without it 4, 8, 16, 32 seconds), then use the next provider. A 429 does not count toward the 15 requests, but one job gets at most 10 such retries and 120 seconds of waiting. If any wait would be longer than 60 seconds (`LLM_SWITCH_AFTER_SECONDS`), the next provider is asked first.
- **Pacing:** the client stays under each provider's requests and tokens per minute (`LLM_n_RPM`, `LLM_n_TPM`).
- **Order:** every shortlisted variant (top 10) gets its first try before any JSON retry or correction. These use only the requests that are left. An error on one variant does not stop the others.
- **Small context:** keep evidence short, with the top 3 to 5 abstracts per variant.
- **Tracking:** record `llm_requests`, `tokens_in`, `tokens_out` and the provider for each job. There is no dollar cost.
- **Development:** tests use fixtures and recorded cassettes, never live calls. Each developer may use a personal free key locally.
- **Quality:** free models vary and change often. Name the exact model in the final report. Weaker models make more wrong claims, so the verifier matters more.

Task L-01 builds this client. T-24, T-29 and A-02 depend on it.

## 7. Data, APIs and security

### Database (12 tables)

| Table                   | Holds                                                |
| ----------------------- | ---------------------------------------------------- |
| users                   | Accounts (bcrypt passwords)                          |
| jobs                    | One row per upload: state, step, usage counters      |
| variants, annotations   | Parsed variants, one annotation each                 |
| papers, variant\_papers | Papers and their links to variants                   |
| claims                  | Verified claims with source IDs                      |
| job\_events             | Progress events that the UI polls                    |
| chat\_messages, reports | Chat history; one report per job                     |
| api\_cache              | Cached API and LLM responses                         |
| clinvar\_local          | ClinVar data with a build column (GRCh37 and GRCh38) |

A user has many jobs. A job has many variants, claims, events and chat messages, and one report. Each variant has one annotation and many papers.

### API endpoints

All must exist by Gate 3, except FASTA compare (Week 11).

| Method      | Path                                 | Purpose                                      |
| ----------- | ------------------------------------ | -------------------------------------------- |
| POST        | /api/auth/register, /api/auth/login  | Create account, log in (sets the cookie)     |
| GET         | /api/auth/me                         | Current user                                 |
| POST        | /api/jobs                            | Upload a file, create a queued job (202)     |
| GET         | /api/jobs                            | The user's job list                          |
| GET, DELETE | /api/jobs/{id}                       | Job status and progress; delete job and file |
| POST        | /api/jobs/{id}/cancel                | Cancel a queued or running job: it becomes failed, "Cancelled by you"; any other state gives 409 `INVALID_STATE` |
| GET         | /api/jobs/{id}/events?after=         | Progress events (polled every 2 seconds)     |
| GET         | /api/jobs/{id}/variants              | Annotated table with filter, sort, page      |
| GET         | /api/jobs/{id}/variants.csv          | All QC-passed variants as CSV (finished job) |
| GET         | /api/jobs/{id}/variants/{vid}        | One variant with papers and claims           |
| GET         | /api/jobs/{id}/stats                 | Chart data                                   |
| GET         | /api/jobs/{id}/claims                | Verified claims                              |
| POST, GET   | /api/jobs/{id}/chat                  | Ask a question (streamed); chat history      |
| GET         | /api/jobs/{id}/report?format=md\|pdf | Report download                              |
| POST        | /api/tools/fasta-compare             | Compare two FASTA files                      |
| GET         | /api/health                          | Database and uploads folder check            |

Error codes: `FILE_TOO_LARGE`, `INVALID_VCF` (with the line number), `UNSUPPORTED_BUILD`, `NOT_OWNER` (403), `RATE_LIMITED` (429), `VALIDATION_ERROR` (422, a bad request field; the message names the field, never its value).

Report download: `format=pdf` returns `application/pdf` (`<job-name>-report.pdf`), made from the same Markdown as `format=md`. Unfinished job or no report: 404 `NOT_FOUND` "The report is not ready yet". Unknown job: 404 `NOT_FOUND`. Another user's job: 403 `NOT_OWNER`.

Chat: a question on an unfinished job (queued, running or failed) gives 404 `NOT_FOUND` "The analysis of this job is not finished yet". Both chat limits give 429 `RATE_LIMITED` with an extra field `reason`: `hourly_limit` (too many questions in an hour) or `busy` (the last question is still being answered). The stream's "error" event has a `reason` too: `ai_daily_limit`, `ai_busy`, `job_budget` (this job's chat budget for today is used up), `failed` or `not_saved`.

### External services

| Service                  | Used for                                                             | Watch out                                                                         |
| ------------------------ | -------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| MyVariant.info (main)    | Gene, consequence, ClinVar, gnomAD, CADD, SIFT, PolyPhen in one call | Max 1,000 IDs per request; defaults to hg19, so send `assembly=hg38` for GRCh38 |
| Ensembl VEP (fallback)   | Consequence and gene when MyVariant has none                         | Send 50 to 100 variants per batch; big batches time out                           |
| ClinVar (local table)    | Clinical significance and verifier lookups                           | Load the VCF into `clinvar_local`; refresh monthly                              |
| PubMed (NCBI Eutilities) | Paper search and abstracts                                           | 3 requests per second without a key, 10 with one                                  |
| Europe PMC               | Open-access papers                                                   | Free                                                                              |
| gnomAD (GraphQL)         | Allele frequency fallback                                            | Strict rate limit; use only when MyVariant has no data                            |
| UniProt                  | Gene and protein info for explanations and chat                      | Free                                                                              |
| Free LLM providers       | Explanation, summaries, chat                                         | See section 6 for the provider order and limits                                   |

### Security and privacy rules

| Area                  | Rule                                                                                                                                                                                     |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Uploads               | Extension and header check; gzip read as a stream and stopped above 500 MB or 5 million lines                                                                                            |
| Access                | Every `/api/jobs/{id}/*` route checks ownership (403 NOT\_OWNER)                                                                                                                       |
| Auth                  | JWT in an httpOnly, SameSite=Lax cookie; bcrypt passwords                                                                                                                                |
| Abuse                 | 20 chat questions per hour and 2 running jobs per user (429 RATE\_LIMITED)                                                                                                               |
| AI input              | Abstracts are untrusted; evidence-only prompt; verifier gate; AI output never writes data                                                                                                |
| Secrets               | API keys only in `.env` on the server; never in git or the frontend                                                                                                                    |
| Privacy               | Public or anonymised data only; uploads deleted after 7 days; the upload page requires a "no real patient data" checkbox and says variant IDs go to MyVariant, VEP and the LLM providers |
| Disclaimer            | "Research use only" on every screen and every PDF page (an `@page` footer)                                                                                                             |
| Targets (not results) | 100 variants under 5 minutes; 5,000 variants under 30 minutes; backend test coverage at least 70%                                                                                        |

Report only numbers you measured. Never present a target as a result.

## 8. The 12-week plan

&#91;embedded content: roadmap · 4 phases, 4 gates, today marked\]

The 50% review (Gate 2) closes Week 7. Today is Nov 27, in Week 5, so Weeks 1 to 4 are being caught up inside the Core pipeline phase.

Weeks run Tuesday to Monday. Task due dates are the Sunday that ends each week. Gate demos are on Mondays.

| Week | Dates                | Focus                              | Main tasks                                                                                                                                                             |
| ---- | -------------------- | ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| W0   | Oct 27 to 29         | Setup                              | T-01 to T-04: tools, repo, keys, roles                                                                                                                                 |
| W1   | Oct 27 to Nov 1      | Foundations                        | T-05 compose and 4 containers, T-06 migration and worker loop, T-07 state and stub steps, T-08 demo VCF and ClinVar loader, T-09 frontend setup, D-01 Figma wireframes |
| W2   | Nov 3 to 8           | Foundations                        | T-10 parser, build, QC; T-11 jobs API, auth, upload safety; T-12 QC step and crash resume; T-13 upload, progress, dashboard; C-01 CI; D-02 mockups                     |
| W3   | Nov 10 to 15         | Gate 1 week                        | I-01 integration pass, B-01 robust build detection, N-01 privacy notice, A-01 agent tests                                                                              |
|      | **Mon Nov 16** | **Gate 1**                   | Upload demo VCF, live progress, dummy report with QC stats                                                                                                             |
| W4   | Nov 17 to 22         | Core pipeline                      | T-15 annotation, T-17 cache and variants API, T-18 paper tools, T-19 variant table, D-03 Figma                                                                         |
| W5   | Nov 24 to 29         | Core pipeline                      | L-01 LLM client, T-16 priority score, T-20 literature agent, T-21 edge cases, T-22 usage tracking, T-23 charts                                                         |
| W6   | Dec 1 to 6           | Core pipeline                      | T-24 explain prototype, T-26 benchmark VCF, T-28 drawer and source chips, B-02 delete, ownership, claims API                                                           |
| W7   | Dec 8 to 13          | Review week                        | T-25 verifier v1, E-01 evaluation harness, B-03 API stabilise, F-02 UI polish, P-01 review pack                                                                        |
|      | **Mon Dec 14** | **Gate 2: 50% review**       | For course faculty                                                                                                                                                     |
| W8   | Dec 15 to 20         | AI and hardening                   | T-27 PDF report, V-01 verifier hardening, V-02 adversarial test set, F-03 report tab                                                                                   |
| W9   | Dec 22 to 27         | AI and hardening                   | T-29 chat agent, T-30 chat API, limits, auto-delete; T-31 chat tab; E-02 benchmark run                                                                                 |
| W10  | Dec 29 to Jan 3      | Freeze week                        | T-32 end-to-end test and freeze, S-01 security tests, A-02 LLM budget and speed, B-04 Bio fixes, F-04 UI polish                                                        |
|      | **Mon Jan 4**  | **Gate 3: MVP done, freeze** | Every MVP row is Done                                                                                                                                                  |
| W11  | Jan 5 to 10          | Proof and polish                   | T-33 FASTA, T-34 real metrics, T-35 IGV, T-36 CI coverage, T-37 bug bash, O-01 offline chat                                                                            |
| W12  | Jan 12 to 17         | Demo prep                          | T-38 seed demo, T-39 README and video, T-40 slides, R-01 final report, Q-01 dry run                                                                                    |
|      | **Tue Jan 19** | **Gate 4: final demo**       | Checklist in section 14                                                                                                                                                |

### What "50% at Gate 2" means

By Dec 14 these work end to end in the UI: auth, upload, QC, build detection, annotation, ranking with score breakdown, literature search, variant table, charts, drawer with source chips, an AI explanation prototype, verifier v1, the benchmark VCF and the evaluation harness. After Gate 2 the team still has verifier hardening, the PDF report, chat, limits, security tests, real metrics and demo prep.

### Gate rules

If a gate fails, nobody starts the next week's features until it is fixed. Stretch work (FASTQ, Reactome and CIViC) starts only after Gate 3.

## 9. Team, workflow and ClickUp

### Roles

| Person                          | Role                                                               | Owns                                                                       | Backup |
| ------------------------------- | ------------------------------------------------------------------ | -------------------------------------------------------------------------- | ------ |
| Arif (Md. Ariful Islam Shohag)  | Bioinformatics                                                     | `bio/`, `tools/myvariant.py`, `tools/vep.py`, prioritiser, benchmark | Rimon  |
| Rimon (Istiak Ahmed in ClickUp) | Agents and AI                                                      | `agents/`, `rag/`, `llm/`, prompts, verifier, evaluation             | Arif   |
| Fahad (Rs Fahad)                | Project manager and Backend; guides Rimon and Mehedi on agent work | `app/`, database, worker, Docker, CI, report builder                     | Mehedi |
| Mehedi (Mehedi Hasan Shawon)    | Figma and Frontend                                                 | `frontend/`, design system, Playwright tests                             | Fahad  |

Each person reviews the code of their backup partner, so work continues if someone is sick or busy.

### Weekly rhythm

| When              | What                                                  | Time   |
| ----------------- | ----------------------------------------------------- | ------ |
| Every working day | Standup: what I did, what I will do, where I am stuck | 15 min |
| Start of the week | Plan the week and assign tasks on the board           | 30 min |
| End of the week   | Live demo from `main` and a short retro             | 45 min |

### ClickUp map

Space: **Software Development** (id 1100390000164821). Statuses: **To Do, Doing, Review, Done** (Cancelled is the closed status). Do not use the space named *temp*.

| Folder and list                            | List id          | Contents                           |
| ------------------------------------------ | ---------------- | ---------------------------------- |
| Sprints / W0                               | 1100390000220099 | T-01 to T-04                       |
| Sprints / W1                               | 1100390000220100 | T-05 to T-09, D-01                 |
| Sprints / W2                               | 1100390000220101 | T-10 to T-13, C-01, D-02           |
| Sprints / W3 (Gate 1)                      | 1100390000220102 | I-01, B-01, N-01, A-01             |
| Sprints / W4                               | 1100390000220103 | T-15, T-17, T-18, T-19, D-03       |
| Sprints / W5                               | 1100390000220104 | L-01, T-16, T-20, T-21, T-22, T-23 |
| Sprints / W6                               | 1100390000220105 | T-24, T-26, T-28, B-02             |
| Sprints / W7 (Gate 2)                      | 1100390000220106 | T-25, E-01, B-03, F-02, P-01       |
| Sprints / W8                               | 1100390000220107 | T-27, V-01, V-02, F-03             |
| Sprints / W9                               | 1100390000220108 | T-29, T-30, T-31, E-02             |
| Sprints / W10 (Gate 3)                     | 1100390000220109 | T-32, S-01, A-02, B-04, F-04       |
| Sprints / W11                              | 1100390000220110 | T-33 to T-37, O-01                 |
| Sprints / W12 (Gate 4)                     | 1100390000220111 | T-38 to T-40, R-01, Q-01           |
| Project Management / Backlog               | 1100390000220112 | FR-15, FR-16, ideas                |
| Project Management / Gates & Milestones    | 1100390000220113 | Gate 1 to Gate 4                   |
| Project Management / Requirements (FR / X) | 1100390000220115 | 24 requirement trackers            |
| Project Management / Risks                 | 1100390000220118 | 10 risks                           |

Member ids: Fahad 258083804 · Rimon (Istiak Ahmed) 258083803 · Mehedi 258083824 · Arif 258083816.

Tags: role (`bio`, `agents`, `backend`, `frontend`, `design`, `pm`, `team`), level (`mvp`, `should`, `stretch`) and `gate`.

### Task IDs

| Prefix     | Meaning                                          |
| ---------- | ------------------------------------------------ |
| T-xx       | Tasks from the SRS plan (T-01 to T-40)           |
| D, F       | Design (Figma) and Frontend extras               |
| B, E, V    | Bioinformatics fixes, Evaluation, Verifier tests |
| A, L, O    | Agents, LLM client, Offline demo                 |
| C, S, N    | CI, Security tests, privacy Notice               |
| I, P, R, Q | Integration, PM, Report, QA dry run              |

### Task conventions

- The name starts with the task ID, for example `T-24 · ...`. The description holds the owner, backup or guide, requirement IDs and **Done when**.
- Move a task To Do, Doing, Review, Done. It is Done only when its "Done when" check passes and the PR is merged.
- When the last sprint task for a requirement is Done, mark that requirement Done in the Requirements list.
- New bugs and work go into the current week's list (or the Backlog) with an owner, a tag and a "Done when".
- Branches look like `feat/annotation-myvariant` or `fix/polling-stop`. Put the task ID in the PR title.

### Team rules

1. `main` always works; nobody pushes to it directly.
2. Pull requests stay under 400 lines and merge after 1 review and green CI.
3. Every task has a "Done when" line.
4. When using a coding agent, give it the SRS section and the ClickUp task ID, and review every change before merging.
5. Use only public or test data. Never real patient data.
6. No secrets in git. API keys live in `.env` and a password manager.

## 10. How to start

Today is Nov 27, Week 5. All tasks for W0 to W4 are overdue in ClickUp, and Gate 2 is 17 days away. The ClickUp dates stay as planned. Work in dependency order and use these **internal checkpoints** to catch up. They are a suggestion and are not in ClickUp.

| Checkpoint         | Target date | Goal                                                                         |
| ------------------ | ----------- | ---------------------------------------------------------------------------- |
| C1: skeleton alive | Mon Nov 30  | T-01 to T-09 done; upload, progress and a dummy report work (this is Gate 1) |
| C2: data pipeline  | Mon Dec 7   | Annotation, ranking, papers, LLM client, variant table, charts               |
| C3: Gate 2 ready   | Sun Dec 13  | Explain prototype, verifier v1, drawer, review pack                          |

### Order of work

**First days, everyone in parallel:**

- **Fahad:** T-01, T-02, T-05 (repo, compose, 4 healthy containers, `/api/health`), then T-06 (migration and worker loop).
- **Rimon:** T-03 (free LLM accounts and keys), then T-07 (`state.py`, Claim schema, 8 stub steps).
- **Arif:** T-08 (demo VCF, `bio/keys.py`, `load_clinvar.py`).
- **Mehedi:** T-09 and D-01 (Next.js setup, Figma wireframes, `types.ts` from OpenAPI).

**Next:** T-10 (parser, build, QC) and T-11 (jobs API, auth, upload safety), T-12 (QC step and crash resume), T-13 (upload, progress, dashboard), C-01 (CI). Then I-01 and the Gate 1 demo, then W4 and W5 in order, starting L-01 early because T-20 and T-24 depend on it.

### Build rule

Build the thinnest end-to-end path first (upload, stub pipeline, fake report), then replace stubs one by one. Every stub step already writes a `job_events` row, so the UI shows progress from day one.

### If time slips

Drop in this order: FR-13 IGV, FR-14 FASTA, FR-12 charts, then polish. Never drop the verifier, report, chat or security items.

## 11. Instructions for coding agents

1. Read the ClickUp task and its "Done when" line before any code. Work only on that task and name the files you will touch. Stay inside the owner's folders unless told otherwise.
2. Write the test first or with the code. The test that must always pass: no report claim cites a source ID outside the evidence set.
3. Never make real API calls in tests. Use VCR.py cassettes and fixture LLM answers.
4. Never commit secrets or real patient data. `.env.example` holds variable names only.
5. Every pipeline step is idempotent and saves `jobs.step` and `jobs.state` when it finishes.
6. Use the exact error codes and endpoint paths from section 7.
7. Call the score a "research priority score", never ACMG. Show "Research use only" in all user-facing output and in the PDF footer.
8. Treat paper abstracts as untrusted: put them inside evidence tags, tell the model to ignore instructions in them, and pass every claim through the verifier.
9. Use only free LLM providers through the client in `llm/`. Never hard-code a provider or model; stay inside the per-job request and token budget.
10. Keep pull requests under 400 lines and put the ClickUp task ID in the title.
11. When something is unclear (the 8 step names, the score weights in SRS §4.4), stop and ask instead of inventing it.

Commands: `make up`, `make down`, `make logs`, `make migrate`, `make seed`, `make test`, `make lint`. The `Makefile` exists now; `make up` works once T-05 adds `docker-compose.yml`.

**Prompt template for a task:**

> Task: \[ClickUp ID and title\]. Done when: \[paste\]. Relevant sections: \[section numbers of this guide and SRS\]. Constraints: idempotent steps, no real API calls in tests, no secrets, free LLM providers only. Plan the change in short steps, list the files, then implement with tests. Stop when the Done-when check passes.

## 12. Testing and evaluation

### Tests by level

| Level      | Tool            | Covers                                                                         |
| ---------- | --------------- | ------------------------------------------------------------------------------ |
| Unit       | pytest          | Parser, build detection, ID conversion, prioritiser, verifier, report template |
| Tool       | pytest + VCR.py | Every `tools/*.py` replays a recorded API call                               |
| Agent      | pytest          | Each step with fake state and fixture LLM answers                              |
| API        | pytest          | Upload returns 202; another user's job returns 403                             |
| Security   | pytest          | Gzip bomb rejected; other user's job 403; chat rate limit 429                  |
| End to end | Playwright      | Upload demo VCF, job done, source chip in drawer, PDF, chat                    |
| CI         | GitHub Actions  | Lint and tests, coverage at least 70%, no real API calls                       |

### Evaluation (Week 11, real numbers only)

| Measure             | How                                                                                                                                                                                                      |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Pathogenic recall   | Mix about 30 ClinVar pathogenic variants into about 1,000 benign ones (AF-matched, with rare benign variants). Report recall@20, recall@30 and precision@20, because 30 positives cap recall@20 near 67% |
| ClinVar on and off  | Hide ClinVar labels and compare the score with ClinVar (confusion matrix); add AF-only and CADD-only baselines                                                                                           |
| Citation validity   | Share of claims with a real source ID (expected 100%)                                                                                                                                                    |
| Claim support       | 50 random claims checked by 2 people: supported, partial or no                                                                                                                                           |
| Verifier catch rate | Inject 20 wrong claims and count how many are rejected                                                                                                                                                   |
| Ablation            | Run once with the verifier off and count the unsupported claims that get through                                                                                                                         |
| Speed               | 100, 1,000 and 5,000 variants, cold and warm cache                                                                                                                                                       |
| LLM usage           | Requests and tokens per job, with the exact free model named                                                                                                                                             |

Measured results: [evaluation/final_results.md](evaluation/final_results.md) (T-34).

## 13. Risks

Tracked in the ClickUp Risks list and reviewed every week.

| Risk                                                 | Warning sign                             | Response                                                                                                   | Owner        |
| ---------------------------------------------------- | ---------------------------------------- | ---------------------------------------------------------------------------------------------------------- | ------------ |
| Catch-up pressure: Weeks 1 to 4 overlap Weeks 5 to 7 | Overdue tasks pile up before Gate 2      | Protect the MVP path; drop Should items first; daily standup; no stretch work                              | Fahad        |
| Parts do not fit together late                       | Gate 1 fails                             | Build the end-to-end skeleton first; no new features until Gate 1 passes                                   | Fahad        |
| API limits or downtime (MyVariant, VEP, NCBI)        | 429 or 503 errors                        | Cache, batching, rate limiter, VEP fallback, local ClinVar                                                 | Arif         |
| The AI writes wrong claims                           | The verifier rejects many claims         | Evidence-only prompt, retry with feedback, deterministic checks first                                      | Rimon        |
| Prompt injection from paper abstracts                | Odd or off-topic claims                  | Evidence in tags with an ignore-instructions rule; verifier drops unsupported claims; injection test cases | Rimon        |
| Genome build mismatch                                | ClinVar matches drop to nearly 0         | Detect on upload with a reference-allele check; ask the user to confirm                                    | Arif         |
| Free LLM limits across providers                     | 429 errors; daily counter near its limit | Provider chain, per-job budget, response cache, fixtures in development, pre-computed demo                 | Fahad        |
| Scope creep (FASTQ, Reactome)                        | Stretch work before Gate 3               | Stretch items only after Gate 3                                                                            | Fahad        |
| Embedding model too heavy for 8 GB RAM               | Laptops swap or crash                    | Decide in T-18: sentence-tuned model or PubMed relevance plus a small rerank; measure memory first         | Rimon        |
| Internet or API down on demo day                     | No connection                            | Pre-computed demo job, pre-recorded chat answers, backup video                                             | Fahad, Rimon |

## 14. Demo-day checklist

- `make up && make seed` tested on a fresh laptop.
- Demo VCF and the benchmark result slide are ready.
- The 3-minute backup video is on the desktop and linked in the slides.
- The LLM keys work and today's request quota has room; run one live job beforehand to warm the cache.
- Prepared answers: "Why not ACMG classification?", "How do you prevent hallucination?" and "How is this different from Franklin or VarSome?" (free and transparent scoring, every sentence traceable to a source, and a measured catch rate for bad claims).

## 15. Open items

| Item                                                                                                 | Where to settle it                                 |
| ---------------------------------------------------------------------------------------------------- | -------------------------------------------------- |
| Exact names of the 8 pipeline steps                                                                  | SRS v1.1                                           |
| Score weights                                                                                        | SRS §4.4                                          |
| Embeddings choice: sentence-tuned model (for example MedCPT) or PubMed relevance plus a small rerank | Task T-18, after checking memory on an 8 GB laptop |
| Free model for each provider and whether it supports JSON output                                     | Task T-03 and L-01, tested on the real prompts     |
| Weekend days: ClickUp dates assume Sunday to Thursday are working days                               | Team                                               |

## 16. Glossary

| Term                 | Meaning                                                                |
| -------------------- | ---------------------------------------------------------------------- |
| VCF                  | Variant Call Format: the text file listing variants found in a genome  |
| SNV, indel           | A single-letter change; a small insertion or deletion                  |
| GRCh37, GRCh38       | Two versions (builds) of the human reference genome                    |
| ClinVar              | Public database of variants and their clinical interpretations         |
| gnomAD, AF           | Population database; allele frequency, meaning how common a variant is |
| CADD, SIFT, PolyPhen | Scores that predict how damaging a variant is                          |
| HGVS                 | Standard notation for naming a variant                                 |
| VUS                  | Variant of uncertain significance                                      |
| ACMG                 | Clinical guideline for classifying variants; we do not use it          |
| PMID                 | PubMed ID of a paper, used as a source ID                              |
| Evidence set         | The papers and records the AI may cite for a job                       |
| Verifier             | The gate that removes claims not backed by the evidence set            |
| recall@20            | Share of the known pathogenic variants found in the top 20             |

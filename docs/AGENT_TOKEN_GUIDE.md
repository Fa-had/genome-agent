# Token-saving guide for coding agents

Goal: finish one ClickUp task with the fewest tokens, without lowering quality. Read this once per session, then follow the short rules in `AGENTS.md`.

## 1. Start of a session (read only this)

1. `AGENTS.md` (always).
2. The ONE ClickUp task you were given: its "Done when" line and requirement IDs.
3. The README of the folder you will change (`bio/README.md`, `agents/README.md`, ...).
4. Only the project-guide section your task needs (table below). Never load the whole guide or the full SRS.

| Task type                          | Read from the project guide                  |
| ---------------------------------- | -------------------------------------------- |
| Parser, QC, annotation, score      | 4 (pipeline steps), 6 (score)                |
| Papers, LLM client, verifier, chat | 6 (AI and trust, free LLM setup)             |
| API, DB, worker, report, Docker    | 4, 7 (database, endpoints, security)         |
| UI                                 | 3 (user flow), 5 (features C), 7 (endpoints) |
| Tests or evaluation                | 12                                           |

## 2. Never read or print these

`uv.lock`, `package-lock.json`, `node_modules/`, `.next/`, `.venv/`, `data/clinvar/`, `*.vcf`, `*.vcf.gz`, `tests/cassettes/`, generated `frontend/types.ts`, build output, binaries, whole log files.
Need a fact about one of them? Use `grep`, `head -20` or a line range, not the file.
Exception: Next.js 16 is newer than most models know. For an API you are unsure about, read the ONE matching file in `frontend/node_modules/next/dist/docs/`.

## 3. Explore cheaply

- Know the folder owner from `README.md`; do not scan the repo.
- Find code with `grep -rn "name" --include="*.py" app bio agents` (or `rg` if installed). Do not `cat` to search.
- Check size first: `wc -l file`. Over 150 lines: read a range, `sed -n '40,90p' file`.
- Read a file once. Do not re-read it after your own edit unless a test fails.
- Decided facts need no lookup: stack choices, endpoint paths, error codes, env var names (all in `AGENTS.md` and the guide).

## 4. Quiet commands

| Instead of                    | Use                                                                                       |
| ----------------------------- | ----------------------------------------------------------------------------------------- |
| `pytest`                    | `uv run pytest -q -x --tb=short tests/unit/test_x.py` (one file, stop at first failure) |
| Full suite on every change    | Full suite once, before the PR                                                            |
| `ruff check .`              | `uv run ruff check --output-format concise path`                                        |
| `docker compose logs`       | `docker compose logs --tail 40 api`                                                     |
| `docker compose up --build` | Only when `Dockerfile` or dependencies changed; pipe `2>&1 \| tail -20`                |
| `git diff`                  | `git diff --stat`, then `git diff path`                                               |
| `git log`                   | `git log --oneline -5`                                                                  |

Python-only change: test with `uv run pytest`, not a Docker rebuild.

## 5. Edit small

- Use targeted replacements, not whole-file rewrites. Keep diffs under 400 lines (PR rule).
- Do not reformat, rename or refactor code outside the task.
- No new dependency without asking. No new docs or comments unless the task asks.
- Never edit generated files; run the generator (for example the types script).
- Write the test next to the code in the same step, then run only that test.

## 6. Debug in a loop of 3 lines

1. Read the last 30 lines of the error, not the whole output.
2. State one hypothesis.
3. Make one change, rerun the one test.
   Third failure on the same error: stop and ask. Do not widen the search.

## 7. Answer short

- Plan in 5 bullets or fewer. Do not restate the task.
- Do not paste whole files or long diffs in replies; name the file and the change.
- Do not explain code the human can read. Report: what changed, which test passed, what is left.
- At most one question, and only when blocked.

## 8. Stop on time

Stop when the task's "Done when" check passes. No extra polish, no bonus features, no unrelated cleanups. Put leftovers in the PR description as follow-ups.

## 9. Keep context small

- One task per session; start a fresh session for the next task.
- Do not run parallel sub-tasks that each load the repo.
- Hand-off note in the PR (10 lines max): task ID, files changed, tests run, open questions.
- Do not edit `AGENTS.md` mid-session; it stays stable so it can be cached.

## 10. Project shortcuts that save tokens

- **Tests need no network.** Use `tests/fixtures/` and recorded cassettes. A test that calls a real API or LLM is a bug.
- **LLM calls in development:** use fixture answers. The free tiers have small daily limits (see guide section 6), so live calls also cost real quota.
- **Ownership:** stay in the owner's folders (`AGENTS.md`). Cross-folder edits need a reason in the PR.
- **Unclear spec** (the 8 step names, score weights in SRS section 4.4): ask once instead of searching.
- **Citation rule:** the test "no report claim cites an ID outside the evidence set" must pass; run it, do not reimplement it.

## 11. Soft targets per task (guide values, not hard limits)

| Item                  | Target                                          |
| --------------------- | ----------------------------------------------- |
| Files read in full    | 5 or fewer                                      |
| Test runs             | 1 targeted run per change, 1 full run before PR |
| Command outputs shown | 40 lines or fewer each                          |
| Final reply           | 8 lines or fewer                                |

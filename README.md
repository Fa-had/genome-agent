# AI Genome Intelligence Agent

Web app for research and education. Upload a VCF, get a prioritised shortlist and a cited PDF report, and chat about it. Every report sentence carries a real source ID. **Research use only. Not a diagnostic tool. Public or anonymised data only.**

## Status

Software Development

## Quick start (after T-05)

```
cp .env.example .env     # fill in keys; set JWT_SECRET, or APP_ENV=dev on your own computer
make up                  # postgres, api, worker, frontend
# LLM: free providers only. Set LLM_1_*, LLM_2_*, LLM_3_* (keys + model IDs) in .env
make seed                # pre-computed demo job
```

## End-to-end tests

```
make e2e                  # without make: sh tests/e2e/run.sh (on Windows in Git Bash)
```

Needs only Docker. It builds the app from your working copy, clicks through it in a real browser (Playwright), and removes its containers, network and data again, also when a test fails. The Docker images stay, so the next run is faster. It takes a few minutes the first time.

- Free and safe: AI, annotation and paper answers are fakes (`tests/e2e/fake_*.py`), and the network has no internet. Docker Compose itself reads `.env`, but nothing from it reaches the app. Your running app and its database are not touched.
- A test failed? Screenshots and traces are in `tests/e2e/results/`.
- Run it once at a time: there is one stack with one worker.

## Layout

See each folder's README.

## Rules

See AGENTS.md.

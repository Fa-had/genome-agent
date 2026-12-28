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

## Demo day (works without internet)

At home, with internet, on the laptop you will use:

1. Optional: set `DEMO_PASSWORD` in `.env` (8 characters or more). Empty means a random one each time.
2. `make up`, then `make seed`. It prints the address, the email and the password (or says it is the one in `.env`). Write a random one down.
3. Turn the Wi-Fi off, open the address, log in, and click through Summary, Variants, Chat and Report.

On the day:

1. Start Docker Desktop, then `docker compose up -d`. Do **not** use `make up` offline: it builds the images again and may need the internet.
2. Log in as `demo@example.com` and open "Demo analysis (pre-computed)".
3. `make seed` also works offline. It resets only the demo job, for example after a rehearsal.

What works offline: all tabs, the PDF and CSV downloads, the saved chat, the suggested questions, and these AI questions, typed word for word:

- What do the papers say about MYBPC3 in newborns?
- How do the ClinVar records of ABCA4 and ITGA2B differ?
- What syndrome do CRB2 variants cause?

What does not: "Run demo job", new uploads, other AI questions, and the links to PubMed and ClinVar.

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

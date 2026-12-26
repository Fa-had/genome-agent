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

## Layout

See each folder's README.

## Rules

See AGENTS.md.

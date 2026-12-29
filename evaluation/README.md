# evaluation/

Benchmark and metrics: recall@20/30, precision@20, ClinVar on/off, baselines, citation validity, verifier catch rate, ablation, cost, speed.

Start with `final_results.md`: every measured number, its target and the file it comes from.

| Script | Writes | Needs |
| --- | --- | --- |
| `run_benchmark.py` | `results.md` | nothing, offline |
| `pipeline_benchmark.py` | `pipeline_results.md`, `pipeline_metrics.png` | a saved benchmark job |
| `verifier_benchmark.py` | `verifier_results.md` | the database, read-only, no AI |
| `speed_run.py` | `speed_results.md`, `speed_results.json` | live APIs, at most 45 AI requests, a throwaway `_speed` database |
| `claim_sheet.py` | `claim_sample.tsv`, two Excel sheets, `claim_support.md` | the database, read-only, and openpyxl |

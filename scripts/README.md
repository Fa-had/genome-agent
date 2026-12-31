# scripts/

Helper scripts: make_benchmark_vcf.py, load_clinvar.py, seed_demo.py, export_demo.py.

`make seed` (seed_demo.py) loads the pre-computed demo job from `data/sample/demo_job.json` and prints
the login. The job, its report and its saved chat need no internet and no AI. To make that file again,
run the demo job, ask the chat questions, then see the top of export_demo.py.

After `make up`, run `uv run python scripts/smoke_gate1.py` to check the demo upload, live
progress, and Markdown report through the frontend proxy. The check creates a synthetic account
and uploads the checked-in public demo VCF. It expects 100 records, 90 passing QC, and the
“Research use only” disclaimer in the report.

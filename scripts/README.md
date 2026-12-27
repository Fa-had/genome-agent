# scripts/

Helper scripts: make_benchmark_vcf.py, load_clinvar.py, seed_demo.py.

After `make up`, run `uv run python scripts/smoke_gate1.py` to check the demo upload, live
progress, and Markdown report through the frontend proxy. The check creates a synthetic account
and uploads the checked-in public demo VCF. It expects 100 records, 90 passing QC, and the
“Research use only” disclaimer in the report.

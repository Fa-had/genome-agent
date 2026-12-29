# Demo data

`demo_grch38.vcf` (about 100 variants, GRCh38) and `demo_grch38.truth.tsv` are generated from the
public ClinVar file by `scripts/make_demo_vcf.py`. Positions are real; genotypes, QUAL and DP are
synthetic. 10 benign variants fail QC on purpose (FR-03). Never put real patient data here.

The truth file lists, for each variant: key, ClinVar VCV id, significance, gene, category and
expected QC result. Tests of FR-03, FR-04 and FR-05 use it.

`demo_job.json` is one finished run of `demo_grch38.vcf`, with its papers, verified claims, report and
chat. It is made by `scripts/export_demo.py`; do not edit it by hand. `make seed` loads it.

`demo_grch38.reference.tsv` is the reference DNA 50 bp before and after each variant, from UCSC. The
genome view uses it, so the demo needs no internet. Made by `scripts/make_demo_reference.py`; run that
again if the VCF changes.

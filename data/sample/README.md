# Demo data

`demo_grch38.vcf` (about 100 variants, GRCh38) and `demo_grch38.truth.tsv` are generated from the
public ClinVar file by `scripts/make_demo_vcf.py`. Positions are real; genotypes, QUAL and DP are
synthetic. 10 benign variants fail QC on purpose (FR-03). Never put real patient data here.

The truth file lists, for each variant: key, ClinVar VCV id, significance, gene, category and
expected QC result. Tests of FR-03, FR-04 and FR-05 use it.

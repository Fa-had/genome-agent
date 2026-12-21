# Benchmark data

`benchmark_grch38.vcf` (1,030 variants, GRCh38) and `benchmark_grch38.truth.tsv` are generated
from public ClinVar by `scripts/make_benchmark_vcf.py` (seed 42, ClinVar release 2026-12-08).
Positions and labels are real; genotypes, QUAL and DP are synthetic and pass QC. Research use
only. Never put real patient data here.

| `group`          | Count | Meaning                                                         |
| ---------------- | ----- | --------------------------------------------------------------- |
| `pathogenic`     | 30    | ClinVar Pathogenic, 30 distinct genes                           |
| `matched_benign` | 800   | Benign / likely benign with the AF bin shares of the pathogenic |
| `common_benign`  | 200   | Benign / likely benign with AF of 5% or more                    |

Every variant has a good review status and a measured AF. The AF is the first one present of
AF_TGP, AF_EXAC and AF_ESP, as in `bio/clinvar.py`.

Limits to state with any result: most ClinVar pathogenic variants have no AF and are not
represented here, and variant type and consequence are not matched between the labels.

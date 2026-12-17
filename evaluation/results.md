# E-01 evaluation results

Research use only. Research priority score, not a clinical classification.

Benchmark: 1030 variants, 30 pathogenic positives. recall@20 can be at most 0.67 with 30 positives.

| mode | recall@20 | recall@30 | precision@20 |
| --- | --- | --- | --- |
| clinvar_on | 0.667 | 1.000 | 1.000 |
| clinvar_off | 0.500 | 0.733 | 0.750 |
| af_only | 0.033 | 0.067 | 0.050 |
| cadd_only | 0.667 | 0.800 | 1.000 |

Notes:
- `clinvar_on` is optimistic: the benchmark labels come from ClinVar, and the score reads the same ClinVar significance. `clinvar_off` is the fairer number.
- Ties break by chrom, pos, ref, alt (bio.prioritiser.tie_break_key).
- Annotation coverage (MyVariant snapshot, no VEP fallback): gnomAD AF 1025, CADD 100, consequence 1030 of 1030. Missing AF ranks as rarest in `af_only`; missing CADD ranks last in `cadd_only`.
- `cadd_only` is not yet fair: MyVariant gives CADD mostly for coding variants, so having a CADD value at all favours them. CADD will be filled via VEP in T-34 before the final numbers.

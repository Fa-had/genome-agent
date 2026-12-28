# E-01 evaluation results

Research use only. Research priority score, not a clinical classification.

Benchmark: 1030 variants, 30 pathogenic positives. recall@20 can be at most 0.67 with 30 positives.

| mode | recall@20 | recall@30 | precision@20 |
| --- | --- | --- | --- |
| clinvar_on | 0.667 | 1.000 | 1.000 |
| clinvar_off | 0.567 | 0.767 | 0.850 |
| af_only | 0.033 | 0.067 | 0.050 |
| cadd_only | 0.667 | 0.833 | 1.000 |

Ties across each cut: how many of a group with equal value made the top k.

| mode | tie at 20 | tie at 30 |
| --- | --- | --- |
| clinvar_on | 20 of 21 in (21 pathogenic) | none |
| clinvar_off | 20 of 26 in (21 pathogenic) | 4 of 14 in (5 pathogenic) |
| af_only | none | none |
| cadd_only | none | 1 of 2 in (1 pathogenic) |

Notes:
- `clinvar_on` is optimistic: the benchmark labels come from ClinVar, and the score reads the same ClinVar significance. `clinvar_off` is the fairer number.
- Ties break by chrom, pos, ref, alt (bio.prioritiser.tie_break_key): reproducible, but where a tie crosses a cut, the metric there depends on genome position.
- Annotation coverage (MyVariant snapshot, empty CADD filled from VEP in T-34): gnomAD AF 1025, CADD 1028, consequence 1030 of 1030. Missing AF ranks as rarest in `af_only`; missing CADD ranks last in `cadd_only`.
- CADD comes from two sources (MyVariant first, then VEP, like the pipeline), which may use different CADD versions.

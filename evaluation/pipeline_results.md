# E-02 pipeline benchmark results

Research use only. Research priority score, not a clinical classification.

| ranking | recall@20 | recall@30 | precision@20 |
| --- | --- | --- | --- |
| clinvar_on | 0.667 | 1.000 | 1.000 |
| clinvar_off | 0.500 | 0.733 | 0.750 |
| af_only | 0.033 | 0.067 | 0.050 |
| cadd_only | 0.667 | 0.800 | 1.000 |
| full pipeline job | 0.667 | 1.000 | 1.000 |

![Bar chart of the table above](pipeline_metrics.png)

- `clinvar_on` and the full pipeline job are optimistic: the score reads the same ClinVar labels that the answer key is made from.
- `clinvar_off` is the fair number: the ClinVar labels are hidden from the score.
- CADD is incomplete: the pipeline job had it for 460 of 1030 variants, and the E-01 rows (also `cadd_only`) for only 100. Fix planned in T-34.

## The job (850e259e-d2de-4be5-a454-c1848ec26681)

| job | value |
| --- | --- |
| time | 505 s |
| QC passed | 1030 of 1030 |
| shortlist | 10 |
| papers | 27 |
| claims made / verified / rejected | 10 / 8 / 2 |
| AI requests | 15 |
| AI tokens in / out | 12566 / 6535 |

## What this run showed

- Annotation took 393 of 505 s, mostly waiting for the slow VEP fallback.
- The AI stopped with claims for 5 of 10 shortlisted variants after 15 requests. AI budget and speed: A-02.

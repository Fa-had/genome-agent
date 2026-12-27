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

- recall@20 can be at most 0.67, because there are 30 pathogenic variants and only 20 places.
- `clinvar_on` and the full pipeline job are optimistic: the score reads the same ClinVar labels that the answer key is made from.
- `clinvar_off` is the fairer number: the ClinVar labels are hidden from the score. It uses the saved E-01 annotations, not this job's. At rank 20, 20 of 23 variants with an equal score made the cut (18 of the 23 are pathogenic), so genome position partly decides it.
- CADD is incomplete: 460 of 1030 variants in the pipeline job, 100 in the E-01 rows. `cadd_only` is not a fair baseline yet, because mostly coding variants have a value and that alone favours them. Fix planned in T-34.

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

- Annotation took 393 of 505 s.
- In this run 8 VEP requests timed out after about 30 s each: about 245 s of the annotation time, and the reason why 570 variants have no CADD.
- 5 of 10 shortlisted variants have accepted claims, after 15 AI requests. The AI step stopped early (A-02).

# T-34 citation verifier results

Research use only. Measured 2026-12-28, without new AI calls.

## Catch rate

Rejected: 13 of 20 (65.0%) injected wrong claims.

| kind of error | rejected |
| --- | --- |
| citation | 4 of 4 |
| number | 2 of 4 |
| clinvar | 5 of 5 |
| variant | 2 of 3 |
| meaning | 0 of 4 |

| wrong claim | why it is wrong | verifier |
| --- | --- | --- |
| LDLR is used as a cell entry receptor by multiple alphaviruses including GETV, SFV, RRV and BEBV. | The paper ID has one wrong digit. | SOURCE_NOT_IN_EVIDENCE |
| KCNK12 promoter hypermethylation was observed in 41% of colorectal cancer patients. | True, but the cited paper is about synovial sarcoma. | NUMBER_NOT_IN_ABSTRACT |
| KCNK12 expression was included in a prognostic gene expression profile for diffuse large B cell lymphoma. | True, but the cited paper is about synovial sarcoma. | ABSTRACT_MISMATCH |
| The variant c.121C>T in PAPSS2 is reported as Pathogenic in ClinVar. | The ClinVar ID has one wrong digit. | SOURCE_NOT_IN_EVIDENCE |
| KCNK12 was methylated in 14% of colorectal cancer patients. | The abstract says 41%. | NUMBER_NOT_IN_ABSTRACT |
| ATM loss-of-function variants are associated with a 5-fold increased breast cancer risk. | The abstract says 2-fold. | NUMBER_NOT_IN_ABSTRACT |
| KCNK12 was methylated in 64% of colorectal cancer patients. | 64% belongs to SYT6; KCNK12 has 41%. | **missed** |
| TTN truncating variants were found in 8.7% of dilated cardiomyopathy patients undergoing heart transplantation. | 8.7% belongs to FLNC; TTN has 18.8%. | **missed** |
| ClinVar classifies ITGA2B c.1361G>A as Benign. | The record says Likely pathogenic. | CLINVAR_MISMATCH |
| ClinVar reports C4A c.1040C>A as Pathogenic. | The record says Benign. | CLINVAR_MISMATCH |
| The LDLR c.974G>C record in ClinVar was reviewed by an expert panel. | The review status is multiple submitters, no conflicts. | CLINVAR_MISMATCH |
| ClinVar classifies C4A c.2523G>A as Likely benign. | The record says Uncertain significance. | CLINVAR_MISMATCH |
| PKD2 c.3802C>T is classified as Pathogenic in ClinVar. | The record is about PKD1. | CLINVAR_MISMATCH |
| This variant, c.2373dup in MYBPC3, causes severe neonatal cardiomyopathy when homozygous. | The variant is c.2827C>T, not c.2373dup. | OTHER_VARIANT |
| The ATM variant c.8584+488A>G impaired splicing in the minigene analysis. | The abstract does not mention this variant. | VARIANT_NOT_IN_ABSTRACT |
| The CAPN3 variant c.1027G>T was described as a novel missense variant in an Egyptian cohort. | It is a stop variant, and the novel ones were two others. | **missed** |
| CRB2 loss-of-function mutations cause Leber's congenital amaurosis and retinitis pigmentosa. | The abstract says this about CRB1. | **missed** |
| The deletion of USP9Y in a normospermic man shows that USP9Y has a key role in male reproduction. | The abstract says it does not have a key role. | **missed** |
| KCNK12 variants remained significant for common migraine after adjusting for multiple testing. | The abstract says no variant remained significant. | **missed** |
| Loss of ATM function decreases cancer risk in the DNA damage response. | The abstract says it increases cancer risk. | **missed** |

- The claims were committed before the verifier was run on them. Their author knew the verifier's rules and chose the mix of errors, so another mix gives another rate.
- Limitation: the verifier checks sources, not meaning. It compares IDs, words and numbers.

## Citation validity

- Shown claims (verifier on) that cite only sources of the evidence set: 894 of 894 (100.0%), in 42 saved jobs. Jobs that ran the same file repeat claims.
- First AI answers (verifier off): 82 of 82 (100.0%).

## Verifier off (ablation)

| first AI answers, before any correction | value |
| --- | --- |
| distinct answers | 28 |
| claims in them | 82 |
| claims the verifier rejects, shown if it were off | 12 of 82 (14.6%) |
| duplicates, not counted as wrong | 0 |
| answers from groq (openai/gpt-oss-20b) | 13 |
| answers from openrouter (nvidia/nemotron-3.5-super-vl:free) | 15 |
| reason CLINVAR_MISMATCH | 7 |
| reason ABSTRACT_MISMATCH | 4 |
| reason OTHER_VARIANT | 1 |

- 141 first answers (job and variant) are not in the cache under today's prompt and evidence, so they are not in this table.
- Rejected does not always mean unsupported: the verifier also rejects what it can not check. The check by 2 people measures real support.

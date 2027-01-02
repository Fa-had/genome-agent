# AI Genome Intelligence Agent
Research use only

Final project report · January 2027 · Fahad, Rimon, Mehedi and Arif

## What the agent does

Students and researchers can upload a public or anonymised VCF, filter variants, inspect a ranked shortlist and follow report claims back to saved records. The agent accepts human GRCh37 and GRCh38 SNVs and small indels. It does not determine a diagnosis or assign an ACMG classification.

The worker saves each completed step in Postgres. It combines annotations, retrieves relevant papers and asks a free model for source-linked claims. A deterministic verifier checks claims before publication. The interface exposes the research priority score, its component points and uncertainty flags.

## How well did the shortlist recover known variants?

The benchmark contained 1,030 variants, including 30 labelled pathogenic in ClinVar. Recall measures the fraction of those positives retrieved. Precision measures the positive fraction among the selected rows.

| Ranking method | Recall at 20 | Recall at 30 | Precision at 20 |
| --- | --- | --- | --- |
| Research priority score, ClinVar hidden | 0.567 | 0.767 | 0.850 |
| CADD alone | 0.667 | 0.833 | 1.000 |
| Allele frequency alone | 0.033 | 0.067 | 0.050 |
| Research priority score, ClinVar visible | 0.667 | 1.000 | 1.000 |

> CADD alone outperformed the research priority score with the ClinVar labels hidden. The visible-label result is optimistic because the score reads the same labels used to evaluate it.

Tied rows are ordered by genome position. When labels were hidden, only 20 of 26 tied variants fit above the first cutoff. A different tie rule could change this result. CADD coverage also varies by annotation source.

Sources · evaluation/final_results.md and evaluation/results.md

---

# What the verifier establishes
Research use only

## Citation validity and factual support

In 42 saved jobs, all 894 displayed claims cited only IDs present in the corresponding evidence set. Jobs that analysed the same file repeated some claims. Membership alone cannot establish that the source supports a sentence.

## What changes when verification is disabled?

We replayed the first answers available in the cache before corrections. All 82 claims in 28 distinct answers had valid source IDs. With verification off, readers would see all 82. With it on, the verifier flagged 12 of 82 (14.6%) for correction or removal. It found seven ClinVar mismatches, four abstract mismatches and one wrong variant.

The comparison excludes first answers unavailable under the current prompt and evidence. A flagged statement may be difficult to verify even when true. These figures describe the initial responses, before any retries.

## Which errors did the verifier catch?

| Injected error | Rejected | What the result shows |
| --- | --- | --- |
| Wrong citation | 4 of 4 | The ID check caught each injected citation error. |
| Wrong ClinVar fact | 5 of 5 | Record comparisons caught all tested mismatches. |
| Wrong variant | 2 of 3 | A claim can still describe a different variant. |
| Wrong number | 2 of 4 | A number may refer to a different gene. |
| Wrong meaning | 0 of 4 | Shared words can conceal reversed meaning. |
| Total | 13 of 20 | The observed catch rate was 65.0%. |

The author selected the error mix with knowledge of the rules. This small challenge set cannot estimate the frequency of errors in routine use.

> Claim support remains unmeasured. Two reviewers still need to assess the 50 sampled claims independently. No human support percentage is reported.

Sources · evaluation/verifier_results.md and evaluation/final_results.md

---

# Runtime and reproducibility
Research use only

## How much did caching change runtime?

Each row compares a cold run with an immediate replay of the same input on one laptop. The cold run started with an empty cache. The replay could use saved model answers but had no remaining allowance for new requests.

| Variants | Cold run | Warm replay | Annotation, cold | With CADD |
| --- | --- | --- | --- | --- |
| 100 | 162.2 s | 1.8 s | 33.0 s | 82 of 100 |
| 1,000 | 434.7 s | 1.9 s | 293.1 s | 788 of 1,000 |
| 5,000 | 1,149.6 s | 3.4 s | 993.3 s | 3,974 of 5,000 |

The small and large cold runs met their timing targets. Annotation dominated the largest run. Server latency, missing annotations and correction requests can change the timings. These single observations do not predict whole-genome performance.

## Free model usage

| Cold input | Requests | Tokens in | Tokens out | Groq answers | OpenRouter answers |
| --- | --- | --- | --- | --- | --- |
| 100 | 15 | 29,889 | 3,137 | 5 | 10 |
| 1,000 | 15 | 25,271 | 2,819 | 6 | 9 |
| 5,000 | 15 | 29,726 | 2,601 | 7 | 8 |

The evaluation used openai/gpt-oss-20b on Groq and nvidia/nemotron-3.5-super-vl:free on OpenRouter. Warm runs made zero new model requests. These model names identify the recorded experiments, independent of the current configuration.

## FASTA comparison

All eight synthetic pairs matched the reference in identity, differences and aligned rows. The reference reads the printed alignment while the application reads coordinates. Both use the same Biopython aligner and scoring rules, so this comparison tests interpretation of the alignment. Repeats may permit multiple equally good alignments.

Sources · evaluation/speed_results.md and evaluation/final_results.md

---

# Functional requirements
Research use only

The checklist uses the requirement IDs and scope in the project guide. A tick records implementation with supporting evidence. Partial identifies an unmet criterion. Deferred features fall outside the agreed release. Team approval is tracked separately.

| ID | Status | Requirement and supporting evidence |
| --- | --- | --- |
| FR-01 | ✓ | VCF and gzip upload, size limits and format errors. Jobs API and upload safety tests. |
| FR-02 | ✓ | Build detection and user confirmation. Ingestion tests and the browser upload flow. |
| FR-03 | ✓ | Configurable quality filtering. Unit tests and demo counts agree. The optional bcftools cross-check was unavailable locally. |
| FR-04 | ✓ | MyVariant annotation, VEP fallback and ClinVar join. Fixture tests cover annotation. Live coverage depends on source availability. |
| FR-05 | ✓ | Fixed research priority score and shortlist. Ranking tests and the hidden-label benchmark. |
| FR-06 | ✓ | Ranked paper retrieval with PMIDs. Paper tests and the source links in the saved job. |
| FR-07 | ✓ | Source-linked explanations. The saved-claim audit found valid IDs for every displayed claim. |
| FR-08 | Partial | The report citation test enforces evidence membership. The challenge set exposes remaining errors in meaning and attribution. |
| FR-09 | ✓ | Progress updates and retained event history. The browser test polls for a step change and reloads the page. |
| FR-10 | ✓ | Markdown and PDF reports. Report tests and the downloaded demo PDF cover evidence and the disclaimer. |
| FR-11 | ✓ | Job-scoped chat. Browser tests check a source link, saved replies and refusal of a treatment question. |
| FR-12 | ✓ | Consequence, frequency and chromosome charts. Summary statistics tests and the saved job agree with the table total. |
| FR-13 | ✓ | IGV.js shows the selected locus with 50 bases on either side. Browser tests check position, marker and zoom. |
| FR-14 | ✓ | FASTA identity and differences matched the reference pairs. |
| FR-15 | Deferred | FASTQ variant calling is a stretch goal. |
| FR-16 | Deferred | Reactome and CIViC integration is a stretch goal. |

The variant table and detail drawer support filtering, score inspection and links to source records. The offline walkthrough verifies the saved citation destination without opening the external site.

Sources · PROJECT_DOCUMENTATION.md §5, tests/e2e, tests/integration and tests/unit

---

# Platform and release checks
Research use only

## Security, reliability and offline use

| ID | Status | Requirement and supporting evidence |
| --- | --- | --- |
| X-01 | ✓ | Registration, login, logout and session cookies. Authentication API tests and account browser flow. |
| X-02 | ✓ | Dashboard and deletion. Browser job controls and API deletion tests cover jobs and uploaded files. |
| X-03 | ✓ | Ownership checks. Security and access tests deny another user access to a job. |
| X-04 | ✓ | Upload guards. Security tests cover file types, malformed headers and compression bombs. |
| X-05 | ✓ | Per-user limits for chat and running jobs. API limit tests exercise rejection paths. |
| X-06 | ✓ | Worker recovery. Queue and pipeline tests exercise saved progress and resumption. |
| X-07 | ✓ | Automatic upload removal after seven days. Cleanup integration tests exercise expiry. |
| X-08 | ✓ | Request and token accounting. Usage fields and the measured cold runs show both counters. |
| X-09 | ✓ | Research disclaimer. Browser checks and the exported demo document show the notice. |
| X-10 | ✓ | Saved job, cached chat and offline export. The browser test runs on an isolated network. A local video provides the fallback. |

## Operating limits

The offline path requires a previously built stack and a seeded job. It supports the saved analysis, prepared questions and downloads. New analysis, arbitrary model questions and opening external links depend on network access and provider availability.

## Recommendation

Use the ranking to decide what to inspect first. Read the original records before relying on a statement. Complete the independent claim review, check the presentation laptop and confirm free-provider availability before a live demonstration.

Sources · PROJECT_DOCUMENTATION.md §§5 and 14, tests/api, tests/security and tests/integration

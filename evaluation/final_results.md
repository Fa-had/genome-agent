# Final evaluation results (T-34, T-33)

Research use only. The score is a research priority score, not a clinical classification.
Measured on 2026-12-28, except where a row says otherwise. The target column is what we aimed for;
it is never a result. "None set" means that the project documents give no target.

## Non-functional table

| Measure | Measured result | Target (not a result) | Source |
| --- | --- | --- | --- |
| recall@20, ClinVar labels hidden | 0.567 | none set; 0.67 is the highest possible | [results.md](results.md) |
| recall@30, ClinVar labels hidden | 0.767 | none set | [results.md](results.md) |
| recall@20 / recall@30, with ClinVar (optimistic) | 0.667 / 1.000 | none set | [results.md](results.md) |
| Citation validity, shown claims | 894 of 894 (100.0%) | 100% | [verifier_results.md](verifier_results.md) |
| Verifier catch rate, injected wrong claims | 13 of 20 (65.0%) | none set | [verifier_results.md](verifier_results.md) |
| Verifier off: claims shown that it rejects | 12 of 82 (14.6%) | none set | [verifier_results.md](verifier_results.md) |
| Claim support, 50 claims, 2 people | **not measured yet** | none set | sheets not filled in yet |
| AI requests per job, cold | 15, 15 and 15 | at most 15 (hard limit) | [speed_results.md](speed_results.md) |
| AI tokens per job, cold, in / out | 29889 / 3137, 25271 / 2819, 25726 / 2601 | at most 60,000 in total (hard limit) | [speed_results.md](speed_results.md) |
| Speed, 100 variants, cold / warm | 162.2 s / 1.8 s | under 5 minutes | [speed_results.md](speed_results.md) |
| Speed, 1,000 variants, cold / warm | 434.7 s / 1.9 s | none set | [speed_results.md](speed_results.md) |
| Speed, 5,000 variants, cold / warm | 1149.6 s / 3.4 s | under 30 minutes | [speed_results.md](speed_results.md) |

## Ranking compared with simple baselines

| Ranking | recall@20 | recall@30 | precision@20 |
| --- | --- | --- | --- |
| our score, with ClinVar | 0.667 | 1.000 | 1.000 |
| our score, ClinVar hidden | 0.567 | 0.767 | 0.850 |
| CADD only | 0.667 | 0.833 | 1.000 |
| allele frequency only | 0.033 | 0.067 | 0.050 |

Without the ClinVar labels our score is not better than CADD alone on this benchmark.

## Catch rate by kind of error

| Kind of error | Rejected |
| --- | --- |
| wrong citation | 4 of 4 |
| wrong ClinVar fact | 5 of 5 |
| wrong variant | 2 of 3 |
| wrong number | 2 of 4 |
| wrong meaning | 0 of 4 |

The verifier was changed after this test, in T-37: it now also rejects broken and nonsense text. The same
20 claims were then checked again on 2026-12-28. The result is the same: 13 of 20, also for each kind.

## FASTA comparison (T-33, FR-14)

**Method.** `bio/fasta.py` makes a global alignment with Biopython's PairwiseAligner: match 2, mismatch
-1, first base of a gap -4, each next base -1. Identity is matches / alignment columns, so gap columns
count as different. The reference is a separate script, `scripts/make_fasta_reference.py`. It uses
Biopython 1.89 only and reads the differences from the printed rows, while our code reads them from the
coordinates. The 8 pairs are synthetic, with a fixed seed. Target (FR-14): identity % and the difference
list match the reference.

**Result.** 8 of 8 pairs match, in identity %, difference list and both aligned rows.

| Pair | Length A / B (bp) | Identity, ours | Identity, reference | Differences, ours / reference | Same list |
| --- | --- | --- | --- | --- | --- |
| identical | 300 / 300 | 100.00% | 100.00% | 0 / 0 | yes |
| short, mutated | 300 / 307 | 95.13% | 95.13% | 9 / 9 | yes |
| long, mutated | 3000 / 3011 | 94.10% | 94.10% | 72 / 72 | yes |
| repeat expansion | 360 / 420 | 85.71% | 85.71% | 1 / 1 | yes |
| run of one base | 11 / 10 | 90.91% | 90.91% | 1 / 1 | yes |
| unrelated | 120 / 90 | 44.17% | 44.17% | 48 / 48 | yes |
| ends missing | 300 / 265 | 88.33% | 88.33% | 2 / 2 | yes |
| unclear bases (IUPAC) | 12 / 12 | 83.33% | 83.33% | 2 / 2 | yes |

At the limit of 10,000 bp per sequence, one comparison took 1.7 to 2.9 s (3 runs, one laptop).
To check again: `uv run pytest -q tests/unit/test_fasta.py`.

## Exact AI model per job

All models are free. A job can use both, because the second one takes over when the first would wait.

| Job | Requests | groq (openai/gpt-oss-20b) | openrouter (nvidia/nemotron-3.5-super-vl:free) |
| --- | --- | --- | --- |
| 100 variants, cold | 15 | 5 answers | 10 answers |
| 1,000 variants, cold | 15 | 6 answers | 9 answers |
| 5,000 variants, cold | 15 | 7 answers | 8 answers |
| each warm job | 0 | saved answers | saved answers |

The live test used 45 AI requests in total.

## Limitations

- **The verifier checks sources, not meaning.** It finds wrong IDs and wrong ClinVar facts, but it
  missed all 4 claims that say the opposite of the paper or name the wrong disease. It also misses
  a number that is in the abstract but belongs to another gene.
- The catch rate depends on the mix of errors. The 20 claims were fixed before the test, but their
  author knew the verifier's rules. Quote the table by kind together with the 65.0%.
- Citation validity only says that the cited source was in the evidence, not that it supports the
  claim. Some of the 894 claims are repeats, from jobs that ran the same file.
- "Verifier off" was measured on the first AI answers that are still saved: 28 answers. A rejected
  claim is not always wrong, because the verifier also rejects what it can not check.
- The answer key of the ranking test comes from ClinVar, so the rows with ClinVar are optimistic.
  Equal scores at rank 20 are ordered by genome position.
- Each speed number is one run on one laptop and depends on the public servers that day.
- The warm jobs had no AI requests left in the test limit. A normal warm job may still ask for a few
  corrections, so it can be slower and use more than 0 requests.
- In the speed test 788 of 1000 and 3974 of 5000 variants got a CADD value.
- The FASTA reference uses the same Biopython aligner and scores as our code. It checks how we read the
  alignment, not the aligner itself. Repeats can have several equally good alignments; we show one.

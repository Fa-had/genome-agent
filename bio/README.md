# bio/

| Module         | What it does                                                                    | Task |
| -------------- | ------------------------------------------------------------------------------- | ---- |
| `keys.py`      | Canonical variant key, trimming, MyVariant IDs                                  | T-08 |
| `clinvar.py`   | Parse and load ClinVar (main + PAR file) into `clinvar_local`                   | T-08 |
| `demo.py`      | Build the 100-variant demo VCF from ClinVar                                     | T-08 |
| `benchmark.py` | AF-matched benchmark VCF and truth TSV from ClinVar                             | T-26 |
| `vcf.py`       | Safe VCF reading: errors with line numbers, gzip-bomb guard, multiallelic split | T-10 |
| `build.py`     | Detect GRCh37 / GRCh38                                                          | T-10 |
| `qc.py`        | QC filter (PASS, QUAL, DP) with stats                                           | T-10 |
| `fasta.py`     | Compare two DNA FASTA sequences with Biopython, up to 10,000 bp each            | T-33 |
| `reference.py` | Place and saved demo DNA for the genome view (position ± 50 bp)                 | T-35 |

## Using it in the pipeline (T-12)

```python
from bio.vcf import parse_vcf, VcfError
from bio.build import detect_build
from bio.qc import qc_filter

parsed = parse_vcf(path)                              # VcfError(code, message, line) on bad input
result = detect_build(parsed.header, parsed.variants) # build is None / needs_confirmation -> ask the user
passed, stats = qc_filter(parsed.variants, pass_only=True, min_qual=30, min_dp=10)
```

`VcfError.code` is already an API error code: `INVALID_VCF` (with `.line`), `FILE_TOO_LARGE`, `UNSUPPORTED_BUILD`.

Build detection checks VCF REF alleles against a small offline panel from UCSC. Shared rCRS
mitochondrial alleles cannot distinguish the two NCBI builds. An upload with legacy hg19 chrM
coordinates gets a warning about the different ClinVar reference.
[UCSC reference sequence API](https://genome.ucsc.edu/goldenpath/help/api.html) ·
[UCSC mitochondrial reference notes](https://genome.ucsc.edu/FAQ/FAQgenes.html)

## Rules

- QC equals `bcftools view -f PASS -i 'QUAL>=30 && FMT/DP[0]>=10'`: a missing FILTER, QUAL or DP fails.
  A QUAL or DP limit of 0 means "no check", so a missing value passes.
- Only SNVs and small indels (up to 50 bases) are kept. Symbolic, spanning and `N` alleles are skipped and counted in `parsed.skipped`.
- The pipeline also skips variants on contigs other than 1-22, X, Y and MT (`NT_`, `GL`, ...), with a warning.
- `carries_alt` says whether the sample's genotype contains that alt allele (`0/0` and `./.` do not).

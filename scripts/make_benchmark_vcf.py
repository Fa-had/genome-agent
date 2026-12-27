"""Build data/benchmark/benchmark_grch38.vcf and its truth TSV from public ClinVar (T-26).

  uv run python scripts/make_benchmark_vcf.py    # downloads ClinVar GRCh38 only if it is missing

Commit both generated files, never the ClinVar source. A new monthly ClinVar release changes the
picks, so do not regenerate casually: results from different versions are not comparable.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bio.benchmark import AF_BINS, af_bin, build_benchmark
from bio.clinvar import download


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clinvar", help="ClinVar GRCh38 VCF(.gz); downloaded if omitted")
    ap.add_argument("--out", default="data/benchmark/benchmark_grch38.vcf")
    ap.add_argument("--truth", default="data/benchmark/benchmark_grch38.truth.tsv")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    src = a.clinvar or download("GRCh38", "data/clinvar")
    chosen = build_benchmark(src, a.out, a.truth, a.seed)

    print(f"wrote {len(chosen)} variants to {a.out} and {a.truth}")
    counts = Counter((v.group, af_bin(v.record.af)) for v in chosen)
    for group in ("pathogenic", "matched_benign", "common_benign"):
        per_bin = {b: counts[group, b] for b in AF_BINS if counts[group, b]}
        print(f"  {group}: {sum(per_bin.values())} {per_bin}")


if __name__ == "__main__":
    main()

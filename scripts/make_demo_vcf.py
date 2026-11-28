"""Build data/sample/demo_grch38.vcf (~100 variants) from the public ClinVar GRCh38 file (T-08).

  uv run python scripts/load_clinvar.py --build GRCh38     # downloads data/clinvar/clinvar_GRCh38.vcf.gz
  uv run python scripts/make_demo_vcf.py                   # writes the demo VCF + truth TSV; commit both

Deterministic: the same ClinVar file and seed give the same demo. A new monthly ClinVar
release may change the picks, so commit the generated files and do not regenerate casually.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bio.clinvar import download  # noqa: E402
from bio.demo import build_demo  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clinvar", help="ClinVar GRCh38 VCF(.gz); downloaded if omitted")
    ap.add_argument("--out", default="data/sample/demo_grch38.vcf")
    ap.add_argument("--truth", default="data/sample/demo_grch38.truth.tsv")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    src = a.clinvar or download("GRCh38", "data/clinvar")
    n = build_demo(src, a.out, a.truth, a.seed)
    print(f"wrote {n} variants to {a.out} and {a.truth}")


if __name__ == "__main__":
    main()

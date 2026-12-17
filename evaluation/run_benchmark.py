"""Run the E-01 evaluation on the benchmark VCF and write evaluation/results.md.

  uv run python -m evaluation.run_benchmark

Offline: reads the VCF, truth TSV and MyVariant snapshot from data/benchmark/.
"""

import argparse
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any

from evaluation.benchmark_io import load_rows, read_annotations, read_truth
from evaluation.metrics import precision_at_k, recall_at_k
from evaluation.rankings import MODES, rank

DATA = Path("data/benchmark")
METRICS = (
    ("recall@20", recall_at_k, 20),
    ("recall@30", recall_at_k, 30),
    ("precision@20", precision_at_k, 20),
)


def evaluate(
    rows: Sequence[dict[str, Any]], positives: Collection[str]
) -> dict[str, dict[str, float]]:
    """Metric name -> value, for each ranking mode."""
    results = {}
    for mode in MODES:
        ranked = [row["key"] for row in rank(rows, mode)]
        results[mode] = {name: fn(ranked, positives, k) for name, fn, k in METRICS}
    return results


def coverage(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
    return {
        name: sum(row[name] is not None for row in rows)
        for name in ("gnomad_af", "cadd", "consequence")
    }


def render(
    results: dict[str, dict[str, float]], n_rows: int, n_pos: int, cov: dict[str, int]
) -> str:
    names = [name for name, _, _ in METRICS]
    lines = [
        "# E-01 evaluation results",
        "",
        "Research use only. Research priority score, not a clinical classification.",
        "",
        (
            f"Benchmark: {n_rows} variants, {n_pos} pathogenic positives. "
            f"recall@20 can be at most {min(20, n_pos) / n_pos:.2f} with {n_pos} positives."
        ),
        "",
        "| mode | " + " | ".join(names) + " |",
        "| --- | " + " | ".join("---" for _ in names) + " |",
    ]
    lines += [
        f"| {mode} | " + " | ".join(f"{results[mode][n]:.3f}" for n in names) + " |"
        for mode in results
    ]
    lines += [
        "",
        "Notes:",
        (
            "- `clinvar_on` is optimistic: the benchmark labels come from ClinVar, and the score "
            "reads the same ClinVar significance. `clinvar_off` is the fairer number."
        ),
        "- Ties break by chrom, pos, ref, alt (bio.prioritiser.tie_break_key).",
        (
            "- Annotation coverage (MyVariant snapshot, no VEP fallback): "
            f"gnomAD AF {cov['gnomad_af']}, CADD {cov['cadd']}, "
            f"consequence {cov['consequence']} of {n_rows}. Missing AF ranks as "
            "rarest in `af_only`; missing CADD ranks last in `cadd_only`."
        ),
        (
            "- `cadd_only` is not yet fair: MyVariant gives CADD mostly for coding variants, so "
            "having a CADD value at all favours them. CADD will be filled via VEP in T-34 "
            "before the final numbers."
        ),
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vcf", default=DATA / "benchmark_grch38.vcf")
    ap.add_argument("--truth", default=DATA / "benchmark_grch38.truth.tsv")
    ap.add_argument("--annotations", default=DATA / "benchmark_grch38.annotations.tsv")
    ap.add_argument("--out", default="evaluation/results.md")
    a = ap.parse_args()

    truth = read_truth(a.truth)
    rows = load_rows(a.vcf, truth, read_annotations(a.annotations))
    positives = {key for key, row in truth.items() if row["label"] == "pathogenic"}
    text = render(evaluate(rows, positives), len(rows), len(positives), coverage(rows))
    Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()

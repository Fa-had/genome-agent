"""Load the benchmark VCF, its truth TSV and the annotation snapshot into prioritiser rows."""

import csv
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from bio.vcf import parse_vcf

ANNOTATION_FIELDS = ("gene", "consequence", "hgvs", "gnomad_af", "sift", "polyphen", "cadd")
_NUMERIC = {"gnomad_af", "sift", "polyphen", "cadd"}


def _tsv(path: str | Path) -> Iterator[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        yield from csv.DictReader((line for line in fh if not line.startswith("#")), delimiter="\t")


def _by_key(path: str | Path) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for row in _tsv(path):
        if row["key"] in out:
            raise ValueError(f"duplicate key {row['key']} in {path}")
        out[row["key"]] = row
    return out


def read_truth(path: str | Path) -> dict[str, dict[str, str]]:
    return _by_key(path)


def read_annotations(path: str | Path) -> dict[str, dict[str, Any]]:
    """Snapshot rows by key; empty cells become None, scores become floats."""
    return {
        key: {
            name: (float(row[name]) if name in _NUMERIC else row[name]) if row[name] else None
            for name in ANNOTATION_FIELDS
        }
        for key, row in _by_key(path).items()
    }


def load_rows(
    vcf: str | Path, truth: dict[str, dict[str, str]], annotations: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """One row per VCF variant, shaped like the pipeline's variants + annotations join.

    ClinVar comes from the truth file, as the pipeline takes it from the local ClinVar table.
    """
    rows = []
    for v in parse_vcf(vcf).variants:
        if v.key not in truth:
            raise ValueError(f"{v.key} is in the VCF but not in the truth file")
        label = truth[v.key]
        rows.append(
            {
                "key": v.key,
                "chrom": v.chrom,
                "pos": v.pos,
                "ref": v.ref,
                "alt": v.alt,
                "qual": v.qual,
                **annotations.get(v.key, dict.fromkeys(ANNOTATION_FIELDS)),
                "clinvar_sig": label["clnsig"] or None,
                "clinvar_review": label["review_status"] or None,
            }
        )
    # A truth-only key would still count as a positive and quietly lower recall.
    if missing := sorted(truth.keys() - {row["key"] for row in rows}):
        raise ValueError(f"{len(missing)} truth keys are not in the VCF, e.g. {missing[0]}")
    return rows

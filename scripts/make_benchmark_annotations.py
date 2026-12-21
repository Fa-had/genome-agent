"""Snapshot MyVariant.info annotations for the benchmark VCF (E-01). One-off, live network.

  uv run python scripts/make_benchmark_annotations.py

Writes data/benchmark/benchmark_grch38.annotations.tsv, which evaluation/run_benchmark.py
reads, so the evaluation never calls an API. MyVariant only: no VEP fallback, so CADD and
consequence can be missing where the pipeline would have filled them from VEP. Commit the
snapshot; refetching changes results as MyVariant data is updated.
"""

import argparse
import csv
import sys
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bio.annotation import _myvariant  # same parsing as the pipeline's annotate step
from bio.keys import myvariant_id
from bio.vcf import parse_vcf
from evaluation.benchmark_io import ANNOTATION_FIELDS
from tools import myvariant


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--vcf", default="data/benchmark/benchmark_grch38.vcf")
    ap.add_argument("--out", default="data/benchmark/benchmark_grch38.annotations.tsv")
    a = ap.parse_args()

    variants = parse_vcf(a.vcf).variants
    ids = {v.key: myvariant_id(v.chrom, v.pos, v.ref, v.alt) for v in variants}
    hits: dict[str, dict] = {}
    for batch in batched(dict.fromkeys(ids.values()), myvariant.BATCH_SIZE):
        hits.update(myvariant.annotate(list(batch), "GRCh38"))

    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        fetched = datetime.now(UTC).date().isoformat()
        fh.write(f"# MyVariant.info hg38 snapshot, fetched {fetched}. Research use only.\n")
        writer = csv.writer(fh, delimiter="\t", lineterminator="\n")
        writer.writerow(("key", *ANNOTATION_FIELDS))
        for key, my_id in ids.items():
            values = _myvariant(hits.get(my_id, {}))
            writer.writerow(
                (key, *("" if values[f] is None else values[f] for f in ANNOTATION_FIELDS))
            )

    print(f"wrote {len(ids)} rows to {a.out}; {len(hits)} found in MyVariant")
    for name in ANNOTATION_FIELDS:
        found = sum(_myvariant(hits.get(i, {}))[name] is not None for i in ids.values())
        print(f"  {name}: {found}/{len(ids)}")


if __name__ == "__main__":
    main()

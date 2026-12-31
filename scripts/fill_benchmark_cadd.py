"""Fill the missing CADD values of the benchmark snapshot from Ensembl VEP (T-34). Live network, no AI.

  uv run python scripts/fill_benchmark_cadd.py

MyVariant gives CADD mostly for coding variants, which makes the CADD-only baseline unfair. The
pipeline asks VEP in that case, so this does the same. Only empty cadd cells are written: every
other value of the snapshot stays as it was. It can be run again to fill what VEP did not answer.
"""

import argparse
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path
from time import sleep

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bio.annotation import _vep  # same parsing as the pipeline's annotate step
from tools import vep

SNAPSHOT = "data/benchmark/benchmark_grch38.annotations.tsv"
# Smaller than the pipeline's 80: E-02 saw big CADD requests time out after 30 s.
BATCH_SIZE = 20
TRIES = 3


def _region(key: str) -> str:
    chrom, pos, ref, alt = key.split(":")
    return f"{chrom} {pos} . {ref} {alt} . . ."


def fetch_cadd(
    keys: list[str], annotate: Callable[[list[str], str], dict], pause: float = 1.0
) -> dict[str, float]:
    """CADD by variant key. A batch that keeps failing is left out, so its cells stay empty."""
    found = {}
    for batch in batched(keys, BATCH_SIZE):
        regions = {_region(key): key for key in batch}
        for attempt in range(1, TRIES + 1):
            try:
                hits = annotate(list(regions), "GRCh38")
                break
            except (OSError, ValueError) as exc:
                print(f"VEP try {attempt} of {TRIES} failed ({type(exc).__name__})", flush=True)
                sleep(pause * attempt)
        else:
            continue
        for region, key in regions.items():
            value = _vep(hits.get(region, {}), key.split(":")[3])["cadd"]
            if value is not None:
                found[key] = value
        sleep(pause / 5)
    return found


def missing_keys(text: str) -> list[str]:
    rows = [line.split("\t") for line in text.splitlines() if not line.startswith("#")]
    cadd = rows[0].index("cadd")
    return [row[0] for row in rows[1:] if not row[cadd]]


def fill(text: str, values: dict[str, float], fetched: str) -> str:
    """The snapshot text with the empty cadd cells of `values` filled and the source noted."""
    lines = text.splitlines()
    header = next(i for i, line in enumerate(lines) if not line.startswith("#"))
    cadd = lines[header].split("\t").index("cadd")
    filled = 0
    for i in range(header + 1, len(lines)):
        cells = lines[i].split("\t")
        if not cells[cadd] and cells[0] in values:
            cells[cadd] = str(values[cells[0]])
            lines[i] = "\t".join(cells)
            filled += 1
    if filled:
        note = f"# {filled} empty cadd cells filled from Ensembl VEP (GRCh38), fetched {fetched}."
        lines.insert(header, note)
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", type=Path, default=Path(SNAPSHOT))
    a = ap.parse_args()
    text = a.snapshot.read_text(encoding="utf-8")
    keys = missing_keys(text)
    values = fetch_cadd(keys, vep.annotate)
    today = datetime.now(UTC).date().isoformat()
    a.snapshot.write_text(fill(text, values, today), encoding="utf-8", newline="\n")
    print(f"filled {len(values)} of {len(keys)} missing CADD values")


if __name__ == "__main__":
    main()

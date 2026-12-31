"""The reference DNA around a variant, for the genome view in the drawer (FR-13)."""

import csv
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from bio.build import GRCH37_LENGTHS, GRCH38_LENGTHS

FLANK = 50  # bases on each side
MT_LENGTH = 16569
DEMO_FILE = Path(__file__).resolve().parent.parent / "data" / "sample" / "demo_grch38.reference.tsv"
_LENGTHS = {
    "GRCh37": {**GRCH37_LENGTHS, "MT": MT_LENGTH},
    "GRCh38": {**GRCH38_LENGTHS, "MT": MT_LENGTH},
}


class Window(NamedTuple):
    """Positions are 1-based and both ends are included."""

    build: str
    chrom: str
    start: int
    end: int
    chrom_length: int


def window(build: str | None, chrom: str, pos: int) -> Window | None:
    """pos +/- 50 bp, cut at the ends of the chromosome. None if the place is not in the build."""
    length = _LENGTHS.get(build or "", {}).get(chrom)
    if length is None or not 1 <= pos <= length:
        return None
    return Window(build, chrom, max(1, pos - FLANK), min(length, pos + FLANK), length)


def matches(place: Window, dna: str, pos: int, ref: str) -> bool:
    """Is the file's REF in the DNA at pos? A long REF may run past the end of the window."""
    part = dna[pos - place.start :][: len(ref)]
    return part == ref.upper()[: len(part)]


@lru_cache(maxsize=1)
def _demo() -> dict[tuple[str, int, int], str]:
    with DEMO_FILE.open(encoding="utf-8") as file:
        rows = csv.DictReader(file, delimiter="\t")
        return {(r["chrom"], int(r["start"]), int(r["end"])): r["dna"] for r in rows}


def demo_sequence(place: Window) -> str | None:
    """Saved DNA for the variants of the demo VCF, so the demo needs no internet."""
    if place.build != "GRCh38":
        return None
    return _demo().get((place.chrom, place.start, place.end))

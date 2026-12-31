"""Save the reference DNA around every demo variant (T-35), so the demo needs no internet.

  uv run python scripts/make_demo_reference.py     # about 2 minutes; commit the file it writes

Run it again only when data/sample/demo_grch38.vcf changes. Source: the free UCSC API.
"""

import csv
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bio.reference import DEMO_FILE, matches, window
from bio.vcf import parse_vcf
from tools import ucsc


def main() -> None:
    rows = {}
    for v in parse_vcf(ROOT / "data" / "sample" / "demo_grch38.vcf").variants:
        place = window("GRCh38", v.chrom, v.pos)
        if place is None:
            raise SystemExit(f"{v.chrom}:{v.pos} is not in GRCh38")
        dna = ucsc.sequence("GRCh38", v.chrom, place.start, place.end)
        if not matches(place, dna, v.pos, v.ref):
            raise SystemExit(f"{v.chrom}:{v.pos} {v.ref} is not what UCSC has there")
        rows[place.chrom, place.start, place.end] = dna
        time.sleep(1)  # UCSC asks for at most one request per second
    with DEMO_FILE.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, delimiter="\t", lineterminator="\n")
        writer.writerow(["chrom", "start", "end", "dna"])
        writer.writerows([*place, dna] for place, dna in rows.items())
    print(f"wrote {len(rows)} places to {DEMO_FILE}")


if __name__ == "__main__":
    main()

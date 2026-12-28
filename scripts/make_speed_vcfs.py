"""Make the VCF files of the speed test (T-34): 100, 1,000 and 5,000 variants, GRCh38.

  uv run python scripts/make_speed_vcfs.py

Each file has the same 10 pathogenic variants of the benchmark, so the shortlist gives the AI step
a full load at every size. The rest is a random sample (fixed seed) of the public genome HG001
from Genome in a Bottle. The small files are part of the larger ones. Not committed: *.vcf is
ignored and the source (126 MB) is stable. Research use only.
"""

import argparse
import csv
import gzip
import heapq
import random
from collections.abc import Iterable
from pathlib import Path
from urllib.request import urlopen

SOURCE = (
    "https://ftp-trace.ncbi.nlm.nih.gov/ReferenceSamples/giab/release/NA12878_HG001/"
    "NISTv4.2.1/GRCh38/HG001_GRCh38_1_22_v4.2.1_benchmark.vcf.gz"
)
BENCHMARK = Path("data/benchmark")
SIZES = (100, 1_000, 5_000)
PATHOGENIC = 10  # the default shortlist size
SEED = 42
Record = tuple[str, int, str, str, str]  # chrom, pos, ref, alt, DP


def parse(line: str) -> Record | None:
    """A record that passes the default QC and is one SNV or small indel, else None."""
    chrom, pos, _, ref, alt, qual, status, _, names, sample = line.rstrip("\n").split("\t")[:10]
    depth = dict(zip(names.split(":"), sample.split(":"), strict=False)).get("DP", "")
    if set(ref + alt) - set("ACGT") or max(len(ref), len(alt)) > 50:
        return None  # also several ALT alleles: they would change the number of variants
    if status != "PASS" or float(qual) < 30 or not depth.isdigit() or int(depth) < 10:
        return None
    return chrom.removeprefix("chr"), int(pos), ref, alt, depth


def sample(lines: Iterable[str], count: int, seed: int = SEED) -> list[Record]:
    """`count` random records in random order, so the first n are a random sample, too."""
    rng = random.Random(seed)
    best: list[tuple[float, Record]] = []  # a heap with the largest draw on top
    for line in lines:
        if line.startswith("#"):
            continue
        draw = -rng.random()
        if len(best) == count and draw < best[0][0]:
            continue
        if record := parse(line):
            (heapq.heappush if len(best) < count else heapq.heappushpop)(best, (draw, record))
    return [record for _, record in sorted(best, reverse=True)]


def pathogenic(folder: Path, count: int, seed: int = SEED) -> list[Record]:
    with open(folder / "benchmark_grch38.truth.tsv", encoding="utf-8", newline="") as fh:
        rows = csv.DictReader((line for line in fh if not line.startswith("#")), delimiter="\t")
        keys = sorted(row["key"] for row in rows if row["label"] == "pathogenic")
    picked = random.Random(seed).sample(keys, count)
    return [(c, int(pos), ref, alt, "40") for c, pos, ref, alt in (key.split(":") for key in picked)]


def write(path: Path, header: list[str], records: list[Record]) -> None:
    order = {str(n): n for n in range(1, 23)} | {"X": 23, "Y": 24, "M": 25}
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.writelines(header)
        fh.writelines(
            f"{chrom}\t{pos}\t.\t{ref}\t{alt}\t50\tPASS\t.\tGT:DP\t0/1:{depth}\n"
            for chrom, pos, ref, alt, depth in sorted(
                records, key=lambda r: (order[r[0]], *r[1:4])
            )
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=SOURCE, help="URL or path of the HG001 VCF")
    ap.add_argument("--out", type=Path, default=Path("data/speed"))
    a = ap.parse_args()
    known = pathogenic(BENCHMARK, PATHOGENIC)
    with open(BENCHMARK / "benchmark_grch38.vcf", encoding="utf-8") as fh:
        header = [line for line in fh if line.startswith(("##fileformat", "##contig"))]
    header += [
        "##source=T-34 speed test: GIAB HG001 v4.2.1 plus 10 ClinVar pathogenic variants\n",
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n',
        '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Read depth">\n',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSAMPLE\n",
    ]
    source = a.source if a.source.startswith("https://") else Path(a.source).resolve().as_uri()
    with urlopen(source, timeout=60) as raw, gzip.open(raw, "rt", encoding="utf-8") as lines:
        others = sample(lines, max(SIZES))
    others = [record for record in others if record[:4] not in {k[:4] for k in known}]
    a.out.mkdir(parents=True, exist_ok=True)
    for size in SIZES:
        write(a.out / f"speed_{size}.vcf", header, known + others[: size - PATHOGENIC])
        print(f"wrote {a.out / f'speed_{size}.vcf'}")


if __name__ == "__main__":
    main()

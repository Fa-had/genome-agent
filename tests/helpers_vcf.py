"""Helpers to write small VCF files in tests."""

from pathlib import Path

HEADER_META = ["##fileformat=VCFv4.2", '##FILTER=<ID=PASS,Description="ok">']
COLS = "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1"


def write_vcf(path: Path, rows: list[str], meta: list[str] | None = None, cols: str = COLS) -> Path:
    path.write_text("\n".join([*(HEADER_META if meta is None else meta), cols, *rows]) + "\n")
    return path


def row(
    chrom="1",
    pos=100,
    ref="A",
    alt="G",
    qual="50",
    flt="PASS",
    info=".",
    fmt="GT:DP",
    sample="0/1:20",
    name=".",
):
    return "\t".join([chrom, str(pos), name, ref, alt, qual, flt, info, fmt, sample])

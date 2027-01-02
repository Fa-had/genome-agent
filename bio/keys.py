"""Variant keys and ID conversion (T-08).

One canonical key per variant, "<chrom>:<pos>:<ref>:<alt>", used everywhere: DB rows,
ClinVar joins, shortlist, claims. Chromosome has no "chr" prefix; alleles are upper case
and trimmed to the minimal VCF form (an anchor base is kept for indels).

Limit: trimming does NOT left-align against the reference genome, so two files that write
the same indel at different positions can still differ (edge cases: T-21).
"""
import re

PRIMARY_CHROMS = [*(str(i) for i in range(1, 23)), "X", "Y", "MT"]
# RefSeq names of the human chromosomes, e.g. NC_000023.11 (the version depends on the build).
_REFSEQ = re.compile(r"^NC_(?:0000(0[1-9]|1\d|2[0-4])|(012920))(?:\.\d+)?$", re.IGNORECASE)
_BASES = re.compile(r"^[ACGT]+$")


def normalize_chrom(chrom: str) -> str:
    """'chr1' -> '1', 'chrM'/'M'/'MT' -> 'MT', 'chrx' -> 'X', 'NC_000023.11' -> 'X'.
    Other names are kept as given."""
    c = chrom.strip()
    if c.lower().startswith("chr"):
        c = c[3:]
    if match := _REFSEQ.match(c):
        return "MT" if match[2] else PRIMARY_CHROMS[int(match[1]) - 1]
    up = c.upper()
    if up in ("M", "MT"):
        return "MT"
    if up in ("X", "Y"):
        return up
    return c


def is_small_variant(ref: str, alt: str, max_len: int = 50) -> bool:
    """SNV or small indel with plain A/C/G/T alleles (no symbolic, spanning or N alleles)."""
    ref, alt = ref.upper(), alt.upper()
    return bool(_BASES.match(ref) and _BASES.match(alt)) and max(len(ref), len(alt)) <= max_len


def trim_alleles(pos: int, ref: str, alt: str) -> tuple[int, str, str]:
    """Remove the common suffix, then the common prefix, keeping at least 1 base each."""
    ref, alt = ref.upper(), alt.upper()
    while len(ref) > 1 and len(alt) > 1 and ref[-1] == alt[-1]:
        ref, alt = ref[:-1], alt[:-1]
    while len(ref) > 1 and len(alt) > 1 and ref[0] == alt[0]:
        ref, alt, pos = ref[1:], alt[1:], pos + 1
    return pos, ref, alt


def make_key(chrom: str, pos: int, ref: str, alt: str) -> str:
    if not is_small_variant(ref, alt, max_len=10_000):
        raise ValueError(f"unsupported alleles {ref!r}>{alt!r} (symbolic, spanning or N)")
    if ref.upper() == alt.upper():
        raise ValueError("ref equals alt")
    pos, ref, alt = trim_alleles(pos, ref, alt)
    return f"{normalize_chrom(chrom)}:{pos}:{ref}:{alt}"


def parse_key(key: str) -> tuple[str, int, str, str]:
    chrom, pos, ref, alt = key.split(":")
    return chrom, int(pos), ref, alt


def variant_type(ref: str, alt: str) -> str:
    """For TRIMMED alleles: snv | mnv | deletion | insertion | delins."""
    if len(ref) == 1 and len(alt) == 1:
        return "snv"
    if len(ref) == len(alt):
        return "mnv"
    if len(ref) > len(alt) and ref.startswith(alt):
        return "deletion"
    if len(alt) > len(ref) and alt.startswith(ref):
        return "insertion"
    return "delins"


def myvariant_id(chrom: str, pos: int, ref: str, alt: str) -> str:
    """HGVS-style genomic ID that MyVariant.info accepts, e.g. chr7:g.140453136A>T.

    Send assembly=hg38 for GRCh38 (MyVariant defaults to hg19).
    """
    pos, ref, alt = trim_alleles(pos, ref, alt)
    c = "chr" + normalize_chrom(chrom)
    kind = variant_type(ref, alt)
    if kind == "snv":
        return f"{c}:g.{pos}{ref}>{alt}"
    if kind == "deletion":
        start, end = pos + 1, pos + len(ref) - 1  # the anchor base stays
        return f"{c}:g.{start}del" if start == end else f"{c}:g.{start}_{end}del"
    if kind == "insertion":
        return f"{c}:g.{pos}_{pos + 1}ins{alt[1:]}"
    end = pos + len(ref) - 1
    return f"{c}:g.{pos}delins{alt}" if end == pos else f"{c}:g.{pos}_{end}delins{alt}"

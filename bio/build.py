"""Genome build detection (FR-02): GRCh37 or GRCh38.

Evidence, strongest first: contig lengths in the header, then the ##reference tag, then
positions that only fit one build. If none decides, build is None and the user must confirm.
B-01 adds a reference-allele check on top of this.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from bio.keys import PRIMARY_CHROMS, normalize_chrom
from bio.vcf import Variant, VcfError, VcfHeader

# Primary assembly contig lengths (MT is left out: its length differs between pipelines).
GRCH38_LENGTHS = {
    "1": 248956422,
    "2": 242193529,
    "3": 198295559,
    "4": 190214555,
    "5": 181538259,
    "6": 170805979,
    "7": 159345973,
    "8": 145138636,
    "9": 138394717,
    "10": 133797422,
    "11": 135086622,
    "12": 133275309,
    "13": 114364328,
    "14": 107043718,
    "15": 101991189,
    "16": 90338345,
    "17": 83257441,
    "18": 80373285,
    "19": 58617616,
    "20": 64444167,
    "21": 46709983,
    "22": 50818468,
    "X": 156040895,
    "Y": 57227415,
}
GRCH37_LENGTHS = {
    "1": 249250621,
    "2": 243199373,
    "3": 198022430,
    "4": 191154276,
    "5": 180915260,
    "6": 171115067,
    "7": 159138663,
    "8": 146364022,
    "9": 141213431,
    "10": 135534747,
    "11": 135006516,
    "12": 133851895,
    "13": 115169878,
    "14": 107349540,
    "15": 102531392,
    "16": 90354753,
    "17": 81195210,
    "18": 78077248,
    "19": 59128983,
    "20": 63025520,
    "21": 48129895,
    "22": 51304566,
    "X": 155270560,
    "Y": 59373566,
}
_TABLES = {"GRCh37": GRCH37_LENGTHS, "GRCh38": GRCH38_LENGTHS}

# Alternate, decoy, unplaced and mitochondrial contigs are allowed and ignored here.
_ALT_CONTIG = re.compile(
    r"(^(GL|KI|JH|NC_|NT_|NW_|HLA|hs37d5|EBV|Un_)|_(alt|random|decoy|fix)\b|_(alt|random|decoy|fix)$)",
    re.IGNORECASE,
)
_TAG_38 = re.compile(r"grch38|hg38|hs38", re.IGNORECASE)
_TAG_37 = re.compile(r"grch37|hg19|b37|hs37|human_g1k_v37", re.IGNORECASE)


@dataclass
class BuildResult:
    build: str | None  # "GRCh37", "GRCh38" or None when the data cannot tell
    method: str  # header_lengths | reference_tag | position_range | none
    confidence: str  # high | medium | none
    needs_confirmation: bool  # True: ask the user to confirm the build
    evidence: str
    warnings: list[str] = field(default_factory=list)


def is_known_contig(name: str) -> bool:
    n = normalize_chrom(name)
    return n in PRIMARY_CHROMS or bool(_ALT_CONTIG.search(n))


def _fits(build: str, chrom: str, pos: int) -> bool | None:
    length = _TABLES[build].get(chrom)
    return None if length is None else pos <= length


def detect_build(header: VcfHeader, variants: Iterable[Variant]) -> BuildResult:
    """Raises VcfError("UNSUPPORTED_BUILD") for contigs or positions that fit neither build."""
    variants = list(variants)

    unknown = sorted(
        {c for c in [*header.contigs, *(v.chrom for v in variants)] if not is_known_contig(c)}
    )
    if unknown:
        raise VcfError(
            "UNSUPPORTED_BUILD",
            "unknown contigs (only human GRCh37 / GRCh38 are supported): " + ", ".join(unknown[:5]),
        )

    # positions beyond the end of the longest known version of the chromosome
    for v in variants:
        longest = max(GRCH37_LENGTHS.get(v.chrom, 0), GRCH38_LENGTHS.get(v.chrom, 0))
        if longest and v.pos > longest:
            raise VcfError(
                "UNSUPPORTED_BUILD",
                f"position {v.pos} is beyond the end of chromosome {v.chrom} in GRCh37 and GRCh38",
                v.line,
            )

    result = (
        _from_header_lengths(header) or _from_reference_tag(header) or _from_positions(variants)
    )
    if result is None:
        return BuildResult(
            None,
            "none",
            "none",
            True,
            "no contig lengths, no ##reference tag and no position that only fits one build",
        )

    # sanity check: a declared build must contain every variant position
    if result.build:
        outside = sum(1 for v in variants if _fits(result.build, v.chrom, v.pos) is False)
        if outside:
            result.warnings.append(
                f"{outside} positions are beyond the end of their chromosome in {result.build}"
            )
            result.needs_confirmation = True
    return result


def _from_header_lengths(header: VcfHeader) -> BuildResult | None:
    m = {"GRCh37": [], "GRCh38": []}
    mismatch = []
    for chrom, length in header.contigs.items():
        if chrom not in GRCH38_LENGTHS:
            continue
        hits = [b for b, t in _TABLES.items() if t[chrom] == length]
        if hits:
            m[hits[0]].append(chrom)
        else:
            mismatch.append(f"{chrom}={length}")
    n37, n38 = len(m["GRCh37"]), len(m["GRCh38"])
    if n37 == 0 and n38 == 0:
        if mismatch:
            raise VcfError(
                "UNSUPPORTED_BUILD",
                "contig lengths match neither GRCh37 nor GRCh38 (" + ", ".join(mismatch[:3]) + ")",
            )
        return None  # header has no usable lengths
    warnings = [f"contig lengths match no build: {', '.join(mismatch[:3])}"] if mismatch else []
    if n37 and n38:
        return BuildResult(
            None,
            "header_lengths",
            "none",
            True,
            f"header lengths match both builds ({n37} for GRCh37, {n38} for GRCh38)",
            warnings,
        )
    build = "GRCh38" if n38 else "GRCh37"
    return BuildResult(
        build,
        "header_lengths",
        "high",
        False,
        f"{max(n37, n38)} contig lengths in the header match {build}",
        warnings,
    )


def _from_reference_tag(header: VcfHeader) -> BuildResult | None:
    ref = header.reference or ""
    is38, is37 = bool(_TAG_38.search(ref)), bool(_TAG_37.search(ref))
    if is38 == is37:
        return None
    build = "GRCh38" if is38 else "GRCh37"
    return BuildResult(build, "reference_tag", "medium", False, f"##reference says {ref!r}")


def _from_positions(variants: list[Variant]) -> BuildResult | None:
    only37 = only38 = 0
    for v in variants:
        f37, f38 = _fits("GRCh37", v.chrom, v.pos), _fits("GRCh38", v.chrom, v.pos)
        if f37 is None or f38 is None:
            continue
        if f37 and not f38:
            only37 += 1
        elif f38 and not f37:
            only38 += 1
    if only37 and not only38:
        return BuildResult(
            "GRCh37",
            "position_range",
            "medium",
            True,
            f"{only37} positions are beyond the end of the chromosome in GRCh38",
        )
    if only38 and not only37:
        return BuildResult(
            "GRCh38",
            "position_range",
            "medium",
            True,
            f"{only38} positions are beyond the end of the chromosome in GRCh37",
        )
    return None

"""Genome build detection (FR-02): GRCh37 or GRCh38.

Evidence, strongest first: contig lengths in the header, then the ##reference tag, then
positions that only fit one build. Known REF alleles corroborate or challenge those signals.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from bio.keys import PRIMARY_CHROMS, normalize_chrom
from bio.vcf import Variant, VcfError, VcfHeader, parse_vcf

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

# REF at the same 1-based coordinate in hg19 and hg38, respectively.
# Nuclear sites near common dbSNP variants, verified using UCSC getData/sequence.
# chrM pairs compare legacy hg19 NC_001807 with rCRS NC_012920.1 (both NCBI builds).
_REF_SITES = {
    ("1", 11796321): ("T", "G"),
    ("1", 11856378): ("G", "T"),
    ("1", 169549811): ("G", "C"),
    ("10", 112998590): ("G", "C"),
    ("10", 114758349): ("C", "T"),
    ("11", 5227002): ("A", "T"),
    ("19", 44908684): ("G", "T"),
    ("19", 44908822): ("A", "C"),
    ("19", 45411941): ("T", "C"),
    ("19", 45412079): ("C", "T"),
    ("MT", 73): ("G", "A"),
    ("MT", 150): ("T", "C"),
    ("MT", 195): ("C", "T"),
    ("MT", 263): ("G", "A"),
}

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


@dataclass
class _BuildEvidence:
    outside: dict[str, int] = field(default_factory=lambda: dict.fromkeys(_TABLES, 0))
    bases: dict[tuple[str, int], set[str]] = field(default_factory=dict)

    def record(self, chrom: str, pos: int, ref: str, line: int | None) -> None:
        _check_contig(chrom)
        fits = {build: _fits(build, chrom, pos) for build in _TABLES}
        if all(value is False for value in fits.values()):
            raise VcfError(
                "UNSUPPORTED_BUILD",
                f"position {pos} is beyond the end of chromosome {chrom} in GRCh37 and GRCh38",
                line,
            )
        for build, value in fits.items():
            self.outside[build] += value is False
        site = chrom, pos
        if site in _REF_SITES and ref[:1] in {"A", "C", "G", "T"}:
            self.bases.setdefault(site, set()).add(ref[0])


def _check_contig(chrom: str) -> None:
    if not is_known_contig(chrom):
        raise VcfError(
            "UNSUPPORTED_BUILD",
            f"unknown contig (only human GRCh37 / GRCh38 are supported): {chrom}",
        )


def inspect_build(path: Path, confirmed_build: str | None = None) -> BuildResult:
    """Validate an upload and check its build without retaining its variants."""
    evidence = _BuildEvidence()
    parsed = parse_vcf(path, keep=False, on_record=evidence.record)
    if not parsed.n_records:
        raise VcfError("INVALID_VCF", "the file has no variant records")
    return _decide_build(parsed.header, evidence, confirmed_build)


def detect_build(
    header: VcfHeader, variants: Iterable[Variant], confirmed_build: str | None = None,
) -> BuildResult:
    """Raises VcfError("UNSUPPORTED_BUILD") for contigs or positions that fit neither build."""
    evidence = _BuildEvidence()
    for variant in variants:
        evidence.record(variant.chrom, variant.pos, variant.ref, variant.line)
    return _decide_build(header, evidence, confirmed_build)


def _decide_build(
    header: VcfHeader, evidence: _BuildEvidence, confirmed_build: str | None,
) -> BuildResult:
    for chrom in header.contigs:
        _check_contig(chrom)

    result = (
        _from_header_lengths(header) or _from_reference_tag(header)
        or _from_positions(evidence.outside["GRCh38"], evidence.outside["GRCh37"])
        or BuildResult(None, "none", "none", True, "no build-specific header or position evidence")
    )
    votes: set[str] = set()
    unmatched = False
    legacy_mt = header.contigs.get("MT") == 16_571
    for site, bases in evidence.bases.items():
        ref37, ref38 = _REF_SITES[site]
        unmatched |= bool(bases - {ref37, ref38})
        if site[0] == "MT":
            legacy_mt |= ref37 in bases
        else:
            if ref37 in bases:
                votes.add("GRCh37")
            if ref38 in bases:
                votes.add("GRCh38")

    if len(votes) > 1 or (votes and result.build and result.build not in votes):
        result.warnings.append("Reference alleles conflict with the suggested build or with each other.")
        result.build, result.confidence, result.needs_confirmation = None, "none", True
    elif len(votes) == 1 and result.method == "none":
        result = BuildResult(
            votes.pop(), "reference_alleles", "medium", True, "REF alleles match known sites"
        )
    elif votes and result.build:
        result.evidence += "; REF alleles match known sites"

    if legacy_mt:
        result.warnings.append("Legacy hg19 chrM coordinates differ from the ClinVar rCRS reference.")
        result.needs_confirmation = True
    if unmatched:
        result.warnings.append("Some known sites have REF alleles that match neither reference.")
        result.needs_confirmation = True
    if confirmed_build:
        if confirmed_build not in _TABLES or evidence.outside[confirmed_build]:
            raise VcfError("UNSUPPORTED_BUILD", f"variant positions do not fit {confirmed_build}")
        return BuildResult(
            confirmed_build, "user_confirmation", result.confidence, False,
            f"User confirmed {confirmed_build}", result.warnings,
        )

    # sanity check: a declared build must contain every variant position
    if result.build:
        outside = evidence.outside[result.build]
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


def _from_positions(only37: int, only38: int) -> BuildResult | None:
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

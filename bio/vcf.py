"""VCF reading for the pipeline (T-10): validation with line numbers, multiallelic split.

Pure Python on purpose: errors must name the bad line (FR-01 INVALID_VCF), the gzip bomb
guard (X-04) needs control of how much is decompressed, and files are small (50 MB max).
Only SNVs and small indels are kept; everything else is counted in `skipped`, not an error.
"""

import gzip
import math
import re
import zlib
from collections import Counter, deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from bio.keys import is_small_variant, make_key, normalize_chrom

MAX_INT = 2_147_483_647  # the largest number a Postgres integer column can hold
MAX_LINE_CHARS = 1_000_000  # one VCF line; guards against a "bomb" made of one huge line

_COLUMNS = ["#CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO"]
_REF = re.compile(r"^[ACGTNacgtn]+$")
_ALT_BASES = re.compile(r"^[ACGTNacgtn]+$")
_ALT_OTHER = re.compile(
    r"^(\*|<[^<>\s]+>|[ACGTNacgtn]*[\[\]]\S+[\[\]][ACGTNacgtn]*)$"
)  # *, <DEL>, breakends
_INFO_DP = re.compile(r"(?:^|;)DP=(\d+)(?:;|$)")


class VcfError(Exception):
    """code is one of the API error codes: INVALID_VCF, FILE_TOO_LARGE, UNSUPPORTED_BUILD."""

    def __init__(self, code: str, message: str, line: int | None = None):
        self.code, self.message, self.line = code, message, line
        super().__init__(f"{code}: {message}" + (f" (line {line})" if line else ""))


@dataclass
class VcfHeader:
    fileformat: str | None = None
    reference: str | None = None
    contigs: dict[str, int] = field(default_factory=dict)  # normalized name -> length
    columns: list[str] = field(default_factory=list)
    samples: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Variant:
    line: int  # line in the file, for error messages and debugging
    chrom: str  # normalized: no "chr" prefix
    pos: int
    ref: str  # as written in the file (upper case)
    alt: str  # ONE alt allele: multiallelic records are split
    key: str  # canonical key, see bio.keys
    allele_index: int  # 1-based index of this alt in the original ALT column (matches GT numbers)
    n_alts: int  # alt alleles in the original record
    qual: float | None
    filter: str | None  # "PASS", a filter name, or None when the column is "."
    dp: int | None  # first sample FORMAT/DP, else INFO/DP
    gt: str | None  # first sample genotype as written
    carries_alt: bool | None  # does the first sample's GT contain this allele? None if no GT
    rsid: str | None = None  # from the ID column


@dataclass
class ParsedVcf:
    header: VcfHeader
    variants: list[Variant]
    n_records: int
    skipped: dict[str, int]  # reason -> alt alleles skipped (symbolic, too long, ...)


# ---- upload checks and safe reading ---------------------------------------------------------


def is_gzip(path: str | Path) -> bool:
    with open(path, "rb") as fh:
        return fh.read(2) == b"\x1f\x8b"


def check_upload_file(path: str | Path, filename: str) -> None:
    """X-04: extension and header (magic bytes) must agree and the file must look like a VCF."""
    name = filename.lower()
    if not name.endswith((".vcf", ".vcf.gz")):
        raise VcfError("INVALID_VCF", "file must be .vcf or .vcf.gz")
    gz = is_gzip(path)
    if name.endswith(".gz") and not gz:
        raise VcfError("INVALID_VCF", "file is named .gz but is not gzip data")
    if not name.endswith(".gz") and gz:
        raise VcfError("INVALID_VCF", "file is gzip data but is not named .vcf.gz")
    lines = iter_lines(path)
    _, first = next(lines, (0, None))
    if first is None:
        raise VcfError("INVALID_VCF", "file is empty")
    if not first.startswith("##fileformat=VCF"):
        raise VcfError("INVALID_VCF", "first line must start with ##fileformat=VCF", 1)
    # Reading to the end applies the size limits in seconds. Parsing a file of 5 million lines
    # first takes more than half a minute, only to refuse it then.
    deque(lines, maxlen=0)


def iter_lines(
    path: str | Path,
    max_bytes: int | None = None,
    max_lines: int | None = None,
) -> Iterator[tuple[int, str]]:
    """Yield (line number, text). gzip is read as a stream and stopped at the limits (X-04).

    None means the limit from the settings (MAX_DECOMPRESSED_MB, MAX_DECOMPRESSED_LINES).
    """
    if max_bytes is None:
        max_bytes = int(settings.max_decompressed_mb * 1024 * 1024)
    if max_lines is None:
        max_lines = settings.max_decompressed_lines
    opener = gzip.open if is_gzip(path) else open
    total = 0
    try:
        with opener(path, "rt", encoding="utf-8") as fh:
            n = 0
            while True:
                line = fh.readline(MAX_LINE_CHARS + 1)
                if not line:
                    return
                n += 1
                if len(line) > MAX_LINE_CHARS and not line.endswith("\n"):
                    raise VcfError(
                        "INVALID_VCF", f"line longer than {MAX_LINE_CHARS} characters", n
                    )
                if "\0" in line:  # Postgres cannot store it in a text column
                    raise VcfError("INVALID_VCF", "line contains a NUL character", n)
                total += len(line)
                if n > max_lines:
                    raise VcfError(
                        "FILE_TOO_LARGE", f"The file has more than {max_lines:,} lines after decompression", n
                    )
                if total > max_bytes:
                    raise VcfError(
                        "FILE_TOO_LARGE",
                        f"The file is larger than {max_bytes / 1024**2:g} MB after decompression",
                        n,
                    )
                yield n, line.rstrip("\r\n")
    except UnicodeDecodeError:
        raise VcfError("INVALID_VCF", "file is not valid UTF-8 text") from None
    except zlib.error:
        raise VcfError("INVALID_VCF", "the .gz file is damaged and cannot be unpacked") from None
    except (OSError, EOFError) as exc:  # includes gzip.BadGzipFile
        raise VcfError("INVALID_VCF", f"cannot read file: {exc}") from None


# ---- parsing ---------------------------------------------------------------------------------


def _meta(line: str, header: VcfHeader) -> None:
    if line.startswith("##fileformat="):
        header.fileformat = line.split("=", 1)[1]
    elif line.startswith("##reference="):
        header.reference = line.split("=", 1)[1]
    elif line.startswith("##contig=<"):
        pairs = dict(
            p.split("=", 1) for p in line[len("##contig=<") :].rstrip(">").split(",") if "=" in p
        )
        length = pairs.get("length", "")
        if "ID" in pairs and length.isdecimal() and len(length) <= 10:
            header.contigs[normalize_chrom(pairs["ID"])] = int(pairs["length"])


def _columns(line: str, n: int) -> list[str]:
    cols = line.split("\t")
    if cols[:8] != _COLUMNS:
        raise VcfError(
            "INVALID_VCF",
            "the #CHROM line must start with CHROM POS ID REF ALT QUAL FILTER INFO",
            n,
        )
    if len(cols) == 9 or (len(cols) > 9 and cols[8] != "FORMAT"):
        raise VcfError(
            "INVALID_VCF", "column 9 of the #CHROM line must be FORMAT, followed by sample names", n
        )
    return cols


def _whole(text: str, name: str, n: int) -> int:
    """A whole number that fits in the database. The length first: int() refuses very long text."""
    if len(text.lstrip("0")) > 10 or int(text) > MAX_INT:
        raise VcfError("INVALID_VCF", f"{name} is too large, the most is {MAX_INT}", n)
    return int(text)


def _skip_reason(ref: str, alt: str) -> str | None:
    if alt == ".":
        return "no_alt"
    if alt == "*":
        return "spanning_deletion"
    if _ALT_OTHER.match(alt):
        return "symbolic_or_breakend"
    if "N" in ref.upper() or "N" in alt.upper():
        return "ambiguous_base"
    if ref == alt:
        return "ref_equals_alt"
    if not is_small_variant(ref, alt):
        return "too_long"
    return None


def parse_vcf(
    path: str | Path,
    max_bytes: int | None = None,
    max_lines: int | None = None,
    keep: bool = True,
    on_record: Callable[[str, int, str, int], None] | None = None,
) -> ParsedVcf:
    """keep=False only validates (every line is still checked, `variants` stays empty): cheap
    enough for the upload request, while the worker does the real parse."""
    header = VcfHeader()
    variants: list[Variant] = []
    skipped: Counter[str] = Counter()
    n_records = 0
    have_columns = False
    last = 0

    for n, line in iter_lines(path, max_bytes, max_lines):
        last = n
        if n == 1 and not line.startswith("##fileformat=VCF"):
            raise VcfError("INVALID_VCF", "first line must start with ##fileformat=VCF", 1)
        if line.startswith("##"):
            _meta(line, header)
            continue
        if line.startswith("#"):
            header.columns = _columns(line, n)
            header.samples = header.columns[9:]
            have_columns = True
            continue
        if not line.strip():
            continue
        if not have_columns:
            raise VcfError("INVALID_VCF", "data line before the #CHROM header line", n)

        f = line.split("\t")
        if len(f) != len(header.columns):
            raise VcfError(
                "INVALID_VCF", f"expected {len(header.columns)} columns, found {len(f)}", n
            )
        chrom, pos_s, ref, alt_col, qual_s, filt, info = (
            f[0],
            f[1],
            f[3].upper(),
            f[4],
            f[5],
            f[6],
            f[7],
        )
        if not chrom:
            raise VcfError("INVALID_VCF", "empty CHROM", n)
        if not pos_s.isdecimal() or not (pos := _whole(pos_s, "POS", n)):
            raise VcfError("INVALID_VCF", f"POS must be a positive integer, got {pos_s!r}", n)
        if not _REF.match(ref):
            raise VcfError("INVALID_VCF", f"REF must be letters A, C, G, T or N, got {f[3]!r}", n)
        alts = alt_col.split(",")
        for a in alts:
            if a != "." and not (_ALT_BASES.match(a) or _ALT_OTHER.match(a)):
                raise VcfError("INVALID_VCF", f"invalid ALT allele {a!r}", n)
        try:
            qual = None if qual_s == "." else float(qual_s)
            if qual is not None and not math.isfinite(qual):  # "nan" would also pass every QC limit
                raise ValueError
        except ValueError:
            raise VcfError(
                "INVALID_VCF", f"QUAL must be a number or '.', got {qual_s!r}", n
            ) from None
        n_records += 1
        if on_record is not None:
            on_record(normalize_chrom(chrom), pos, ref, n)

        dp = gt = None
        if len(f) > 9:
            keys, vals = f[8].split(":"), f[9].split(":")
            sample = dict(zip(keys, vals))
            gt = sample.get("GT")
            if sample.get("DP", ".").isdecimal():
                dp = _whole(sample["DP"], "DP", n)
        if dp is None and (m := _INFO_DP.search(info)):
            dp = _whole(m.group(1), "DP", n)

        # With several rsIDs the file does not say which one belongs to which allele.
        rsids = [name for name in f[2].split(";") if re.fullmatch(r"rs[0-9]+", name)]
        for idx, alt in enumerate(alts, start=1):
            alt = alt.upper()
            reason = _skip_reason(ref, alt)
            if reason:
                skipped[reason] += 1
                continue
            if not keep:
                continue
            carries = None
            if gt and gt not in (".", "./.", ".|."):
                carries = str(idx) in re.split(r"[/|]", gt)
            variants.append(
                Variant(
                    line=n,
                    chrom=normalize_chrom(chrom),
                    pos=pos,
                    ref=ref,
                    alt=alt,
                    key=make_key(chrom, pos, ref, alt),
                    allele_index=idx,
                    n_alts=len(alts),
                    qual=qual,
                    filter=None if filt == "." else filt,
                    dp=dp,
                    gt=gt,
                    carries_alt=carries,
                    rsid=rsids[0] if len(rsids) == 1 else None,
                )
            )

    if last == 0:
        raise VcfError("INVALID_VCF", "file is empty")
    if not have_columns:
        raise VcfError("INVALID_VCF", "missing the #CHROM header line", last)
    return ParsedVcf(header=header, variants=variants, n_records=n_records, skipped=dict(skipped))

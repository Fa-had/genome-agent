"""Pairwise FASTA comparison (FR-14): read two DNA sequences, align them, list the differences.

The alignment is Biopython's PairwiseAligner. It keeps the interpreter lock for its whole run (about
1 s for 10,000 bp), so inside the API it would stop every other request. compare_isolated() runs it
in a child process, which can also be killed when it takes too long.
"""

import json
import subprocess
import sys
from dataclasses import asdict, dataclass
from itertools import pairwise
from pathlib import Path

MAX_BP = 10_000  # time and memory grow with length A x length B: 20,000 bp needs about 1 GB
MAX_FILE_BYTES = 1024 * 1024  # room for long headers and for extra records, which are not compared
TIMEOUT_SECONDS = 20.0
SCORES = {"match_score": 2, "mismatch_score": -1, "open_gap_score": -4, "extend_gap_score": -1}

_DNA = frozenset("ACGTRYSWKMBDHVN")  # the bases and the IUPAC codes for an unclear base
_ROOT = Path(__file__).resolve().parent.parent


class FastaError(Exception):
    """code is one of the API error codes: INVALID_INPUT, FILE_TOO_LARGE."""

    def __init__(self, code: str, message: str, line: int | None = None):
        self.code, self.message, self.line = code, message, line
        super().__init__(f"{code}: {message}" + (f" (line {line})" if line else ""))


class CompareError(Exception):
    """The alignment process failed or took too long."""


@dataclass(frozen=True)
class FastaRecord:
    name: str  # the header line without ">"
    sequence: str  # upper case
    records: int  # records in the file; only the first one is read


@dataclass(frozen=True)
class Difference:
    type: str  # substitution | deletion (bases of A missing in B) | insertion (extra bases in B)
    start: int  # 1-based position in A; for an insertion, the base of A it comes after (0 = before A)
    end: int  # last position in A, same as start for a single base and for an insertion
    in_a: str
    in_b: str


@dataclass(frozen=True)
class Comparison:
    identity_percent: float  # matches / columns * 100; gap columns count as different
    matches: int
    columns: int
    substitutions: int
    indels: int  # gaps, not bases
    deleted_bases: int
    inserted_bases: int
    aligned_a: str
    aligned_b: str
    differences: list[Difference]


def parse_fasta(data: bytes) -> FastaRecord:
    """The first record of a plain-text DNA FASTA file. FastaError with the line number if bad."""
    if len(data) > MAX_FILE_BYTES:
        raise FastaError("FILE_TOO_LARGE", "The file is larger than 1 MB")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = "\0"
    if "\0" in text:
        raise FastaError("INVALID_INPUT", "This is not a plain-text FASTA file")

    name, header_line, records, length = "", 0, 0, 0
    parts: list[str] = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for number, line in enumerate(lines, start=1):
        if line.startswith(">"):
            records += 1
            if records == 1:
                name, header_line = line[1:].strip(), number
            continue
        if records > 1:
            continue
        bases = "".join(line.split()).upper()
        if not bases:
            continue
        if records == 0:
            raise FastaError("INVALID_INPUT", "A FASTA file must start with a > header line", number)
        if bad := next((c for c in bases if c not in _DNA), None):
            raise FastaError("INVALID_INPUT", f"{bad!r} is not a DNA letter", number)
        parts.append(bases)
        length += len(bases)
    if records == 0:
        raise FastaError("INVALID_INPUT", "The file is empty")
    if length == 0:
        raise FastaError("INVALID_INPUT", "The first record has no sequence", header_line)
    if length > MAX_BP:
        message = f"The sequence has {length:,} bp. The limit is {MAX_BP:,} bp"
        raise FastaError("FILE_TOO_LARGE", message)
    return FastaRecord(name, "".join(parts), records)


def compare(a: str, b: str) -> Comparison:
    """Global alignment. Repeats can have several equally good ones: this is Biopython's first."""
    from Bio.Align import PairwiseAligner  # only the child process needs it

    alignment = PairwiseAligner(mode="global", **SCORES).align(a, b)[0]
    differences: list[Difference] = []
    row_a: list[str] = []
    row_b: list[str] = []
    matches = 0
    path = [(int(i), int(j)) for i, j in zip(*alignment.coordinates, strict=True)]
    for (a0, b0), (a1, b1) in pairwise(path):
        seg_a, seg_b = a[a0:a1], b[b0:b1]
        row_a.append(seg_a or "-" * len(seg_b))
        row_b.append(seg_b or "-" * len(seg_a))
        if not seg_b:
            differences.append(Difference("deletion", a0 + 1, a1, seg_a, ""))
        elif not seg_a:
            differences.append(Difference("insertion", a0, a0, "", seg_b))
        else:
            for pos, (x, y) in enumerate(zip(seg_a, seg_b, strict=True), start=a0 + 1):
                if x == y:
                    matches += 1
                else:
                    differences.append(Difference("substitution", pos, pos, x, y))
    aligned_a, aligned_b = "".join(row_a), "".join(row_b)
    substitutions = sum(d.type == "substitution" for d in differences)
    return Comparison(
        identity_percent=100 * matches / len(aligned_a),
        matches=matches,
        columns=len(aligned_a),
        substitutions=substitutions,
        indels=len(differences) - substitutions,
        deleted_bases=aligned_b.count("-"),
        inserted_bases=aligned_a.count("-"),
        aligned_a=aligned_a,
        aligned_b=aligned_b,
        differences=differences,
    )


def compare_isolated(a: str, b: str, timeout: float = TIMEOUT_SECONDS) -> dict:
    """compare() in a child process, as a dict. CompareError if it fails or takes too long."""
    try:
        done = subprocess.run(
            [sys.executable, "-m", "bio.fasta"],
            input=json.dumps([a, b]).encode(),
            capture_output=True,
            cwd=_ROOT,
            timeout=timeout,
            check=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise CompareError(f"stopped after {timeout:g} s") from exc
    except subprocess.CalledProcessError as exc:
        raise CompareError(exc.stderr.decode(errors="replace")[-500:]) from exc
    return json.loads(done.stdout)


if __name__ == "__main__":
    json.dump(asdict(compare(*json.load(sys.stdin))), sys.stdout)

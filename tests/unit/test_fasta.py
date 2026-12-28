"""FR-14: reading FASTA files and the comparison, checked by hand and against Biopython."""

import json
import random
from dataclasses import asdict
from pathlib import Path

import Bio
import pytest

from bio.fasta import (
    MAX_BP,
    MAX_FILE_BYTES,
    CompareError,
    FastaError,
    compare,
    compare_isolated,
    parse_fasta,
)

REFERENCE = json.loads((Path(__file__).parent.parent / "fixtures/fasta_reference.json").read_text())
A = "ATGGATTTATCTGCTCTTCGCGTTGAAGAAGTACAAAATGTCATTAATGCT"


def as_rows(result: dict) -> list[list]:
    return [[d[k] for k in ("type", "start", "end", "in_a", "in_b")] for d in result["differences"]]


def test_the_reference_was_made_with_the_installed_biopython():
    # A new version may choose another of several equal alignments: make the reference again.
    assert REFERENCE["biopython"] == Bio.__version__


@pytest.mark.parametrize("name", REFERENCE["cases"])
def test_identity_and_differences_match_the_biopython_reference(name):
    want = REFERENCE["cases"][name]
    got = asdict(compare(want["a"], want["b"]))
    assert got["identity_percent"] == pytest.approx(want["identity_percent"], abs=1e-9)
    for key in ("matches", "substitutions", "aligned_a", "aligned_b"):
        assert got[key] == want[key], key
    assert as_rows(got) == want["differences"]


@pytest.mark.parametrize(
    ("a", "b", "identity", "differences"),
    [
        # position 27 A>G and bases 45-47 missing: 47 of 51 columns are the same
        (A, A[:26] + "G" + A[27:44] + A[47:], 100 * 47 / 51,
         [["substitution", 27, 27, "A", "G"], ["deletion", 45, 47, "TAA", ""]]),
        ("GATTACAGATTACA", "GATTACACCGATTACA", 87.5, [["insertion", 7, 7, "", "CC"]]),
        ("GATTACA", "CCCGATTACA", 70.0, [["insertion", 0, 0, "", "CCC"]]),
        ("A", "T", 0.0, [["substitution", 1, 1, "A", "T"]]),
        (A, A, 100.0, []),
    ],
)  # fmt: skip
def test_cases_worked_out_by_hand(a, b, identity, differences):
    got = asdict(compare(a, b))
    assert got["identity_percent"] == pytest.approx(identity)
    assert as_rows(got) == differences


def test_rows_keep_every_base_and_the_counts_add_up():
    rng = random.Random(5)
    for _ in range(40):
        a, b = ("".join(rng.choices("ACGT", k=rng.randint(1, 60))) for _ in range(2))
        r = compare(a, b)
        assert (r.aligned_a.replace("-", ""), r.aligned_b.replace("-", "")) == (a, b)
        assert len(r.aligned_a) == len(r.aligned_b) == r.columns
        assert r.matches + r.substitutions + r.deleted_bases + r.inserted_bases == r.columns


def test_child_process_gives_the_same_result_at_the_length_limit():
    a = "".join(random.Random(1).choices("ACGT", k=MAX_BP))
    b = a[:5000] + a[5007:]
    result = compare_isolated(a, b)
    assert (result["matches"], result["deleted_bases"], result["indels"]) == (MAX_BP - 7, 7, 1)


def test_child_process_is_stopped_after_the_timeout():
    with pytest.raises(CompareError, match="stopped after"):
        compare_isolated("ACGT", "ACGT", timeout=0.001)


def test_child_process_failure_is_reported():
    with pytest.raises(CompareError):
        compare_isolated("", "ACGT")  # Biopython refuses an empty sequence


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_parse_joins_lines_and_reads_only_the_first_record(newline):
    text = newline.join(["", ">seq1 test", "acgt", "AC GN", "", ">seq2", "not dna!"])
    record = parse_fasta(b"\xef\xbb\xbf" + text.encode())
    assert (record.name, record.sequence, record.records) == ("seq1 test", "ACGTACGN", 2)


@pytest.mark.parametrize(
    ("data", "message", "line"),
    [
        (b"", "The file is empty", None),
        (b"ACGT\n", "must start with a > header", 1),
        (b">s\nACGT\nACXT\n", "'X' is not a DNA letter", 3),
        (b">s\nAC-GT\n", "'-' is not a DNA letter", 2),
        (b"\n>s\n\n>t\nACGT\n", "no sequence", 2),
        (b"\x1f\x8b\x08\x00\xff", "not a plain-text", None),
        (b">s\nAC\x00GT", "not a plain-text", None),
    ],
)
def test_bad_files_are_refused_with_the_line(data, message, line):
    with pytest.raises(FastaError, match=message) as exc:
        parse_fasta(data)
    assert (exc.value.code, exc.value.line) == ("INVALID_INPUT", line)


def test_length_and_size_limits():
    assert len(parse_fasta(b">s\n" + b"A" * MAX_BP).sequence) == MAX_BP
    with pytest.raises(FastaError, match="10,001 bp. The limit is 10,000 bp") as exc:
        parse_fasta(b">s\n" + b"A" * (MAX_BP + 1))
    assert exc.value.code == "FILE_TOO_LARGE"
    with pytest.raises(FastaError, match="larger than 1 MB") as exc:
        parse_fasta(b">" + b"x" * MAX_FILE_BYTES)
    assert exc.value.code == "FILE_TOO_LARGE"

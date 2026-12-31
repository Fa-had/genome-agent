"""POST /api/tools/fasta-compare (FR-14) through the real route."""

import json
from pathlib import Path

import pytest

from app.api import tools
from bio.fasta import MAX_FILE_BYTES, CompareError

URL = "/api/tools/fasta-compare"
REFERENCE = json.loads((Path(__file__).parent.parent / "fixtures/fasta_reference.json").read_text())


def post(client, a: bytes | str, b: bytes | str):
    files = {"file_a": ("a.fa", a), "file_b": ("b.fa", b)}
    return client.post(URL, files=files)


def error(response) -> tuple:
    e = response.json()["error"]
    return response.status_code, e["code"], e["message"], e["line"]


def test_response_matches_the_biopython_reference(user):
    want = REFERENCE["cases"]["long_mutated"]
    r = post(user, f">a\n{want['a']}\n", f">b\n{want['b']}\n>extra\nAC\n")
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["identity_percent"] == pytest.approx(want["identity_percent"], abs=1e-9)
    rows = [[d[k] for k in ("type", "start", "end", "in_a", "in_b")] for d in got["differences"]]
    assert rows == want["differences"]
    assert got["a"] == {"name": "a", "length": len(want["a"]), "records": 1}
    assert got["b"]["records"] == 2
    assert got["warnings"] == ["Sequence B: the file has 2 records. Only the first one is compared."]


def test_login_is_required(client):
    assert error(post(client, ">a\nACGT", ">b\nACGT"))[:2] == (401, "NOT_AUTHENTICATED")


def test_bad_input_names_the_file_and_the_line(user):
    assert error(post(user, ">a\nACGT", ">b\nACGT\nHELLO")) == (
        400, "INVALID_INPUT", "Sequence B: 'E' is not a DNA letter", 3)  # fmt: skip
    r = user.post(URL, files={"file_a": ("a.fa", ">a\nACGT")})
    assert error(r)[:3] == (422, "VALIDATION_ERROR", "Invalid value for body.file_b")


def test_too_long_or_too_big_is_refused(user):
    assert error(post(user, ">a\n" + "A" * 10_001, ">b\nACGT")) == (
        413, "FILE_TOO_LARGE",
        "Sequence A: The sequence has 10,001 bp. The limit is 10,000 bp", None)  # fmt: skip
    assert error(post(user, b">" + b"x" * MAX_FILE_BYTES, ">b\nACGT"))[:2] == (413, "FILE_TOO_LARGE")
    # the whole body is over the limit: stopped before the files are read
    r = post(user, b">" + b"x" * (4 * MAX_FILE_BYTES), ">b\nACGT")
    assert error(r)[:3] == (
        413, "FILE_TOO_LARGE", "The files are too large. The limit is 1 MB per file")  # fmt: skip


def test_only_one_comparison_runs_at_a_time(user):
    with tools._one_at_a_time:
        assert error(post(user, ">a\nACGT", ">b\nACGT"))[:2] == (429, "RATE_LIMITED")
    assert post(user, ">a\nACGT", ">b\nACGT").status_code == 200


def test_a_failed_comparison_hides_the_detail_and_frees_the_place(user, monkeypatch):
    def fail(a, b):
        raise CompareError("internal detail")

    with monkeypatch.context() as m:
        m.setattr(tools, "compare_isolated", fail)
        r = post(user, ">a\nACGT", ">b\nACGT")
    assert error(r)[:2] == (503, "COMPARE_FAILED") and "internal" not in r.text
    assert post(user, ">a\nACGT", ">b\nACGT").status_code == 200

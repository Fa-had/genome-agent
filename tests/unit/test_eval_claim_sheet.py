import pytest

from evaluation.claim_sheet import draw, evidence_text, read_marks, score, write_sheet

SOURCE = {
    "row": {"gene": "G1", "hgvs": "c.1A>G", "consequence": "missense_variant"},
    "clinvar": {"clnsig": "Benign", "review_status": "no_conflicts"},
    "papers": [{"pmid": "1", "title": "T1", "abstract": "A1"}, {"pmid": "2", "title": "T2", "abstract": "A2"}],
}


def _claims(count):
    return [
        {"sentence": f"Claim {n}", "variant": "G1", "source_ids": "PMID:1", "evidence": "=text"}
        for n in range(count)
    ]


def test_only_the_cited_records_are_shown():
    text = evidence_text(SOURCE, ["PMID:2", "VCV:000000001"])
    assert text.startswith("PMID:2\nT2\nA2\n\nVCV:000000001, ClinVar record of G1 c.1A>G")
    assert "Significance: Benign" in text and "T1" not in text


def test_the_draw_is_fixed_without_repeats():
    drawn = draw(_claims(80))
    assert drawn == draw(_claims(80)) and len({c["sentence"] for c in drawn}) == 50
    with pytest.raises(ValueError, match="only 9 claims"):
        draw(_claims(9))


def test_score_counts_marks_and_agreement():
    one = {1: ("a", "supported"), 2: ("b", "partial"), 3: ("c", "no"), 4: ("d", "supported")}
    two = {1: ("a", "supported"), 2: ("b", "no"), 3: ("c", "no"), 4: ("d", "supported")}
    text = score(one, two)
    assert "| supported | 2 | 2 | 2 |" in text and "| no | 1 | 2 | 1 |" in text
    assert "3 of 4 (75.0%)" in text and "- 2. b (partial / no)" in text
    with pytest.raises(ValueError, match="same claims"):
        score(one, two | {4: ("x", "no")})


def test_a_sheet_is_written_and_an_unfilled_one_is_refused(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")  # only for this tool, not a project dependency
    path = tmp_path / "s.xlsx"
    write_sheet(path, _claims(3), "person 1")
    with pytest.raises(ValueError, match=r"no valid mark for claims \[1, 2, 3\]"):
        read_marks(path)
    book = openpyxl.load_workbook(path)
    for row, mark in zip((2, 3, 4), ("supported", "Partial ", "no"), strict=True):
        book["Claims"].cell(row, 6).value = mark
    book.save(path)
    assert [mark for _, mark in read_marks(path).values()] == ["supported", "partial", "no"]

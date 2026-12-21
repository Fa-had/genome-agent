"""T-27 report content: the same checks on the Markdown and on the PDF made from it. Offline."""

import io
from datetime import date

import pytest
from pypdf import PdfReader

from agents.state import Claim, PipelineState
from agents.steps.report import CHECK_NOTE, report_markdown, review_words
from app.report.pdf import markdown_to_pdf

EVIL = "Bad ![x](http://evil.test/a.png) and <script>alert(1)</script> here."

SHORTLIST = [  # rank order, as the pipeline loads it
    {"chrom": "1", "pos": 94103131, "ref": "G", "alt": "A", "priority_score": 15.0,
     "gene": "ABCA4", "clinvar_sig": "Pathogenic",
     "clinvar_review": "criteria_provided,_multiple_submitters,_no_conflicts",
     "score_breakdown": {"consequence": 3, "rarity": 3, "clinvar": 5, "cadd": 2, "sift": 1,
                         "polyphen": 1},
     "clinvar_id": "VCV000012345", "pmids": ["111", "222"]},
    {"chrom": "17", "pos": 43045712, "ref": "G", "alt": "A", "priority_score": 9.5,
     "gene": "<b>BRCA1</b>", "clinvar_sig": None, "clinvar_review": None},
]
USAGE = {"requests": 4, "tokens_in": 1200, "tokens_out": 300, "models": ["groq (llama-x)"]}


def _markdown() -> str:
    state = PipelineState(job_id="j", file_path="f", build="GRCh38", build_method="contigs",
                          build_confidence="high", n_variants=10, n_passed_qc=8)
    claims = [Claim(sentence=EVIL, source_ids=["PMID:1"], variant_key="1:94103131:G:A",
                    verified=True)]
    return report_markdown(state, "<i>demo</i>.vcf", claims, SHORTLIST, USAGE, date(2026, 12, 22))


def _pdf_text() -> str:
    pages = PdfReader(io.BytesIO(markdown_to_pdf(_markdown()))).pages
    return " ".join(" ".join(page.extract_text() for page in pages).split())


@pytest.fixture(scope="module", params=["md", "pdf"])
def text(request) -> str:
    # The PDF shows what the Markdown means, so escapes are gone: compare both as reader text.
    return _pdf_text() if request.param == "pdf" else _markdown().replace("\\", "")


@pytest.mark.parametrize("status, words", [
    ("criteria_provided,_multiple_submitters,_no_conflicts", "multiple submitters, no conflicts"),
    ("reviewed_by_expert_panel", "reviewed by expert panel"),
    ("criteria_provided,_single_submitter", "single submitter"),
    ("no_assertion_criteria_provided", "no assertion criteria provided"),
    (None, ""),
])
def test_review_status_in_plain_words(status, words):
    assert review_words(status) == words


def test_title_and_no_placeholder_or_acmg(text):
    assert "Variant research report" in text
    assert "placeholder" not in text.lower() and "QUAL first" not in text
    assert "acmg" not in text.lower()


def test_shortlist_is_in_score_order_with_gene_score_and_variant(text):
    first = "ABCA4 · score 15 · chr1:94103131 G>A · ClinVar: Pathogenic (multiple submitters, no conflicts)"
    second = "<b>BRCA1</b> · score 9.5 · chr17:43045712 G>A"
    assert first in text and second in text
    assert text.index(first) < text.index(second)


def test_methods_section(text):
    for part in ("Methods", "Report date: 2026-12-22", "Genome build: GRCh38",
                 "QC rule: FILTER=PASS, QUAL >= 30, DP >= 10", "groq (llama-x)",
                 "4 requests, 1500 tokens", CHECK_NOTE):
        assert part in text


def test_ai_and_vcf_text_is_escaped_in_markdown():
    md = _markdown()
    assert "\\!\\[x\\](http://evil.test/a.png)" in md
    assert "\\<script\\>" in md and "\\<b\\>BRCA1\\</b\\>" in md and "\\<i\\>demo" in md


def test_ai_text_shows_as_plain_text_in_the_pdf():
    text = _pdf_text()
    assert "![x](http://evil.test/a.png)" in text.replace(" ", "")
    assert "<script>alert(1)</script>" in text and "<i>demo</i>.vcf" in text


ROW_1 = ["1", "ABCA4", "chr1:94103131 G>A", "15",
         "cadd 2, sift 1, rarity 3, clinvar 5, polyphen 1, consequence 3", "VCV000012345",
         "111, 222", "1"]
ROW_2 = ["2", "<b>BRCA1</b>", "chr17:43045712 G>A", "9.5", "–", "–", "–", "0"]


def test_disclaimer_is_first_and_rejected_claims_note_is_in_methods():
    disclaimer = "Research use only. Not a diagnostic tool. Use public or anonymised data only."
    assert _markdown().startswith(f"> {disclaimer}\n")
    assert _pdf_text().startswith(disclaimer)
    assert "rejected claims are not shown" in _markdown().split("## Methods")[1]


def test_evidence_table_has_one_row_per_variant_in_score_order_in_markdown():
    md = _markdown().replace("\\", "")
    rows = [line for line in md.splitlines() if line.startswith(("| 1 |", "| 2 |"))]
    assert rows == ["| " + " | ".join(ROW_1) + " |", "| " + " | ".join(ROW_2) + " |"]
    assert "None" not in md


def test_evidence_table_in_pdf_has_rows_in_order_and_dashes():
    text = _pdf_text().split("Evidence table", 1)[1]
    squashed = text.replace(" ", "")
    # Cells may wrap in the PDF, so compare without spaces, in reading order.
    found = [squashed.find(cell.replace(" ", "")) for cell in ROW_1[1:3] + ROW_2[1:3]]
    assert -1 not in found and found == sorted(found)
    assert text.split("AI findings")[0].count("–") >= 3 and "None" not in text


def _text_x(page) -> list[float]:
    """Start x (points) of every text run on a page, from pypdf's public visitor."""
    xs = []

    def visit(text, cm, tm, *_):
        if text.strip():
            xs.append(cm[0] * tm[4] + cm[2] * tm[5] + cm[4])  # text matrix x, in page space

    page.extract_text(visitor_text=visit)
    return xs


def test_ten_variant_table_fits_the_page():
    state = PipelineState(job_id="j", file_path="f", build="GRCh38")
    long_row = {**SHORTLIST[0], "gene": "VERYLONGGENENAME" * 3,
                "pmids": [str(30000000 + i) for i in range(12)],
                "clinvar_id": "VCV" + "0" * 30}
    rows = [{**long_row, "pos": 1000 + i, "priority_score": 20.0 - i} for i in range(10)]
    reader = PdfReader(io.BytesIO(markdown_to_pdf(report_markdown(state, "f.vcf", [], rows))))
    right_edge = 595.28 - 1.8 / 2.54 * 72  # A4 width minus the 1.8 cm right margin, in points
    for page in reader.pages:
        xs = _text_x(page)
        assert xs and max(xs) < right_edge
        assert max(xs) > 595.28 / 2  # the positions are real: right-hand columns were seen
    # Limit: this sees where text starts, not where it ends. It fails when columns are pushed
    # off the page (the old 10pt CSS put "Verified claims" at x=877), not on a nowrap cell.

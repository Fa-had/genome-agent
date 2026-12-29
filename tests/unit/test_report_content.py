"""T-27 report content: the same checks on the Markdown and on the PDF made from it. Offline."""

import io
from datetime import date

import pytest
from pypdf import PdfReader

from agents.state import Claim, PipelineState
from agents.steps.report import CHECK_NOTE, claim_text, report_markdown, review_words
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


@pytest.mark.parametrize("new, cached, findings, expected", [
    (["groq (m)"], [], True, "groq (m)"),
    ([], ["groq (m)"], True, "groq (m), from cache of an earlier run"),
    (["groq (m)"], ["groq (m)"], True, "groq (m), some answers from cache"),
    (["a (m)"], ["b (n)"], True, "a (m); b (n), from cache of an earlier run"),
    ([], ["model not recorded"], True, "model not recorded (cached answer)"),
    ([], [], True, "model not recorded (cached answer)"),  # findings always have an author
    ([], [], False, "none used"),
])
def test_methods_names_who_wrote_the_findings(new, cached, findings, expected):
    claims = [Claim(sentence="S", source_ids=["PMID:1"], variant_key="1:1:A:G", verified=findings)]
    usage = {"requests": len(new), "models": new, "cached_models": cached}
    state = PipelineState(job_id="j", file_path="f")
    methods = report_markdown(state, "f", claims, usage=usage).split("## Methods")[1]
    assert f"- AI provider (model): {expected}\n" in methods
    word = ("new AI " if "cache" in expected else "") + ("request" if len(new) == 1 else "requests")
    assert f"- AI use: {len(new)} {word}, 0 tokens\n" in methods


def test_methods_does_not_guess_the_cache_when_the_job_made_requests():
    claims = [Claim(sentence="S", source_ids=["PMID:1"], variant_key="1:1:A:G", verified=True)]
    state = PipelineState(job_id="j", file_path="f")
    methods = report_markdown(state, "f", claims, usage={"requests": 5}).split("## Methods")[1]
    assert "- AI provider (model): model not recorded\n- AI use: 5 requests, 0 tokens\n" in methods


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


@pytest.mark.parametrize("flags, label", [
    (["missing_gnomad"], "rarity (not in gnomAD) 3,"),
    (["gnomad_not_checked"], "rarity (gnomAD not checked) 3,"), (["vus"], "rarity 3,"), (None, "rarity 3,"),
])
def test_score_breakdown_says_when_the_variant_is_not_in_gnomad(flags, label):
    state = PipelineState(job_id="j", file_path="f")
    md = report_markdown(state, "f", [], [{**SHORTLIST[0], "flags": flags}]).replace("\\", "")
    assert f"sift 1, {label} clinvar 5" in md


@pytest.mark.parametrize("incomplete", [True, False])
def test_the_report_warns_when_the_annotation_sources_were_unreachable(incomplete):
    state = PipelineState(job_id="j", file_path="f", annotation_incomplete=incomplete)
    warning = "> **Annotation sources were unreachable, results are incomplete.**"
    assert (warning in report_markdown(state, "f", [])) is incomplete


def test_disclaimer_is_first_and_rejected_claims_note_is_in_methods():
    disclaimer = "Research use only. Not a diagnostic tool. Use public or anonymised data only."
    assert _markdown().startswith(f"> **{disclaimer}**\n")
    assert _pdf_text().startswith(disclaimer)
    assert "rejected claims are not shown" in _markdown().split("## Methods")[1]
    # In the PDF it is bold, and the footer uses the same font family as the body.
    fonts = _fonts_by_text(PdfReader(io.BytesIO(markdown_to_pdf(_markdown()))).pages[0])
    disclaimer_fonts = [f for t, f in fonts if "Not a diagnostic tool" in t]
    # Font names look like "/UWGIWA+DejaVu-Sans-Bold": compare without hyphens.
    assert disclaimer_fonts and all("DejaVuSansBold" in f.replace("-", "") for f in disclaimer_fonts)
    assert any("Not for clinical use" in t for t, _ in fonts)
    assert all("DejaVuSans" in f.replace("-", "") for _, f in fonts)


def _fonts_by_text(page) -> list[tuple[str, str]]:
    """(text, font name) for every text run on a page."""
    runs = []

    def visit(text, _cm, _tm, font, _size):
        if text.strip() and font:
            runs.append((text, str(font.get("/BaseFont", ""))))

    page.extract_text(visitor_text=visit)
    return runs


def test_ai_findings_headings_use_the_same_variant_form_as_the_table():
    md = _markdown()
    assert "### ABCA4 · chr1:94103131 G>A" in md.replace("\\", "")


def test_ai_findings_heading_without_a_gene_shows_only_the_variant():
    claims = [Claim(sentence="S", source_ids=["PMID:1"], variant_key="1:5:A:G", verified=True)]
    md = report_markdown(PipelineState(job_id="j", file_path="f"), "f", claims)
    assert "\n### chr1:5 A>G\n" in md.replace("\\", "")


@pytest.mark.parametrize("sentence, shown", [
    ("Likely_pathogenic (criteria_provided,_multiple_submitters,_no_conflicts).",
     "Likely pathogenic (criteria provided, multiple submitters, no conflicts)."),
    ("A stop\u2011gained variant, NM_000350.3:c.12_14del.",
     "A stop-gained variant, NM_000350.3:c.12_14del."),
])
def test_ai_sentences_use_plain_words_and_normal_hyphens(sentence, shown):
    claims = [Claim(sentence=sentence, source_ids=["PMID:1"], variant_key="1:5:A:G", verified=True)]
    md = report_markdown(PipelineState(job_id="j", file_path="f"), "f", claims)
    assert claim_text(sentence) == shown and shown in md.replace("\\", "")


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


def _ten_variant_pdf() -> PdfReader:
    # Long but real-sized values: 12-character gene and ClinVar ID, 9-digit position.
    state = PipelineState(job_id="j", file_path="f", build="GRCh38")
    long_row = {**SHORTLIST[0], "chrom": "17", "gene": "ADAMTSL4-AS1",
                "pmids": [str(30000000 + i) for i in range(12)], "clinvar_id": "VCV003068531"}
    rows = [{**long_row, "pos": 143092560 + i, "priority_score": 20.0 - i} for i in range(10)]
    return PdfReader(io.BytesIO(markdown_to_pdf(report_markdown(state, "f.vcf", [], rows))))


def test_ten_variant_table_fits_the_page():
    reader = _ten_variant_pdf()
    right_edge = 595.28 - 1.8 / 2.54 * 72  # A4 width minus the 1.8 cm right margin, in points
    for page in reader.pages:
        xs = _text_x(page)
        assert xs and max(xs) < right_edge
        assert max(xs) > 595.28 / 2  # the positions are real: right-hand columns were seen
    # Limit: this sees where text starts, not where it ends. It fails when columns are pushed
    # off the page (the old 10pt CSS put "Verified claims" at x=877), not on a nowrap cell.


def test_evidence_table_never_breaks_inside_gene_rank_variant_or_clinvar_id():
    text = " ".join(page.extract_text() for page in _ten_variant_pdf().pages)
    words = text.split("Evidence table", 1)[1].split("AI findings")[0].split()
    # A value broken inside a word shows up as two pieces, so the whole word would be missing.
    assert words.count("ADAMTSL4-AS1") == 10 and words.count("VCV003068531") == 10
    assert all(f"chr17:{143092560 + i}" in words for i in range(10))
    assert "10" in words and "Gene" in words

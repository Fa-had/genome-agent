"""T-27 PDF report: offline, no AI or network calls."""

import io

from pypdf import PdfReader

from agents.state import Claim
from app.report.builder import PDF_FOOTER, ReportInput
from app.report.pdf import build_html, build_pdf

EVIL = '<b>bold</b><script>alert(1)</script><img src="http://example.invalid/x.png">'


def _input(sentence="Loss of function in BRCA1.", filename="demo.vcf"):
    claim = Claim(sentence=sentence, source_ids=["PMID:111"], variant_key="17:43045712:G:A",
                  verified=True)
    return ReportInput(filename=filename, build="GRCh38", n_variants=10, n_passed_qc=8,
                       claims=[claim], evidence_ids=["PMID:111"])


def _text(pdf: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages]


def test_pdf_bytes_start_with_pdf_magic():
    assert build_pdf(_input()).startswith(b"%PDF")


def test_every_page_has_the_footer_and_a_page_number():
    many = [_input(f"Claim number {i} about BRCA1.").claims[0] for i in range(80)]
    data = _input().model_copy(update={"claims": many})
    pages = _text(build_pdf(data))
    assert len(pages) > 1
    for n, text in enumerate(pages, start=1):
        assert PDF_FOOTER in " ".join(text.split())
        assert f"Page {n} of {len(pages)}" in text


def test_html_in_ai_text_and_filename_is_shown_as_text_not_rendered():
    data = _input(sentence=EVIL, filename="<i>x</i>.vcf")
    html = build_html(data)
    body = html.split("<body>", 1)[1]
    for tag in ("<b>", "<script", "<img", "<i>"):
        assert tag not in body
    assert "&lt;b&gt;bold&lt;/b&gt;" in body
    # The tag text is visible in the PDF, and the blocked image URL did not break rendering.
    text = " ".join(" ".join(_text(build_pdf(data))).split())
    assert "<b>bold</b>" in text

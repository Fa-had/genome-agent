"""PDF report (T-27): the builder's Markdown, rendered to HTML and then to PDF with WeasyPrint.

The PDF shows the same content as the Markdown download. Every page gets the "Research use
only" footer and a page number through @page CSS (X-09).
"""

from __future__ import annotations

from markdown_it import MarkdownIt
from weasyprint import HTML

from app.report.builder import PDF_FOOTER, ReportInput, build_markdown

# The filename comes from the user and the claims from the LLM. With html=False, markdown-it
# escapes any tag instead of passing it through, on top of the builder's own escaping.
_md = MarkdownIt("commonmark", {"html": False}).enable("table")

_FONT = '"DejaVu Sans", sans-serif'


def _column_css(k: int, width: int) -> str:
    # nth-child(k):nth-last-child(9-k) is column k of an 8-column row, so the 2-column QC
    # table is not touched.
    col = f"nth-child({k}):nth-last-child({9 - k})"
    css = f"th:{col}, td:{col} {{ width: {width}%; }}"
    if k in (5, 7):
        return css + f"\ntd:{col} {{ overflow-wrap: anywhere; }}"
    if k != 3:  # the variant may break only at its space: "chr1:94103131 G>A"
        css += f"\ntd:{col} {{ white-space: nowrap; }}"
    return css


# Evidence table: fixed widths in percent, with the extra room for score breakdown (5) and
# PMIDs (7), the only columns that may wrap anywhere. Gene, #, score and ClinVar ID never break.
_EVIDENCE_COLUMNS = "\n".join(
    _column_css(k, w) for k, w in {1: 4, 2: 10, 3: 18, 4: 8, 5: 24, 6: 12, 7: 16, 8: 8}.items()
)

# Fixed CSS: no user or AI text in here, so it needs no escaping.
_CSS = f"""
@page {{
  size: A4;
  margin: 2cm 1.8cm 2.2cm;
  /* Margin boxes do not inherit the body font, so name it again. */
  @bottom-left {{ content: "{PDF_FOOTER}"; font: 8pt {_FONT}; color: #555; }}
  @bottom-right {{ content: "Page " counter(page) " of " counter(pages); font: 8pt {_FONT}; }}
}}
body {{ font-family: {_FONT}; font-size: 10pt; line-height: 1.4; }}
/* Blockquotes: the disclaimer on the first line, and the warning about missing sources. */
blockquote {{ font-weight: bold; background: #f2f4f7; border: 1px solid #c8ccd2;
              padding: 6px 10px; margin: 0 0 12px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 7.5pt; }}
th, td {{ border: 1px solid #999; padding: 3px; vertical-align: top; text-align: left; }}
thead {{ display: table-header-group; }}
tr {{ page-break-inside: avoid; }}
{_EVIDENCE_COLUMNS}
"""


def _no_fetch(url: str, *args: object, **kwargs: object) -> dict:
    # The report needs no images or stylesheets from outside: never let a URL in the
    # content make the server open a network connection or read a local file.
    raise ValueError(f"external resource blocked: {url}")


def build_html(data: ReportInput) -> str:
    """Full HTML page for the report, with the @page footer CSS."""
    return markdown_to_html(build_markdown(data))


def markdown_to_html(markdown: str) -> str:
    """Full HTML page for a Markdown report, with the @page footer CSS."""
    body = _md.render(markdown)
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>Variant research report</title><style>{_CSS}</style></head>"
        f"<body>{body}</body></html>"
    )


def build_pdf(data: ReportInput) -> bytes:
    """Render the report as PDF bytes."""
    return markdown_to_pdf(build_markdown(data))


def markdown_to_pdf(markdown: str) -> bytes:
    """PDF of a saved Markdown report, so the .md and .pdf downloads always match."""
    return HTML(string=markdown_to_html(markdown), url_fetcher=_no_fetch).write_pdf()

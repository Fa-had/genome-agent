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

# Fixed CSS: no user or AI text in here, so it needs no escaping.
_CSS = f"""
@page {{
  size: A4;
  margin: 2cm 1.8cm 2.2cm;
  @bottom-left {{ content: "{PDF_FOOTER}"; font-size: 8pt; color: #555; }}
  @bottom-right {{ content: "Page " counter(page) " of " counter(pages); font-size: 8pt; }}
}}
body {{ font-family: "DejaVu Sans", sans-serif; font-size: 10pt; line-height: 1.4; }}
/* The evidence table has 8 columns: small text, and long values wrap anywhere instead of
   pushing columns off the page. */
table {{ border-collapse: collapse; width: 100%; font-size: 7.5pt; }}
th, td {{ border: 1px solid #999; padding: 3px; vertical-align: top; text-align: left;
          overflow-wrap: anywhere; }}
thead {{ display: table-header-group; }}
tr {{ page-break-inside: avoid; }}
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

"""Report builder skeleton (B-03): renders the Markdown report from a Jinja2 template.

T-27 adds the PDF on top of this Markdown. Only verified claims whose sources are all in the
job's evidence set reach the evidence table: the verifier already checks this, the builder
checks again so a bug upstream can never put an unbacked citation in the report.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel, Field

from agents.state import Claim

DISCLAIMER = "Research use only. Not a diagnostic tool. Use public or anonymised data only."
# Short form for the footer on every PDF page (X-09).
PDF_FOOTER = "Research use only. Not for clinical use."

_TEMPLATES = Path(__file__).parent / "templates"


# Backslash-escaped, these render as plain text: no raw HTML, links, images, code or emphasis.
_MD_SPECIAL = frozenset("\\`*_[]<>!#|")


def escape_md(value: object) -> str:
    """One line of plain Markdown text: no HTML, links, images, code or emphasis."""
    # Claim text comes from the LLM and the filename from the user: keep each on one line, inside
    # its cell, and inert when T-27 renders the Markdown to HTML and PDF.
    text = " ".join(str(value).split())
    return "".join("\\" + ch if ch in _MD_SPECIAL else ch for ch in text)


# Markdown output, not HTML, so HTML autoescaping does not apply; table cells use escape_md.
_env = Environment(
    loader=FileSystemLoader(_TEMPLATES),
    autoescape=False,
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)
_env.filters["cell"] = escape_md


# The report users download is agents/steps/report.report_markdown; ReportInput is not wired yet.
class ReportInput(BaseModel):
    filename: str
    build: str
    n_variants: int
    n_passed_qc: int
    claims: list[Claim] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


def report_claims(claims: Iterable[Claim], evidence_ids: Iterable[str]) -> list[Claim]:
    """Claims allowed in the report: verified, and every source ID in the evidence set."""
    evidence = set(evidence_ids)
    return [c for c in claims if c.verified and set(c.source_ids) <= evidence]


def build_markdown(data: ReportInput) -> str:
    return _env.get_template("report.md.j2").render(
        disclaimer=DISCLAIMER,
        filename=data.filename,
        build=data.build,
        n_variants=data.n_variants,
        n_passed_qc=data.n_passed_qc,
        claims=report_claims(data.claims, data.evidence_ids),
    )

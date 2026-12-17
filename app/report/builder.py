"""Report builder skeleton (B-03): renders the Markdown report from a Jinja2 template.

T-27 adds the PDF on top of this Markdown. Only verified claims whose sources are all in the
job's evidence set reach the evidence table: the verifier already checks this, the builder
checks again so a bug upstream can never put an unbacked citation in the report.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel

from agents.state import Claim

DISCLAIMER = "Research use only. Not a diagnostic tool. Use public or anonymised data only."

_TEMPLATES = Path(__file__).parent / "templates"


def _cell(value: object) -> str:
    # Claim text comes from the LLM: keep it on one table row and inside its cell.
    text = " ".join(str(value).split())
    return text.replace("\\", "\\\\").replace("|", "\\|")


# Markdown output, not HTML, so HTML autoescaping does not apply; table cells use _cell.
_env = Environment(
    loader=FileSystemLoader(_TEMPLATES),
    autoescape=False,
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)
_env.filters["cell"] = _cell


class ReportInput(BaseModel):
    filename: str
    build: str
    n_variants: int
    n_passed_qc: int
    claims: list[Claim] = []
    evidence_ids: list[str] = []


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

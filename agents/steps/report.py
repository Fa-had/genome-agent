"""Placeholder report (Gate 1). FR-10 replaces it with the real Markdown + PDF report."""
import re
import uuid

from agents.state import Claim, PipelineState

DISCLAIMER = "Research use only. Not a diagnostic tool. Use public or anonymised data only."

_REASONS = {
    "filter_not_pass": "FILTER is not PASS",
    "low_qual": "QUAL below the limit",
    "missing_qual": "QUAL missing",
    "low_dp": "DP below the limit",
    "missing_dp": "DP missing",
}


def _plain(text: str) -> str:
    """LLM text as one line of plain Markdown: no links, images, HTML or code."""
    return re.sub(r"([\\`\[\]<])", r"\\\1", " ".join(text.split()))


def _findings(claims: list[Claim]) -> list[str]:
    """One list of cited sentences per variant. Unverified claims are never shown."""
    by_variant: dict[str, list[Claim]] = {}
    for claim in claims:
        if claim.verified:
            by_variant.setdefault(claim.variant_key or "?", []).append(claim)
    lines = ["", "## AI findings", ""]
    if not by_variant:
        return [*lines, "No finding passed the citation check."]
    lines.append("Written by an AI model. Each citation was checked automatically, not by an expert.")
    for key, items in by_variant.items():
        lines += ["", f"### `{key}`", ""]
        lines += [f"- {_plain(item.sentence)} ({', '.join(item.source_ids)})" for item in items]
    return lines


def dummy_report_markdown(state: PipelineState, filename: str, claims: list[Claim]) -> str:
    q = state.qc
    build = f"{state.build} (assumed: the data could not tell)" if state.build_assumed else (
        f"{state.build} ({state.build_method}, {state.build_confidence} confidence)"
    )
    lines = [
        "# Variant report (placeholder)",
        "",
        f"> {DISCLAIMER}",
        "",
        (
            "This placeholder shows what the early pipeline did. The real ranking and the PDF "
            "report come in later steps."
        ),
        "",
        "## File",
        f"- File: {filename}",
        f"- Genome build: {build}",
        "",
        "## QC summary",
        "",
        "| Measure | Count |",
        "|---|---|",
        f"| Records in the file | {state.n_records} |",
        f"| Variants (multiallelic records split) | {state.n_variants} |",
        f"| Passed QC | {state.n_passed_qc} |",
        f"| Failed QC | {state.n_variants - state.n_passed_qc} |",
    ]
    for key, count in sorted(state.qc_fail_reasons.items()):
        lines.append(f"| - {_REASONS.get(key, key)} | {count} |")
    rule = ("FILTER=PASS, " if q.pass_only else "") + f"QUAL >= {q.min_qual:g}, DP >= {q.min_dp}"
    lines += ["", f"QC rule: {rule}."]
    if state.skipped:
        lines += ["", "Skipped alleles (outside the project scope): " + ", ".join(f"{k} {v}" for k, v in sorted(state.skipped.items())) + "."]
    if state.shortlist:
        lines += ["", "## Shortlist (placeholder order: highest QUAL first)", ""]
        lines += [f"{i}. `{key}`" for i, key in enumerate(state.shortlist, 1)]
    lines += _findings(claims)
    return "\n".join(lines) + "\n"


def save_report(store, job_id: str, markdown: str) -> None:
    with store.connect() as conn:
        conn.execute(
            "INSERT INTO reports (job_id, markdown) VALUES (%s, %s) "
            "ON CONFLICT (job_id) DO UPDATE SET markdown = EXCLUDED.markdown, created_at = now()",
            (uuid.UUID(job_id), markdown),
        )

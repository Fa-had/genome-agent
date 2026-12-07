"""Placeholder report (Gate 1). FR-10 replaces it with the real Markdown + PDF report."""
import uuid

from agents.state import PipelineState

DISCLAIMER = "Research use only. Not a diagnostic tool. Use public or anonymised data only."

_REASONS = {
    "filter_not_pass": "FILTER is not PASS",
    "low_qual": "QUAL below the limit",
    "missing_qual": "QUAL missing",
    "low_dp": "DP below the limit",
    "missing_dp": "DP missing",
}


def dummy_report_markdown(state: PipelineState, filename: str) -> str:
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
            "This placeholder shows what the early pipeline did. Annotation, ranking, literature "
            "search and AI explanations come in later steps."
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
    return "\n".join(lines) + "\n"


def save_report(store, job_id: str, markdown: str) -> None:
    with store.connect() as conn:
        conn.execute(
            "INSERT INTO reports (job_id, markdown) VALUES (%s, %s) "
            "ON CONFLICT (job_id) DO UPDATE SET markdown = EXCLUDED.markdown, created_at = now()",
            (uuid.UUID(job_id), markdown),
        )

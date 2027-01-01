"""The job's Markdown report (FR-10). The PDF download is made from this same Markdown (T-27)."""
import re
import uuid
from collections import Counter
from datetime import UTC, date, datetime

from agents.state import Claim, PipelineState, result_warnings
from app.report.builder import escape_md
from llm.client import NOT_RECORDED

DISCLAIMER = "Research use only. Not a diagnostic tool. Use public or anonymised data only."

_REASONS = {
    "filter_not_pass": "FILTER is not PASS",
    "low_qual": "QUAL below the limit",
    "missing_qual": "QUAL missing",
    "low_dp": "DP below the limit",
    "missing_dp": "DP missing",
}

_SKIPPED = {"other_contig": "on contigs other than chromosomes 1-22, X, Y and MT:"}


CHECK_NOTE = (
    "Each AI claim was checked automatically against its cited source; "
    "rejected claims are not shown."
)


def review_words(status: str | None) -> str:
    """ClinVar review status in plain words: 'criteria_provided,_single_submitter' -> 'single submitter'."""
    text = " ".join((status or "").replace("_", " ").split())
    return text.removeprefix("criteria provided, ")


DASH = "–"  # shown for a missing value, never "None"
_BREAKDOWN = ("cadd", "sift", "rarity", "clinvar", "polyphen", "consequence")


def _locus(v: dict) -> str:
    chrom = str(v["chrom"])
    chrom = chrom if chrom.lower().startswith("chr") else f"chr{chrom}"
    return f"{escape_md(chrom)}:{escape_md(v['pos'])} {escape_md(v['ref'])}>{escape_md(v['alt'])}"


def _key_locus(key: str) -> str:
    """'1:94103131:G:A' -> 'chr1:94103131 G>A', as in the shortlist; other keys stay as they are."""
    parts = key.split(":")
    if len(parts) != 4:
        return escape_md(key)
    return _locus(dict(zip(("chrom", "pos", "ref", "alt"), parts, strict=True)))


def claim_text(sentence: str) -> str:
    """An AI sentence for the reader: ClinVar terms in plain words, normal hyphens.

    Same rule as claimText in frontend/lib/variant-display.ts. Only words made of letters change,
    so NM_000350.3 and c.12_14del stay. The saved claim, which the verifier checked, is not changed.
    """
    text = re.sub("[\u2010\u2011]", "-", sentence)
    return re.sub(
        r"\b[A-Za-z][a-z]+(?:,?_[a-z]+)+\b", lambda m: m.group().replace("_", " "), text
    )


def _cell(value: object) -> str:
    return DASH if value is None or value == "" else escape_md(value)


def _variant_line(rank: int, v: dict) -> str:
    """'1. ABCA4 · score 15 · chr1:94103131 G>A', plus ClinVar when there is a record."""
    score = "-" if v.get("priority_score") is None else f"{v['priority_score']:g}"
    line = f"{rank}. {escape_md(v.get('gene') or 'no gene')} · score {score} · {_locus(v)}"
    if v.get("clinvar_sig"):
        sig = escape_md(v["clinvar_sig"].replace("_", " "))
        review = review_words(v.get("clinvar_review"))
        line += f" · ClinVar: {sig}" + (f" ({escape_md(review)})" if review else "")
    return line


def _evidence_table(shortlist: list[dict], claims: list[Claim]) -> list[str]:
    """One row per shortlisted variant, in rank order. Every value goes through escape_md."""
    verified = Counter(c.variant_key for c in claims if c.verified)
    lines = [
        "", "## Evidence table", "",
        (
            "| # | Gene | Variant | Research priority score | Score breakdown | ClinVar ID "
            "| PMIDs | Verified claims |"
        ),
        "|---|---|---|---|---|---|---|---|",
    ]
    for rank, v in enumerate(shortlist, 1):
        parts = v.get("score_breakdown") or {}
        # "Not in gnomAD" counts as rare (SRS 4.4), so say where those points come from.
        flags = v.get("flags") or []
        rarity = (
            " (not in gnomAD)" if "missing_gnomad" in flags
            else " (gnomAD not checked)" if "gnomad_not_checked" in flags else ""
        )
        breakdown = ", ".join(
            f"{k}{rarity if k == 'rarity' else ''} {parts[k]:g}"
            for k in _BREAKDOWN if parts.get(k) is not None
        )
        score = v.get("priority_score")
        key = f"{v['chrom']}:{v['pos']}:{v['ref']}:{v['alt']}"  # same form as Claim.variant_key
        cells = [
            str(rank), _cell(v.get("gene")), _locus(v),
            _cell(None if score is None else f"{score:g}"), _cell(breakdown),
            _cell(v.get("clinvar_id")), _cell(", ".join(map(str, v.get("pmids") or []))),
            _cell(verified[key]),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _ai_models(usage: dict, has_findings: bool) -> str:
    """The models that gave a valid answer: those asked by this job, then those of cached ones."""
    new, cached = usage.get("models", []), usage.get("cached_models", [])
    parts = [
        # Not "of an earlier run": a retry can repeat a prompt of this same run.
        escape_md(m) + (", some answers from cache" if m in cached else "")
        for m in new
    ]
    parts += [
        f"{escape_md(m)} (cached answer)" if m == NOT_RECORDED
        else f"{escape_md(m)}, from cache of an earlier run"
        for m in cached if m not in new
    ]
    if not parts and has_findings:  # a job that was started before cached answers were recorded
        parts = [NOT_RECORDED + ("" if usage.get("requests") else " (cached answer)")]
    return "; ".join(parts) or "none used"


def _methods(
    state: PipelineState, rule: str, usage: dict, today: date, has_findings: bool
) -> list[str]:
    models = _ai_models(usage, has_findings)
    # Findings without a new request can only come from the cache.
    from_cache = usage.get("cached_models") or (has_findings and not usage.get("requests"))
    new = "new AI " if from_cache else ""
    requests = usage.get("requests", 0)
    noun = "request" if requests == 1 else "requests"
    tokens = usage.get("tokens_in", 0) + usage.get("tokens_out", 0)
    return [
        "", "## Methods", "",
        f"- Report date: {today.isoformat()} (UTC)",
        f"- Genome build: {escape_md(state.build or 'unknown')}",
        f"- QC rule: {rule}",
        f"- AI provider (model): {models}",
        f"- AI use: {requests} {new}{noun}, {tokens} tokens",
        f"- {CHECK_NOTE}",
    ]


def _findings(claims: list[Claim], shortlist: list[dict]) -> list[str]:
    """One list of cited sentences per variant. Unverified claims are never shown."""
    by_variant: dict[str, list[Claim]] = {}
    for claim in claims:
        if claim.verified:
            by_variant.setdefault(claim.variant_key or "?", []).append(claim)
    genes = {f"{v['chrom']}:{v['pos']}:{v['ref']}:{v['alt']}": v.get("gene") for v in shortlist}
    lines = ["", "## AI findings", ""]
    if not by_variant:
        return [*lines, "No finding passed the citation check."]
    lines.append("Written by an AI model. Each citation was checked automatically, not by an expert.")
    for key, items in by_variant.items():
        gene = f"{escape_md(genes[key])} · " if genes.get(key) else ""
        lines += ["", f"### {gene}{_key_locus(key)}", ""]
        lines += [
            f"- {escape_md(claim_text(item.sentence))} ({escape_md(', '.join(item.source_ids))})"
            for item in items
        ]
    return lines


def report_markdown(
    state: PipelineState,
    filename: str,
    claims: list[Claim],
    shortlist: list[dict] | None = None,
    usage: dict | None = None,
    today: date | None = None,
) -> str:
    """The report. `shortlist` rows come in rank order (research priority score, best first)."""
    build = f"{state.build} (assumed: the data could not tell)" if state.build_assumed else (
        f"{state.build} ({state.build_method}, {state.build_confidence} confidence)"
    )
    lines = [
        f"> **{DISCLAIMER}**",  # first line and bold, so no reader can miss it
        "",
        "# Variant research report",
        "",
        *(
            line
            for warning in result_warnings(state.annotation_incomplete, state.clinvar_missing)
            for line in (f"> **{warning}.**", "")
        ),
        "## File",
        f"- File: {escape_md(filename)}",
        f"- Genome build: {escape_md(build)}",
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
    if state.skipped:
        skipped = ", ".join(f"{escape_md(_SKIPPED.get(k, k))} {v}" for k, v in sorted(state.skipped.items()))
        lines += ["", f"Skipped alleles (outside the project scope): {skipped}."]
    if shortlist:
        lines += ["", "## Shortlist (by research priority score)", ""]
        lines += [_variant_line(i, v) for i, v in enumerate(shortlist, 1)]
        lines += _evidence_table(shortlist, claims)
    lines += _findings(claims, shortlist or [])
    lines += _methods(
        state, state.qc.rule, usage or {}, today or datetime.now(UTC).date(),
        has_findings=any(claim.verified for claim in claims),
    )
    return "\n".join(lines) + "\n"


def save_report(store, job_id: str, markdown: str) -> None:
    with store.writing(uuid.UUID(job_id)) as conn:
        conn.execute(
            "INSERT INTO reports (job_id, markdown) VALUES (%s, %s) "
            "ON CONFLICT (job_id) DO UPDATE SET markdown = EXCLUDED.markdown, created_at = now()",
            (uuid.UUID(job_id), markdown),
        )

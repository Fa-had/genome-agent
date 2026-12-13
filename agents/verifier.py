"""Citation verifier v1 (T-25): deterministic checks only, no LLM calls, no database.

A claim is verified only if every source ID is in the job's evidence set, and every
``VCV:`` ID also matches a ClinVar record. Rejected claims never reach the report.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from agents.state import Claim


def _vcv_number(value: object) -> str | None:
    """Normalise "VCV:000012345", "VCV000012345" or "12345" to "12345"."""
    text = str(value).strip().upper()
    text = text.removeprefix("VCV").removeprefix(":")
    if not text.isdigit():
        return None
    return text.lstrip("0") or "0"


def _clinvar_ids(records: Iterable[Any]) -> set[str]:
    """Accept ClinvarRecord objects, dicts with ``variation_id``, or plain IDs."""
    ids: set[str] = set()
    for record in records:
        if isinstance(record, Mapping):
            raw = record.get("variation_id")
        else:
            raw = getattr(record, "variation_id", record)
        number = _vcv_number(raw) if raw is not None else None
        if number is not None:
            ids.add(number)
    return ids


def _reject_reason(claim: Claim, evidence: set[str], clinvar: set[str]) -> str | None:
    for source_id in claim.source_ids:
        if source_id not in evidence:
            return f"{source_id} is not in the evidence set"
        if source_id.upper().startswith("VCV:"):
            number = _vcv_number(source_id)
            if number is None or number not in clinvar:
                return f"{source_id} has no matching ClinVar record"
    return None


def verify(
    claims: Iterable[Claim],
    evidence_ids: Iterable[str],
    clinvar_records: Iterable[Any],
) -> list[Claim]:
    """Return copies of ``claims`` with ``verified`` and ``reject_reason`` set."""
    evidence = set(evidence_ids)
    clinvar = _clinvar_ids(clinvar_records)
    checked: list[Claim] = []
    for claim in claims:
        reason = _reject_reason(claim, evidence, clinvar)
        checked.append(
            claim.model_copy(update={"verified": reason is None, "reject_reason": reason})
        )
    return checked

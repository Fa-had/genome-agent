"""T-34: how many of 20 injected wrong claims does the citation verifier reject?

The claims were written by hand from real claims and committed before the verifier was run on
them. They are separate from the 20 in tests/agents/fixtures, which the verifier was built to
reject, so those can not measure it.
"""

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from agents.citation_verifier import Evidence, verify_evidence
from agents.state import Claim

INJECTED = Path(__file__).parent / "injected_claims.json"


def load_injected(path: Path = INJECTED) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def check_injected(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each wrong claim with the verifier's reject_reason. None means it was missed."""
    results = []
    for item in data["claims"]:
        fields = {k: v for k, v in data["evidence"][item["variant_key"]].items() if k != "job_id"}
        claim = Claim(
            sentence=item["sentence"], source_ids=item["source_ids"], variant_key=item["variant_key"]
        )
        # One at a time: a second claim about the same variant must not be rejected as a duplicate.
        checked = verify_evidence([claim], Evidence(**fields))[0]
        results.append({**item, "reject_reason": checked.reject_reason})
    return results


def by_kind(results: Iterable[Mapping[str, Any]]) -> dict[str, tuple[int, int]]:
    """Kind of error -> (rejected, injected)."""
    counts: dict[str, tuple[int, int]] = {}
    for item in results:
        caught, total = counts.get(item["kind"], (0, 0))
        counts[item["kind"]] = caught + (item["reject_reason"] is not None), total + 1
    return counts

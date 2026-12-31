"""T-34: citation validity and the verifier on/off ablation, from jobs that are already saved.

Read-only and without AI: the first AI answers come from api_cache. A prompt that is not in the
cache is counted as missing, never sent to a provider.
"""

import re
from collections.abc import Collection, Iterable, Mapping
from typing import Any
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row

from agents.citation_verifier import DUPLICATE_CLAIM, Evidence, verify_evidence
from agents.explain import explain_variant
from agents.pipeline import _evidence, _load_sources
from agents.state import EXPLAIN_TOP, Claim
from llm import client

# Our own pattern, so the verifier does not check itself.
_WRITTEN_ID = re.compile(r"\b(PMID|VCV)[:\s]*0*(\d+)", re.IGNORECASE)

JOBS = """
SELECT id FROM jobs WHERE state = 'done' AND EXISTS (SELECT 1 FROM claims WHERE job_id = jobs.id)
ORDER BY created_at DESC
"""
SHORTLIST = """
SELECT concat_ws(':', chrom, pos, ref, alt) AS key FROM variants
WHERE job_id = %s AND shortlisted ORDER BY rank LIMIT %s
"""
SHOWN = """
SELECT c.sentence, c.source_ids, concat_ws(':', v.chrom, v.pos, v.ref, v.alt) AS key
FROM claims c JOIN variants v ON v.id = c.variant_id WHERE c.job_id = %s AND c.verified
"""


class ReadOnlyStore:
    """What the pipeline's read functions need from a JobStore, on a connection that can not write."""

    run_id = None

    def __init__(self, url: str):
        self.url = url
        self.events: list[str] = []

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(
            self.url, autocommit=True, row_factory=dict_row,
            options="-c default_transaction_read_only=on",
        )

    def add_event(self, job_id, step, message, level="info") -> None:
        self.events.append(message)


def _ids(text: str) -> set[tuple[str, int]]:
    return {(kind.upper(), int(number)) for kind, number in _WRITTEN_ID.findall(text)}


def cites_only(sentence: str, source_ids: Iterable[str], evidence_ids: Collection[str]) -> bool:
    """Whether every cited ID, also one written in the sentence, is in the evidence set."""
    cited = list(source_ids)
    known = {pair for source_id in evidence_ids for pair in _ids(source_id)}
    return bool(cited) and set(cited) <= set(evidence_ids) and _ids(sentence) <= known


async def cached_first_answer(
    store: ReadOnlyStore, job_id, source: Mapping[str, Any]
) -> tuple[list[Claim], str] | None:
    """The AI's first answer for one variant and its model, or None if it is not in the cache."""
    store.events.clear()
    not_cached = client.LLMError("not in the cache")
    # _run_chain is where providers are asked. Blocked here, so this can never make a live call.
    with patch.object(client, "_run_chain", side_effect=not_cached):
        try:
            claims = await explain_variant(
                store, job_id, source["row"], source["row"], source["clinvar"], source["papers"]
            )
        except client.LLMError:
            return None
    return claims, store.events[-1].removeprefix(client.CACHED_EVENT)


def judge(claims: list[Claim], evidence: Evidence) -> dict[str, int]:
    """Counts for one first answer. A duplicate is not wrong, so it is counted apart."""
    reasons = [claim.reject_reason or "" for claim in verify_evidence(claims, evidence)]
    duplicates = sum(reason.startswith(DUPLICATE_CLAIM) for reason in reasons)
    return {
        "claims": len(claims),
        "valid_ids": sum(cites_only(c.sentence, c.source_ids, evidence.source_ids) for c in claims),
        "rejected": sum(bool(reason) for reason in reasons) - duplicates,
        "duplicates": duplicates,
    }


async def measure(stores: Iterable[ReadOnlyStore]) -> dict[str, Any]:
    """Citation validity of all shown claims, and each distinct first answer without the verifier."""
    out: dict[str, Any] = {"shown": 0, "shown_valid": 0, "jobs": 0, "models": {}, "reasons": {}}
    answers: dict[tuple, dict[str, int]] = {}
    missing: set[tuple] = set()
    for store in stores:
        await _measure_one(store, out, answers, missing)
    out |= {"answers": len(answers), "missing": len(missing)}
    for name in ("claims", "valid_ids", "rejected", "duplicates"):
        out[name] = sum(counts[name] for counts in answers.values())
    return out


async def _measure_one(
    store: ReadOnlyStore, out: dict[str, Any], answers: dict[tuple, dict[str, int]], missing: set
) -> None:
    """Add the jobs of one database to `out`, `answers` and `missing`."""
    with store.connect() as conn:
        jobs = [row["id"] for row in conn.execute(JOBS).fetchall()]
        shown = {job: conn.execute(SHOWN, (job,)).fetchall() for job in jobs}
        shortlists = {job: conn.execute(SHORTLIST, (job, EXPLAIN_TOP)).fetchall() for job in jobs}
    for job in jobs:
        out["jobs"] += 1
        keys = {row["key"] for row in (*shown[job], *shortlists[job])}
        sources = _load_sources(store, job, sorted(keys))
        for row in shown[job]:
            out["shown"] += 1
            evidence_ids = _evidence(sources.get(row["key"])).source_ids
            out["shown_valid"] += cites_only(row["sentence"], row["source_ids"], evidence_ids)
        for key in (row["key"] for row in shortlists[job]):
            source = sources[key]
            evidence = _evidence(source)
            if not evidence.source_ids:
                continue
            if (found := await cached_first_answer(store, job, source)) is None:
                missing.add((job, key))
                continue
            claims, model = found
            # Jobs that ran the same file share the cached answer: count it once.
            same = (key, tuple(claim.sentence for claim in claims))
            if same in answers:
                continue
            answers[same] = judge(claims, evidence)
            out["models"][model] = out["models"].get(model, 0) + 1
            for claim in verify_evidence(claims, evidence):
                if claim.reject_reason:
                    code = claim.reject_reason.split(":")[0]
                    out["reasons"][code] = out["reasons"].get(code, 0) + 1

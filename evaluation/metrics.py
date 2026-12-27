"""Ranking metrics for the evaluation harness: recall@k and precision@k."""

from collections.abc import Collection, Sequence


def _hits_in_top(ranked: Sequence[str], positives: Collection[str], k: int) -> int:
    if k <= 0:
        raise ValueError("k must be positive")
    if not positives:
        raise ValueError("positives must not be empty")
    return len(set(ranked[:k]) & set(positives))


def recall_at_k(ranked: Sequence[str], positives: Collection[str], k: int) -> float:
    """Share of all positives found in the top k of the ranking."""
    return _hits_in_top(ranked, positives, k) / len(set(positives))


def precision_at_k(ranked: Sequence[str], positives: Collection[str], k: int) -> float:
    """Share of the top k that are positives.

    Divides by k even when the ranking is shorter, so a short list is not rewarded.
    """
    return _hits_in_top(ranked, positives, k) / k

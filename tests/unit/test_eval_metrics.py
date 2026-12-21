import pytest

from evaluation.metrics import precision_at_k, recall_at_k

RANKED = ["a", "x", "b", "y", "c"]
POSITIVES = {"a", "b", "c", "d"}


def test_recall_counts_positives_in_top_k():
    assert recall_at_k(RANKED, POSITIVES, 3) == 0.5
    assert recall_at_k(RANKED, POSITIVES, 5) == 0.75


def test_precision_counts_share_of_top_k():
    assert precision_at_k(RANKED, POSITIVES, 3) == pytest.approx(2 / 3)
    assert precision_at_k(RANKED, POSITIVES, 1) == 1.0


def test_short_ranking_divides_by_k():
    assert precision_at_k(["a"], POSITIVES, 4) == 0.25


def test_recall_ceiling_when_positives_exceed_k():
    # Why the task asks for recall@30 too: with 30 positives, recall@20 tops out at 20/30.
    positives = {f"p{i}" for i in range(30)}
    ranked = sorted(positives) + ["n"]
    assert recall_at_k(ranked, positives, 20) == pytest.approx(20 / 30)
    assert recall_at_k(ranked, positives, 30) == 1.0


def test_duplicate_positives_do_not_inflate_recall():
    assert recall_at_k(["a"], ["a", "a", "b"], 1) == 0.5


@pytest.mark.parametrize("k", [0, -1])
def test_rejects_non_positive_k(k):
    with pytest.raises(ValueError):
        recall_at_k(RANKED, POSITIVES, k)


def test_rejects_empty_positives():
    with pytest.raises(ValueError):
        precision_at_k(RANKED, set(), 3)

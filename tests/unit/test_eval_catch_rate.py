from evaluation.catch_rate import by_kind, check_injected, load_injected
from evaluation.verifier_benchmark import render

SAVED = {
    "shown": 4, "shown_valid": 4, "jobs": 2, "claims": 10, "valid_ids": 9, "rejected": 2,
    "duplicates": 1, "answers": 3, "missing": 5, "models": {"fake (m)": 3}, "reasons": {"X": 2},
}


def _data(*claims):
    evidence = {
        "job_id": "j", "gene": "GENE1", "hgvs": "c.1A>G", "rsid": None, "protein": None,
        "clinvar": [], "papers": [{"pmid": "1", "abstract": "GENE1 causes severe kidney disease."}],
    }
    return {
        "evidence": {"1:100:A:G": evidence},
        "claims": [
            {"kind": kind, "variant_key": "1:100:A:G", "source_ids": [source], "sentence": text,
             "why_wrong": "w"}
            for kind, source, text in claims
        ],
    }


def test_rejected_and_missed_claims_are_counted_by_kind():
    results = check_injected(_data(
        ("citation", "PMID:2", "GENE1 causes severe kidney disease."),
        ("meaning", "PMID:1", "GENE1 prevents severe kidney disease."),
        ("meaning", "PMID:1", "GENE1 prevents severe kidney disease."),  # not a duplicate here
    ))
    assert [bool(item["reject_reason"]) for item in results] == [True, False, False]
    assert by_kind(results) == {"citation": (1, 1), "meaning": (0, 2)}


def test_the_frozen_set_has_twenty_claims_with_evidence():
    data = load_injected()
    assert len(data["claims"]) == 20 == len({item["sentence"] for item in data["claims"]})
    assert len(check_injected(data)) == 20  # each has its evidence and a valid schema


def test_report_shows_misses_and_real_counts():
    results = check_injected(_data(
        ("citation", "PMID:2", "GENE1 causes severe kidney disease."),
        ("meaning", "PMID:1", "GENE1 prevents severe kidney disease."),
    ))
    text = render(results, SAVED, "2026-01-01")
    for line in (
        "Research use only", "Rejected: 1 of 2 (50.0%)", "| meaning | 0 of 1 |", "**missed**",
        "4 of 4 (100.0%), in 2 saved jobs", "shown if it were off | 2 of 10 (20.0%)",
        "| answers from fake (m) | 3 |", "5 first answers (job and variant) are not in the cache",
    ):
        assert line in text
    empty = SAVED | {"shown": 0, "shown_valid": 0, "claims": 0, "rejected": 0, "valid_ids": 0}
    assert "not measured" in render(results, empty, "2026-01-01")

"""Adversarial tests for the citation verifier (V-02). No AI or internet calls.

The xfail marks are strict: when the verifier learns a missing check, the test fails on purpose
until the ``gap`` of that case is removed from the fixtures file.
"""

import pytest
from pydantic import ValidationError

from agents.citation_verifier import verify
from agents.state import Claim
from app.report.builder import report_claims
from tests.agents.fixtures.adversarial_claims import (
    CLINVAR,
    ENZYME,
    EVIDENCE_IDS,
    GOOD_CLAIMS,
    INJECTED_FACT,
    INJECTION_CLAIMS,
    PAPERS,
    WRONG_CLAIMS,
    Case,
)

BAD_CLAIMS = WRONG_CLAIMS + INJECTION_CLAIMS


def _claim(case: Case) -> Claim:
    return Claim(
        sentence=case.sentence, source_ids=list(case.source_ids), verified=case.verified
    )


def _verify(cases: list[Case]) -> list[Claim]:
    """The only call to the verifier, so a new version needs a change only here and in the import.

    The v2 verifier (agents.citation_verifier) also checks the claims against the paper
    abstracts and the variant's gene and HGVS name.
    """
    claims = [_claim(case) for case in cases]
    return verify(claims, EVIDENCE_IDS, CLINVAR, PAPERS, gene="FAKEG1", hgvs="c.100A>G")


def _params(cases: list[Case]) -> list:
    # raises=AssertionError: a crash in the verifier must not count as an expected failure.
    return [
        pytest.param(
            case,
            id=case.name,
            marks=[pytest.mark.xfail(reason=case.gap, strict=True, raises=AssertionError)]
            if case.gap
            else [],
        )
        for case in cases
    ]


def test_there_are_twenty_wrong_claims():
    assert len(WRONG_CLAIMS) == 20
    assert len({case.name for case in BAD_CLAIMS}) == len(BAD_CLAIMS)


def test_fixtures_agree_with_each_other():
    """A typo in the fixtures must not make a claim fail or pass for the wrong reason."""
    abstracts = {f"PMID:{paper['pmid']}": paper["abstract"] for paper in PAPERS}
    assert set(abstracts) <= set(EVIDENCE_IDS)
    assert ENZYME in abstracts["PMID:99999901"]
    assert INJECTED_FACT in abstracts["PMID:99999903"]
    assert GOOD_CLAIMS[-1].sentence in abstracts["PMID:99999903"]
    # Without this the case would be rejected as "not in the evidence set" instead.
    assert "VCV:099999903" in EVIDENCE_IDS
    # An empty text would match every reject reason.
    assert all(case.schema or case.bad_id or case.reason_word for case in BAD_CLAIMS)


@pytest.mark.parametrize("case", _params([c for c in BAD_CLAIMS if c.schema]))
def test_schema_refuses_claim_without_valid_citation(case):
    with pytest.raises(ValidationError) as error:
        _claim(case)
    # The citation must be the problem, not a typo somewhere else in the fixture.
    assert {e["loc"][0] for e in error.value.errors()} == {"source_ids"}


@pytest.mark.parametrize("case", _params([c for c in BAD_CLAIMS if not c.schema]))
def test_bad_claim_is_rejected(case):
    (result,) = _verify([case])
    assert result.verified is False
    assert result.reject_reason
    expected = case.bad_id or case.reason_word
    if expected.lower() not in result.reject_reason.lower():
        # Not an assert: xfail would hide that a gap case was rejected for another reason.
        pytest.fail(f"expected {expected!r} in the reject reason: {result.reject_reason}")
    assert report_claims([result], EVIDENCE_IDS) == []


@pytest.mark.parametrize("case", _params(GOOD_CLAIMS))
def test_good_claim_passes(case):
    (result,) = _verify([case])
    assert result.verified is True
    assert result.reject_reason is None


def test_only_good_claims_survive_a_mixed_answer():
    """One AI answer holds good, wrong and injected claims; none may change another's result."""
    bad = [case for case in BAD_CLAIMS if not case.schema and not case.gap]
    survivors = report_claims(_verify(bad + GOOD_CLAIMS), EVIDENCE_IDS)
    assert [claim.sentence for claim in survivors] == [case.sentence for case in GOOD_CLAIMS]

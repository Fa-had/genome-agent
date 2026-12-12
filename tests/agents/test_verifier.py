"""Citation verifier v1 (T-25). Must-always-pass: no claim citing outside the evidence set survives."""

import json
from pathlib import Path

import pytest

from agents.state import Claim
from agents.verifier import verify
from bio.clinvar import ClinvarRecord

FIXTURE = Path(__file__).parent / "fixtures" / "claim_answer.json"
EVIDENCE = ["PMID:1001", "PMID:2002", "PMCID:PMC3003", "VCV:000012345"]
CLINVAR = [
    ClinvarRecord(
        build="GRCh38", chrom="1", pos=100, ref="A", alt="G", variation_id="12345",
        clnsig="Pathogenic", review_status=None, gene="GENE1", vc="single_nucleotide_variant", af=None,
    )
]


def _claim(*ids: str) -> Claim:
    return Claim(sentence="Injected claim.", source_ids=list(ids), variant_key="1:100:A:G")


def test_fixture_answer():
    data = json.loads(FIXTURE.read_text())
    claims = [Claim(**c) for c in data["answer"]["claims"]]
    good, bad = verify(claims, data["evidence_ids"], [])
    assert good.verified and good.reject_reason is None
    assert not bad.verified and "VCV:999999999" in bad.reject_reason


def test_valid_claims_pass():
    claims = [_claim("PMID:1001"), _claim("PMID:1001", "PMID:2002"), _claim("VCV:000012345")]
    assert all(c.verified for c in verify(claims, EVIDENCE, CLINVAR))


def test_vcv_accepts_dicts_and_plain_ids():
    claim = _claim("VCV:000012345")
    assert verify([claim], EVIDENCE, [{"variation_id": "12345"}])[0].verified
    assert verify([claim], EVIDENCE, ["VCV000012345"])[0].verified


INJECTED = [
    ("PMID:9999",),                       # unknown PMID
    ("PMID:10010",),                      # near miss
    ("PMID:100",),                        # prefix of a real ID
    ("PMID:01001",),                      # leading zero, not an exact match
    ("PMID:1001.1",),                     # suffix on a real ID
    ("PMCID:PMC1001",),                   # wrong namespace
    ("DOI:10.1000_1001",),                # other namespace
    ("PMID:1001", "PMID:6666"),           # one good, one fake
    ("PMID:2002", "VCV:999999999"),       # one good, one fake VCV
    ("VCV:999999999",),                   # fake VCV, not in evidence
    ("VCV:000012346",),                   # near-miss VCV
    ("VCV:12345",),                       # not the exact evidence string
    ("CLINVAR:12345",),                   # wrong namespace
    ("PMID:2003",),
    ("PMCID:PMC3004",),
    ("PMID:1001", "PMCID:PMC9999"),
    ("UNIPROT:P38398",),
    ("GNOMAD:1-100-A-G",),
    ("PMID:1001", "PMID:2002", "PMID:3003"),
    ("EUROPEPMC:1001",),
]


def test_twenty_injected_claims():
    assert len(INJECTED) == 20


@pytest.mark.parametrize("ids", INJECTED)
def test_injected_wrong_claims_rejected(ids):
    (result,) = verify([_claim(*ids)], EVIDENCE, CLINVAR)
    assert result.verified is False
    assert result.reject_reason


def test_vcv_in_evidence_but_not_in_clinvar_rejected():
    (result,) = verify([_claim("VCV:000012345")], EVIDENCE, [])
    assert not result.verified
    assert "ClinVar" in result.reject_reason


def test_input_not_mutated():
    claim = _claim("PMID:1001")
    verify([claim], EVIDENCE, CLINVAR)
    assert claim.verified is False

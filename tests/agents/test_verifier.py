"""Citation verifier (T-25). Must-always-pass: no claim citing outside the evidence set survives."""

import asyncio
import json
from pathlib import Path

import pytest

from agents.citation_verifier import Evidence, verify, verify_with_retry
from agents.state import Claim
from bio.clinvar import ClinvarRecord

FIXTURE = Path(__file__).parent / "fixtures" / "claim_answer.json"
EVIDENCE = ["PMID:1001", "PMID:2002", "PMCID:PMC3003", "VCV:000012345"]
CLINVAR = [
    ClinvarRecord(
        build="GRCh38", chrom="1", pos=100, ref="A", alt="G", variation_id="12345",
        clnsig="Pathogenic", review_status="reviewed_by_expert_panel", gene="GENE1", vc="single_nucleotide_variant", af=None,
    )
]


ABSTRACT = "We sequenced GENE1 in families with breast tumours. c.1A>G reduced protein stability."
PAPERS = [{"pmid": pmid, "abstract": ABSTRACT} for pmid in ("1001", "2002")]
# True for the ClinVar record and for both papers, so only the source IDs decide.
SENTENCE = "The GENE1 change is Pathogenic and was seen in families with breast tumours."


def _claim(*ids: str, sentence: str = SENTENCE) -> Claim:
    return Claim(sentence=sentence, source_ids=list(ids), variant_key="1:100:A:G")


def _verify(*claims: Claim, clinvar=CLINVAR, papers=PAPERS, hgvs="NM_000001.1:c.1A>G"):
    return verify(claims, EVIDENCE, clinvar, papers, gene="GENE1", hgvs=hgvs)


def _record(clnsig="Pathogenic", review="reviewed_by_expert_panel", gene="GENE1"):
    return {"variation_id": "12345", "clnsig": clnsig, "review_status": review, "gene": gene}


def _clinvar_claim(sentence, **record):
    (result,) = _verify(_claim("VCV:000012345", sentence=sentence), clinvar=[_record(**record)])
    return result


def _paper_claim(sentence, **kwargs):
    (result,) = _verify(_claim("PMID:1001", sentence=sentence), **kwargs)
    return result


def test_fixture_answer():
    data = json.loads(FIXTURE.read_text())
    claims = [Claim(**c) for c in data["answer"]["claims"]]
    papers = [{"pmid": "1001", "abstract": "GENE1 had a single nucleotide substitution."}]
    good, bad = verify(claims, data["evidence_ids"], [], papers, gene="GENE1")
    assert good.verified and good.reject_reason is None
    assert not bad.verified and "VCV:999999999" in bad.reject_reason


def test_valid_claims_pass():
    claims = [_claim("PMID:1001"), _claim("PMID:1001", "PMID:2002"), _claim("VCV:000012345")]
    claims.append(_claim("VCV:000012345", "PMID:1001"))
    assert [c.reject_reason for c in _verify(*claims)] == [None] * 4


@pytest.mark.parametrize("sentence, record", [
    ("ClinVar classifies this variant as pathogenic.", {}),
    ("ClinVar lists NM_000001.1:c.1A>G (p.Arg1Gly, R1G) in GENE1 as Pathogenic.", {}),
    ("The record was reviewed by an expert panel.", {}),
    ("It has a 3-star review and is pathogenic.", {}),
    ("It is likely pathogenic.", {"clnsig": "Likely_pathogenic"}),
    ("It is pathogenic or likely pathogenic.", {"clnsig": "Pathogenic/Likely_pathogenic"}),
    ("It is a VUS.", {"clnsig": "Uncertain_significance"}),
    ("ClinVar has conflicting classifications of pathogenicity.",
     {"clnsig": "Conflicting_classifications_of_pathogenicity"}),
    ("With multiple submitters and no conflicts it has two stars and is benign.",
     {"clnsig": "Benign", "review": "criteria_provided,_multiple_submitters,_no_conflicts"}),
    ("No assertion criteria were provided for this benign record.",
     {"clnsig": "Benign", "review": "no_assertion_criteria_provided"}),
    ("ClinVar lists a drug response.", {"clnsig": "drug_response"}),
])
def test_correct_clinvar_claim_passes(sentence, record):
    assert _clinvar_claim(sentence, **record).reject_reason is None


@pytest.mark.parametrize("sentence, record, reason", [
    ("ClinVar classifies it as benign.", {}, "significance"),
    ("It is likely pathogenic.", {}, "significance"),
    ("It is pathogenic.", {"clnsig": "Likely_pathogenic"}, "significance"),
    ("It is pathogenic.", {"clnsig": "Pathogenic/Likely_pathogenic"}, "significance"),
    ("It is pathogenic.", {"clnsig": None}, "significance"),
    ("It is not pathogenic.", {}, "significance"),
    ("It is nonpathogenic.", {}, "significance"),
    ("It isn't considered pathogenic.", {}, "significance"),
    ("This GENE2 variant is pathogenic.", {}, "gene GENE2"),
    ("This GENE10 variant is pathogenic.", {}, "gene GENE10"),
    ("This brca2 variant is pathogenic.", {}, "gene brca2"),
    ("This TTN variant is pathogenic.", {}, "gene TTN"),
    ("This GENE1 variant is pathogenic.", {"gene": None}, "gene GENE1"),
    ("It is pathogenic with 4 stars.", {}, "review status"),
    ("It is pathogenic with one star.", {}, "review status"),
    ("It was not reviewed by an expert panel.", {}, "review status"),
    ("It was reviewed by an expert panel.", {"review": None}, "review status"),
    ("It is pathogenic, from a single submitter.", {}, "review status"),
    ("This variant causes early hair loss.", {}, "states no ClinVar"),
])
def test_wrong_clinvar_claim_rejected(sentence, record, reason):
    result = _clinvar_claim(sentence, **record)
    assert not result.verified and reason in result.reject_reason


@pytest.mark.parametrize("sentence", [
    "GENE1 was sequenced in families with a breast tumour.",
    "The change C.1A>G reduced protein stability.",  # HGVS name instead of the gene
])
def test_correct_paper_claim_passes(sentence):
    assert _paper_claim(sentence).reject_reason is None


@pytest.mark.parametrize("sentence, reason", [
    ("GENE1 regulates circadian rhythm in zebrafish.", "too few shared words"),
    ("GENE1 was studied in families.", "too few shared words"),  # one content word
    ("GENE1 variants were found in patients in this study.", "too few shared words"),
    ("Families had breast tumours.", "do not share the gene"),
    ("GENE10 was sequenced in families with breast tumours.", "do not share the gene"),
    ("c.1A>GT was sequenced in families with breast tumours.", "do not share the gene"),
])
def test_paper_claim_without_overlap_rejected(sentence, reason):
    result = _paper_claim(sentence)
    assert not result.verified and reason in result.reject_reason


def test_gene_only_in_the_claim_rejected():
    papers = [{"pmid": "1001", "abstract": "Families with breast tumours were sequenced."}]
    assert "do not share the gene" in _paper_claim(SENTENCE, papers=papers).reject_reason


@pytest.mark.parametrize("papers", [[], [{"pmid": "1001", "abstract": None}],
                                    [{"pmid": "1001", "abstract": " "}]])
def test_missing_abstract_rejected(papers):
    result = _paper_claim(SENTENCE, papers=papers)
    assert not result.verified and "no abstract to check" in result.reject_reason


def test_every_cited_paper_must_support_the_claim():
    papers = [PAPERS[0], {"pmid": "2002", "abstract": "GENE1 and circadian rhythm."}]
    (result,) = _verify(_claim("PMID:1001", "PMID:2002"), papers=papers)
    assert not result.verified and "PMID:2002" in result.reject_reason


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
    (result,) = _verify(_claim(*ids))
    assert result.verified is False
    assert result.reject_reason


def test_vcv_in_evidence_but_not_in_clinvar_rejected():
    (result,) = _verify(_claim("VCV:000012345"), clinvar=[])
    assert not result.verified
    assert "ClinVar" in result.reject_reason


def test_input_not_mutated():
    claim = _claim("PMID:1001")
    assert _verify(claim)[0].verified
    assert claim.verified is False


@pytest.mark.parametrize("text", ["PMID:9999", "pmid 9999", "PMCID: PMC1", "VCV000099999"])
def test_unknown_id_inside_the_sentence_rejected(text):
    (result,) = _verify(_claim("PMID:1001", sentence=f"{SENTENCE[:-1]} ({text})."))
    assert not result.verified and "in the sentence" in result.reject_reason


def test_known_id_inside_the_sentence_passes():
    claim = _claim("PMID:1001", sentence=f"{SENTENCE[:-1]} (PMID 1001, VCV000012345).")
    assert _verify(claim)[0].verified


RETRY_EVIDENCE = Evidence(clinvar=CLINVAR, papers=PAPERS, gene="GENE1", hgvs="c.1A>G")
GOOD = _claim("PMID:1001")
WRONG = _claim("VCV:000012345", sentence="GENE1 change is Benign.")
FIXED = _claim("VCV:000012345", sentence="GENE1 change is Pathogenic.")


def _retry(*answers, **kwargs):
    """Run verify_with_retry on canned answers. Returns the kept sentences and the feedback."""
    feedback, left = [], list(answers)

    async def generate(rejected):
        feedback.append([(claim.sentence, claim.reject_reason) for claim in rejected])
        return left.pop(0)

    claims = asyncio.run(verify_with_retry(generate, RETRY_EVIDENCE, **kwargs))
    assert all(claim.verified for claim in claims)
    return [claim.sentence for claim in claims], feedback


def test_evidence_source_ids():
    assert RETRY_EVIDENCE.source_ids == {"VCV:000012345", "PMID:1001", "PMID:2002"}
    assert Evidence().source_ids == set()


def test_no_retry_when_all_claims_pass():
    assert _retry([GOOD]) == ([GOOD.sentence], [[]])


def test_retry_gets_only_the_failed_claims_and_their_reasons():
    kept, feedback = _retry([GOOD, WRONG], [GOOD, FIXED])  # the repeated claim is kept once
    assert kept == [GOOD.sentence, FIXED.sentence]
    assert feedback[0] == []
    [(sentence, reason)] = feedback[1]
    assert sentence == WRONG.sentence and "significance does not match" in reason


def test_at_most_two_retries_then_the_failed_claims_are_dropped():
    kept, feedback = _retry([GOOD, WRONG], [WRONG], [WRONG])
    assert kept == [GOOD.sentence] and len(feedback) == 3


def test_max_retries_zero_and_refused_retry():
    assert _retry([GOOD, WRONG], max_retries=0)[0] == [GOOD.sentence]
    kept, feedback = _retry([GOOD, WRONG], [])
    assert kept == [GOOD.sentence] and len(feedback) == 2

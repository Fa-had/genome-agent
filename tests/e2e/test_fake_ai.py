"""The fake AI's answers must fit the real schemas and pass the real citation verifier."""

import csv
import json
from pathlib import Path

import pytest

from agents import chat_agent, explain
from agents.citation_verifier import Evidence, verify_evidence
from llm import client
from tests.e2e import fake_ai

TRUTH = Path(__file__).parents[2] / "data/sample/demo_grch38.truth.tsv"
ROW = {"chrom": "1", "pos": 100, "ref": "A", "alt": "G"}
NAMES = {"gene": "GENE1", "hgvs": "NM_000001.1:c.10A>G", "consequence": "missense_variant"}
CLINVAR = {"variation_id": "12345", "clnsig": "Likely_pathogenic", "gene": "GENE1",
           "review_status": "criteria_provided,_single_submitter"}
PAPER = {"pmid": "1001", "title": "A fixture paper", "abstract":
         "Background text. Loss of GENE1 impairs homologous recombination in tumour cells."}


def _ask(schema, prompt):
    messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": prompt}]
    reply = fake_ai.fake_post(None, messages, 500, schema)
    return schema.model_validate_json(client._answer(reply))


def test_explain_claims_pass_the_verifier():
    prompt = "Explain this variant.\n" + explain.build_evidence(ROW, NAMES, CLINVAR, [PAPER])
    claims = _ask(explain.Answer, prompt).claims
    assert [claim.source_ids for claim in claims] == [["VCV:000012345"], ["PMID:1001"]]
    checked = verify_evidence(claims, Evidence([CLINVAR], [PAPER], "GENE1", NAMES["hgvs"]))
    assert [claim.reject_reason for claim in checked] == [None, None]


def test_every_demo_clinvar_record_gives_a_verified_claim():
    with TRUTH.open(encoding="utf-8") as file:
        rows = [row for row in csv.DictReader(file, delimiter="\t") if row["clnsig"]]
    assert rows
    for row in rows:
        record = {**row, "variation_id": row["clinvar_variation_id"]}
        claims = _ask(explain.Answer, explain.build_evidence(row, row, record, [])).claims
        checked = verify_evidence(claims, Evidence([record], [], row["gene"]))
        assert [claim.reject_reason for claim in checked] == [None], row["key"]


def test_chat_sentences_pass_for_two_variants_of_one_gene():
    sources = []
    for pos, number, change in ((100, "12345", "c.10A>G"), (200, "67890", "c.20A>G")):
        row, record = {**ROW, "pos": pos}, {**CLINVAR, "variation_id": number}
        names = {**NAMES, "hgvs": f"NM_000001.1:{change}"}
        block = explain.build_evidence(row, names, record, [])
        evidence = Evidence([record], [], "GENE1", names["hgvs"])
        sources.append(chat_agent.Source(block, f"1:{pos}:A:G", evidence))
    answer = _ask(chat_agent.ChatAnswer, "\n\n".join(source.block for source in sources))
    checked = chat_agent._verify(answer.sentences, sources)
    assert [(claim.variant_key, claim.reject_reason) for claim in checked] == [
        ("1:100:A:G", None), ("1:200:A:G", None)]


@pytest.mark.parametrize("tag", ["rejected", "untrusted_rejected"])
def test_a_correction_round_adds_nothing(tag):
    prompt = explain.build_evidence(ROW, NAMES, CLINVAR, []) + f"\n<{tag}>\n- x\n</{tag}>"
    assert _ask(explain.Answer, prompt).claims == []


def test_install_replaces_only_the_http_call(monkeypatch):
    monkeypatch.setattr(client, "_post", client._post)  # restored after the test
    fake_ai.install()
    reply = client._post(None, [{"role": "user", "content": "no evidence"}], 500, explain.Answer)
    assert json.loads(client._answer(reply)) == {"claims": []}

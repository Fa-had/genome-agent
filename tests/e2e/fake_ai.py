"""A free, repeatable AI for the end-to-end test (T-32).

It replaces only the HTTP call in llm/client.py. Budget, cache, JSON check and citation verifier
stay real, so its sentences are built from the evidence in the prompt, as a good model would do.
"""

import json
import re

from llm import client

_VARIANT = "Variant (not a source): "  # starts the block of one variant, see agents/explain.py
_CLINVAR = re.compile(r"^\[(VCV:\d{9})\] ClinVar record\nSignificance: (.+)$", re.MULTILINE)
_PAPER = re.compile(r"^\[(PMID:\d+)\] Paper\nTitle: .*\nAbstract: (.+)$", re.MULTILINE)
_REJECTED = re.compile(r"^<(?:untrusted_)?rejected>$", re.MULTILINE)


def _field(block: str, name: str) -> str:
    match = re.search(rf"; {name}: ([^;\n]+)", block.split("\n", 1)[0])
    return match[1] if match else ""


def findings(prompt: str) -> list[tuple[str, str]]:
    """(sentence, source ID) pairs: the ClinVar record and one paper of every variant."""
    if _REJECTED.search(prompt):
        return []  # a correction round: nothing to add
    found = []
    for block in prompt.split(_VARIANT)[1:]:
        gene, change = _field(block, "gene"), _field(block, "hgvs").rpartition(":")[2]
        if record := _CLINVAR.search(block):
            name = " ".join(part for part in (gene, "variant", change) if part)
            found.append((f"ClinVar lists the {name} as {record[2]}.", record[1]))
        for source_id, abstract in _PAPER.findall(block):
            # The verifier wants the gene in the sentence, so take one that names it.
            sentences = re.split(r"(?<=\.)\s+", abstract)
            if gene and (named := [s for s in sentences if re.search(rf"\b{gene}\b", s)]):
                found.append((named[0], source_id))
                break
    return found[:5]  # the chat allows five sentences


def fake_post(_provider, messages, _max_output, schema=None) -> dict:
    """Same arguments and reply shape as llm.client._post."""
    pairs = findings(messages[-1]["content"])
    if schema is not None and "sentences" in schema.model_fields:  # the chat's answer
        answer = {"sentences": [{"text": text, "source_ids": [i]} for text, i in pairs]}
    else:
        answer = {"claims": [{"sentence": text, "source_ids": [i]} for text, i in pairs]}
    return {"choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}]}


def install() -> None:
    client._post = fake_post

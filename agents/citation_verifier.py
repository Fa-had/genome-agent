"""Citation verifier (T-25): deterministic checks only, no LLM calls, no database.

A claim is verified only if all of this is true:
  1. every source ID is in the evidence set, also an ID written inside the sentence
  2. what it says about a cited ``VCV:`` record matches the stored ClinVar record
  3. it overlaps with the saved abstract of every cited ``PMID:``
When something cannot be checked the claim is rejected. Rejected claims never reach the report.

The checks compare words, not meaning: a claim that reuses an abstract's words to say the
opposite can still pass check 3.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from agents.state import Claim

MIN_SHARED_WORDS = 2

# An ID in the prose, e.g. "see PMID: 1001". The report shows the prose, so it counts as a citation.
_INLINE_ID = re.compile(r"\b(PMID|PMCID|VCV)[\s:]*(?:PMC)?(\d+)", re.IGNORECASE)

# Longest names first: "likely pathogenic" must not also count as "pathogenic".
_SIGNIFICANCE = (
    ("conflicting", r"conflicting"),
    ("likely pathogenic", r"likely[\s-]+pathogenic"),
    ("likely benign", r"likely[\s-]+benign"),
    ("uncertain significance", r"(?:uncertain|unknown)\s+(?:clinical\s+)?significance|vus"),
    ("pathogenic", r"pathogenic|disease[\s-]causing"),
    ("benign", r"benign"),
)
_NEGATION = r"\b(?:not|no|non|never|neither|nor|without|cannot|\w+n['’]t)\b"

_STARS = (
    ("practice guideline", 4),
    ("expert panel", 3),
    ("multiple submitters", 2),
    ("conflicting", 1),
    ("single submitter", 1),
)
_STAR_WORDS = {"zero": 0, "no": 0, "one": 1, "two": 2, "three": 3, "four": 4}
_REVIEW_PHRASES = (
    ("practice guideline", r"practice\s+guidelines?"),
    ("expert panel", r"expert[\s-]+panel"),
    ("multiple submitters", r"multiple\s+submitters"),
    ("single submitter", r"(?:single|one)\s+submitter\b"),
    ("no assertion", r"no\s+assertion"),
    ("no conflicts", r"no\s+conflicts?"),
)
# The "no" of these two phrases belongs to the review status and negates nothing else.
_REVIEW_NO = re.compile(r"\bno\s+(?:conflict\w*|assertion)", re.IGNORECASE)

# Upper-case words of a ClinVar sentence that are not gene symbols.
_NOT_GENE_LIST = "ACMG AMP CDNA CDS CLINGEN DNA HGVS ID II III IV MRNA NCBI RNA SNP SNV US USA VCV VUS"
_NOT_GENES = frozenset(_NOT_GENE_LIST.split())
# HGVS names, accessions, variant keys, protein changes and builds look like genes, too.
_NOT_GENE_TEXT = re.compile(
    r"\b(?:VCV|PMID|RCV|SCV):?\d+(?:\.\d+)?|\b[NX][CGMPR]_\d+(?:\.\d+)?|\b[cgmnpr]\.\S+"
    r"|\b(?:chr)?[\dXYMT]+:\d+:[ACGTN]+:[ACGTN]+|\b[A-Z]\d+[A-Z*](?!\w)"
    r"|\b(?:rs|chr|hg|GRCh)\d+\b",
    re.IGNORECASE,
)

# Words that nearly every abstract contains, so sharing them proves nothing.
_COMMON_WORD_LIST = """
    about above after also although among analysis another because been before being below
    between both case cases clinical could data described does during each evidence finding
    findings found from gene genes genetic have here high however identified including into
    investigated less many more most mutation mutations observed only other over paper papers
    patient patients present reported report reports result results same show showed showing
    shown shows significant some study studied studies such suggest suggests than that their
    them then there these they this those through under used using variant variants very well
    were what when where which while whose will with within without would
"""
_COMMON_WORDS = frozenset(_COMMON_WORD_LIST.split())


@dataclass(frozen=True)
class Evidence:
    """All sources that the claims about one variant may cite."""

    clinvar: list[Any] = field(default_factory=list)
    papers: list[Mapping[str, Any]] = field(default_factory=list)
    gene: str | None = None
    hgvs: str | None = None

    @property
    def source_ids(self) -> set[str]:
        numbers = _clinvar_by_number(self.clinvar)
        return {f"VCV:{int(number):09d}" for number in numbers} | {
            f"PMID:{paper['pmid']}" for paper in self.papers
        }


def _field(record: Any, name: str) -> str:
    """Read one field of a ClinvarRecord or a database row; a missing value becomes ""."""
    value = record.get(name) if isinstance(record, Mapping) else getattr(record, name, None)
    return str(value or "").strip()


def _vcv_number(value: object) -> str | None:
    """Normalise "VCV:000012345", "VCV000012345" or "12345" to "12345"."""
    text = str(value).strip().upper()
    text = text.removeprefix("VCV").removeprefix(":")
    if not text.isdigit():
        return None
    return text.lstrip("0") or "0"


def _clinvar_by_number(records: Iterable[Any]) -> dict[str, Any]:
    numbered = ((_vcv_number(_field(record, "variation_id")), record) for record in records)
    return {number: record for number, record in numbered if number is not None}


def _inline_ids(text: str) -> set[tuple[str, int]]:
    return {(kind.upper(), int(number)) for kind, number in _INLINE_ID.findall(text)}


def _term_pattern(term: str) -> re.Pattern:
    """Match `term` as a whole word, so BRCA1 does not match BRCA10."""
    return re.compile(rf"(?<!\w){re.escape(term)}(?!\w)")


def _names_gene(text: str, gene: str) -> bool:
    # Case matters: the genes MET, SET and CAT are also ordinary words.
    return any(_term_pattern(name).search(text) for name in {gene, gene.upper()})


# ClinVar check


def _is_negated(text: str, start: int) -> bool:
    """Whether the clause before position `start` holds a negation such as "not"."""
    clause = re.split(r"[,;.]", _REVIEW_NO.sub(" ", text[:start]))[-1]
    return bool(re.search(_NEGATION, clause, re.IGNORECASE))


def _significances(sentence: str) -> tuple[set[str], bool]:
    """Return the significance terms in `sentence`, and whether one of them is negated."""
    # Blanks keep the length, so a position in `text` is the same position in `sentence`.
    text = _REVIEW_NO.sub(lambda match: " " * len(match[0]), sentence)
    found, negated = set(), False
    for term, pattern in _SIGNIFICANCE:
        # "Nonpathogenic" is one word, so the optional "non" is part of the term.
        regex = re.compile(rf"\b(non)?(?:{pattern})\b", re.IGNORECASE)
        for match in regex.finditer(text):
            found.add(term)
            negated |= bool(match[1]) or _is_negated(sentence, match.start())
        text = regex.sub(lambda match: " " * len(match[0]), text)
    return found, negated


def _stars(review_status: str) -> int:
    """ClinVar's star rating of a review status; a status without criteria has 0 stars."""
    if review_status.startswith("no "):
        return 0
    return next((stars for phrase, stars in _STARS if phrase in review_status), 0)


def _claimed_stars(sentence: str) -> set[int]:
    words = "|".join(_STAR_WORDS)
    pattern = rf"\b(\d+|{words})(?:\s+|-)(?:(?:review|gold)\s+)?stars?\b"
    found = re.findall(pattern, sentence, re.IGNORECASE)
    return {int(n) if n.isdigit() else _STAR_WORDS[n.lower()] for n in found}


def _other_gene(sentence: str, gene: str) -> str | None:
    """Return a gene symbol in `sentence` that is not `gene`."""
    text = _NOT_GENE_TEXT.sub(" ", sentence)
    if gene:
        for name in {gene, gene.upper()}:
            text = _term_pattern(name).sub(" ", text)
    for word in re.findall(r"[A-Za-z][A-Za-z0-9]+", text):
        looks_like_gene = word.isupper() or any(char.isdigit() for char in word)
        if looks_like_gene and word.upper() not in _NOT_GENES:
            return word
    return None


def _clinvar_reason(source_id: str, sentence: str, record: Any) -> str | None:
    """Compare every ClinVar fact in `sentence` with the stored record."""
    stored = _field(record, "clnsig").replace("_", " ")
    claimed_sig, negated = _significances(sentence)
    stored_sig, _ = _significances(stored)
    if negated or (claimed_sig and claimed_sig != stored_sig):
        return f"{source_id} significance does not match ClinVar ({stored or 'not given'})"

    if other := _other_gene(sentence, _field(record, "gene")):
        return f"{source_id} gene {other} does not match the ClinVar record"

    review = _field(record, "review_status").replace("_", " ").lower()
    stars = _claimed_stars(sentence)
    phrases = {
        name: match.start()
        for name, pattern in _REVIEW_PHRASES
        if (match := re.search(rf"\b{pattern}", sentence, re.IGNORECASE))
    }
    if (stars and stars != {_stars(review)}) or any(
        name not in review or _is_negated(sentence, start) for name, start in phrases.items()
    ):
        return f"{source_id} review status does not match ClinVar ({review or 'not given'})"

    # ClinVar also has rare values such as "drug response". Those are compared literally.
    literal = bool(stored) and stored.lower() in sentence.lower()
    if not (claimed_sig or stars or phrases or literal):
        return f"{source_id} claim states no ClinVar significance or review status"
    return None


# Abstract check


def _content_words(text: str, names: Iterable[str]) -> set[str]:
    """Words that carry meaning, without the gene and HGVS names, which are checked apart."""
    text = text.lower()
    for name in names:
        text = _term_pattern(name.lower()).sub(" ", text)
    words = re.findall(r"[^\W\d_]{4,}", text)
    # A plural "s" is cut so that "tumours" matches "tumour".
    return {
        word if word.endswith("ss") else word.removesuffix("s")
        for word in words
        if word not in _COMMON_WORDS
    }


def _abstract_reason(
    source_id: str, sentence: str, abstract: str, gene: str, hgvs: str
) -> str | None:
    if not abstract.strip():
        return f"{source_id} has no abstract to check"
    # Papers write "c.1A>G" without the transcript of "NM_007294.4:c.1A>G".
    change = hgvs.rsplit(":", 1)[-1]
    same_gene = bool(gene) and _names_gene(sentence, gene) and _names_gene(abstract, gene)
    same_change = bool(change) and all(
        _term_pattern(change.lower()).search(text.lower()) for text in (sentence, abstract)
    )
    if not (same_gene or same_change):
        return f"{source_id} abstract and claim do not share the gene or HGVS name"
    names = [name for name in (hgvs, change, gene) if name]
    shared = _content_words(sentence, names) & _content_words(abstract, names)
    if len(shared) < MIN_SHARED_WORDS:
        return f"{source_id} abstract does not support the claim (too few shared words)"
    return None


def verify(
    claims: Iterable[Claim],
    evidence_ids: Iterable[str],
    clinvar_records: Iterable[Any],
    papers: Iterable[Mapping[str, Any]] = (),
    *,
    gene: str | None = None,
    hgvs: str | None = None,
) -> list[Claim]:
    """Return copies of ``claims`` with ``verified`` and ``reject_reason`` set.

    All claims are about one variant, named by ``gene`` and ``hgvs``. ClinVar records are
    ClinvarRecord objects or dicts with the same fields; papers are dicts with ``pmid`` and
    ``abstract``.
    """
    evidence = set(evidence_ids)
    known_ids = _inline_ids(" ".join(evidence))
    clinvar = _clinvar_by_number(clinvar_records)
    abstracts = {f"PMID:{paper['pmid']}": paper["abstract"] or "" for paper in papers}

    def reject_reason(claim: Claim) -> str | None:
        for kind, number in sorted(_inline_ids(claim.sentence) - known_ids):
            return f"{kind} {number} in the sentence is not in the evidence set"
        for source_id in claim.source_ids:
            if source_id not in evidence:
                return f"{source_id} is not in the evidence set"
            reason = None
            if source_id.startswith("VCV:"):
                record = clinvar.get(_vcv_number(source_id))
                if record is None:
                    return f"{source_id} has no matching ClinVar record"
                reason = _clinvar_reason(source_id, claim.sentence, record)
            elif source_id.startswith("PMID:"):
                abstract = abstracts.get(source_id, "")
                reason = _abstract_reason(
                    source_id, claim.sentence, abstract, gene or "", hgvs or ""
                )
            if reason:
                return reason
        return None

    checked: list[Claim] = []
    for claim in claims:
        reason = reject_reason(claim)
        checked.append(
            claim.model_copy(update={"verified": reason is None, "reject_reason": reason})
        )
    return checked


def verify_evidence(claims: Iterable[Claim], evidence: Evidence) -> list[Claim]:
    """``verify`` for claims about the variant that ``evidence`` belongs to."""
    return verify(
        claims,
        evidence.source_ids,
        evidence.clinvar,
        evidence.papers,
        gene=evidence.gene,
        hgvs=evidence.hgvs,
    )


async def verify_with_retry(
    generate: Callable[[list[Claim]], Awaitable[list[Claim]]],
    evidence: Evidence,
    max_retries: int = 2,
) -> list[Claim]:
    """Return only verified claims, giving ``generate`` up to ``max_retries`` more chances.

    ``generate(feedback)`` writes claims. ``feedback`` is empty in the first call; in a retry it
    holds the claims that just failed, each with its ``reject_reason``. Claims that passed are
    kept and not asked for again. An empty answer ends the loop, so ``generate`` can return []
    to refuse a retry.
    """
    kept: dict[str, Claim] = {}  # by sentence: a retry may repeat a claim that already passed
    feedback: list[Claim] = []
    for _ in range(1 + max_retries):
        checked = verify_evidence(await generate(feedback), evidence)
        for claim in checked:
            if claim.verified:
                kept.setdefault(claim.sentence, claim)
        feedback = [claim for claim in checked if not claim.verified]
        if not feedback:
            break
    return list(kept.values())

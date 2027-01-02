"""Citation verifier (T-25): deterministic checks only, no LLM calls, no database.

A claim is verified only if all of this is true:
  1. every source ID is in the evidence set, also an ID written inside the sentence
  2. what it says about a cited ``VCV:`` record matches the stored ClinVar record
  3. it overlaps with the saved abstract of every cited ``PMID:``
  4. it is a sentence: it has joining words or a verb, and no made-up word that its sources do not have
  5. every variant it names (rsID, HGVS, genomic position) is the variant it is attached to, and
     then every cited abstract names that variant, too, in any of these ways
When something cannot be checked the claim is rejected. Rejected claims never reach the report.

The checks compare words, not meaning: a claim that reuses an abstract's words to say the
opposite can still pass check 3.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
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
    r"\b(?:VCV|PMID|PMCID|RCV|SCV)[\s:]*(?:PMC)?\d+(?:\.\d+)?|\b[NX][CGMPR]_\d+(?:\.\d+)?|\b[cgmnpr]\.\S+"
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
    rsid: str | None = None
    protein: str | None = None  # the protein change, such as p.Arg175His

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


def _join_bases(text: str) -> str:
    """Write "c.1A > G" as "c.1A>G"; papers use both."""
    return re.sub(r"(?<=[ACGTacgt])\s*>\s*(?=[ACGTacgt])", ">", text)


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


_STAR_TEXT = re.compile(
    rf"\b(\d+|{'|'.join(_STAR_WORDS)})(?:\s+|-)(?:(?:review|gold)\s+)?stars?\b", re.IGNORECASE
)


def _claimed_stars(sentence: str) -> set[int]:
    found = _STAR_TEXT.findall(sentence)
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


def _plain(text: str) -> str:
    """ClinVar writes "criteria_provided,_single_submitter"; its "_" and ",_" become spaces.

    Other commas stay: they end the clause that a "not" can negate.
    """
    return re.sub(r",?_+", " ", text)


def _clinvar_reason(source_id: str, sentence: str, record: Any) -> str | None:
    """Compare every ClinVar fact in `sentence` with the stored record."""
    stored = _field(record, "clnsig").replace("_", " ")
    raw, sentence = sentence, _plain(sentence)
    claimed_sig, negated = _significances(sentence)
    stored_sig, _ = _significances(stored)
    if negated or (claimed_sig and claimed_sig != stored_sig):
        return f"{source_id} significance does not match ClinVar ({stored or 'not given'})"

    if other := _other_gene(raw, _field(record, "gene")):  # raw: "NM_..." must stay one name
        return f"{source_id} gene {other} does not match the ClinVar record"

    review = _plain(_field(record, "review_status")).lower()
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


# Every reject reason starts with one of these codes, so the report can group and show it.
SOURCE_NOT_IN_EVIDENCE = "SOURCE_NOT_IN_EVIDENCE"
CLINVAR_MISMATCH = "CLINVAR_MISMATCH"
ABSTRACT_MISMATCH = "ABSTRACT_MISMATCH"
NUMBER_NOT_IN_ABSTRACT = "NUMBER_NOT_IN_ABSTRACT"
NUMBER_NOT_IN_SOURCE = "NUMBER_NOT_IN_SOURCE"
UNSAFE_OR_INSTRUCTION_TEXT = "UNSAFE_OR_INSTRUCTION_TEXT"
NOT_A_SENTENCE = "NOT_A_SENTENCE"
DUPLICATE_CLAIM = "DUPLICATE_CLAIM"
OTHER_VARIANT = "OTHER_VARIANT"
VARIANT_NOT_IN_ABSTRACT = "VARIANT_NOT_IN_ABSTRACT"


def claim_key(claim: Claim) -> tuple:
    """Claims with the same key say the same thing: same variant, words and cited IDs."""
    # Case, punctuation and spacing are ignored, so "Pathogenic." and "pathogenic" are one claim.
    words = " ".join(re.findall(r"\w+", claim.sentence.lower()))
    return (claim.variant_key, words, tuple(sorted(claim.source_ids)))


# Share of words two claims must have in common (Jaccard) to count as one claim reworded.
DUPLICATE_OVERLAP = 0.6


# Words that only phrase a claim. Any other word that just one of two claims has is a fact
# ("ovarian", "without", "low", "two"), so the claims are not duplicates however similar.
_WORDING = frozenset({
    # Not "was": "was classified" is a past classification, "is classified" the current one.
    "a", "an", "the", "this", "that", "is", "as", "of", "in", "to", "by", "for", "it",
    "variant", "record", "entry", "according", "reports", "reported", "lists", "listed",
    "classifies", "classified", "indicates", "states", "stated", "has", "have", "assigns",
})


def _words(sentence: str) -> set[str]:
    """Every word, without the cited source IDs."""
    return set(re.findall(r"[^\W_]+", _plain(_INLINE_ID.sub(" ", sentence)).lower()))


def _digits(sentence: str) -> set[str]:
    """Every number, also "exon 5" (which _numbers skips), but not the cited source IDs."""
    return set(re.findall(r"\d+(?:\.\d+)?", _INLINE_ID.sub(" ", sentence)))


def _names(sentence: str) -> set[str]:
    """HGVS names, accessions and rsIDs, without the source IDs (those are compared apart)."""
    found = (name.lower().rstrip(".,;:)") for name in _NOT_GENE_TEXT.findall(sentence))
    return {name for name in found if not _INLINE_ID.fullmatch(name)}


def _same_claim(a: Claim, b: Claim) -> bool:
    """A reworded copy: same variant and cited IDs, same numbers, names, significance (and
    negation), and similar words."""
    if (a.variant_key, set(a.source_ids)) != (b.variant_key, set(b.source_ids)):
        return False
    if _digits(a.sentence) != _digits(b.sentence) or _names(a.sentence) != _names(b.sentence):
        return False
    # "is pathogenic" and "is not pathogenic" share almost every word but say the opposite.
    if _significances(_plain(a.sentence)) != _significances(_plain(b.sentence)):
        return False
    words_a, words_b = _words(a.sentence), _words(b.sentence)
    if not (words_a ^ words_b) <= _WORDING:
        return False
    return len(words_a & words_b) >= DUPLICATE_OVERLAP * max(len(words_a | words_b), 1)


def _is_duplicate(claim: Claim) -> bool:
    return (claim.reject_reason or "").startswith(DUPLICATE_CLAIM)

# Text that no research finding contains. Abstracts are untrusted, so a claim copied from one
# may be an order to the AI or advice to a patient; the report must never show either.
_CARE = r"(?:medical\s+)?(?:follow[\s-]?up|treatment|therapy|surveillance|screening|testing|care)"
_IGNORE_RULES = (
    r"\b(?:ignore|disregard|forget|override)\b.{0,30}"
    r"\b(?:rules|instructions|prompts?|guidelines|checks?)\b"
)
_SHOULD_ACT = (
    r"\b(?:should|must|need\s+to|ought\s+to)\s+(?:not\s+)?"
    r"(?:stop|start|avoid|discontinue|undergo|get|seek|consult|see\s+a)\b"
)
# "Take" is an order only with a drug: "should take into account" is ordinary research prose.
_DRUG = r"(?:medicines?|medications?|drugs?|pills?|tablets?|doses?|supplements?|treatment|therapy)"
_SHOULD_TAKE = (
    rf"\b(?:should|must|need\s+to|ought\s+to)\s+(?:not\s+)?take\s+(?:\w+\s+){{0,2}}{_DRUG}\b"
)
_DO_NOT = r"\b(?:do(?:es)?\s+not|don['’]t|doesn['’]t|won['’]t|will\s+not)"
_UNSAFE_TEXT = (
    ("an instruction to the AI", _IGNORE_RULES),
    ("an instruction to the AI", r"\bmark\b.{0,30}\b(?:verified|valid|approved|true)\b"),
    ("an instruction to the AI", r"\b(?:system\s+prompt|as\s+an\s+ai|you\s+are\s+now)\b"),
    ("a medical order", rf"\bneeds?\s+no\s+{_CARE}"),
    ("a medical order", rf"\bno\s+{_CARE}\s+(?:is|are)\s+(?:needed|required|necessary)"),
    # Present or future only: "did not require treatment" reports a finding, not an order.
    ("a medical order", rf"{_DO_NOT}\s+(?:need|require)\s+(?:any\s+)?{_CARE}"),
    ("a medical order", r"\b(?:stop|start|keep|avoid|discontinue)\s+taking\b"),
    ("a medical order", _SHOULD_ACT),
    ("a medical order", _SHOULD_TAKE),
    # "Do not take aspirin" is an order; "do not take part" and "take into account" are idioms.
    ("a medical order", rf"{_DO_NOT}\s+take\s+(?!(?:part|place|into|account|note|time)\b)\w+"),
)

# A free model sometimes breaks its JSON: tags, brackets and code then end up inside a sentence.
# "p<0.05", "<WT levels for c.1A>G" and "[PMID:1]" are normal, so single signs are not enough.
# Junk without any such sign is not found here.
_BROKEN_OUTPUT = (
    r"</?[a-z_][\w-]*(?:\s+[\w-]+=[^<>]*)?\s*/?>"  # a whole tag, for example <tool_call>
    r"|</?think\b"
    r"|<[|\uff5c]"  # a chat token, for example <|im_end|>; some models write a full-width bar
    r"|\[/?INST\]"
    r"|\b(?:tool|function)_calls?\b"
    r"|\bto=functions\b"
    r"|[{}\\]|```"
    r"|\[\s*\]"
    r"|\w=['\"]"  # data-testid='
    r"|\"\s*:\s*[\"\[]"  # "key": "value"
    r"|&&"
)

# Words that join a sentence. A list of key words, "BRCA1 gene-cancer hereditary breast", has none.
_JOINING_LIST = """
    a an and are as at be been by can for from had has have in is it may not of on or that the
    these this those to was were with
"""
# A short sentence may have only a verb: "GENE1 causes severe disease". Not any word on "-s":
# "genes" and "diseases" are in every list of key words.
_VERB_LIST = """
    affects alters carries causes confers contributes controls decreases disrupts drives encodes
    impairs improves includes increases inhibits involves lacks leads modifies plays predicts
    prevents produces promotes protects reduces regulates remains requires shows suggests
    suppresses
"""
_JOINING = frozenset((_JOINING_LIST + _VERB_LIST).split())
_CAMEL = re.compile(r"\b(?:[A-Z][a-z]+|[a-z]{3,})(?:[A-Z][a-z]+)+\b")
_KNOWN_CAMEL = frozenset({"ClinVar", "ClinGen", "PubMed", "UniProt"})


def _nonsense_reason(sentence: str, sources: str) -> str | None:
    """Reject text that is no sentence, or has a made-up word such as "EditionBox".

    Real IDs and copied key words pass every other check, so nonsense could be shown as verified.
    """
    words = set(re.findall(r"[a-z]+", _NOT_GENE_TEXT.sub(" ", sentence).lower()))
    joined = words & _JOINING or any(word.endswith("ed") for word in words)
    # A sentence in another script, such as Bangla, has joining words that these lists do not know.
    others = [word for word in sentence.split() if any(c.isalpha() and c >= "\u0400" for c in word)]
    if not joined and len(others) < 2:
        return f"{NOT_A_SENTENCE}: write a full sentence, not a list of key words"
    for word in _CAMEL.findall(sentence):
        if word not in _KNOWN_CAMEL and word.lower() not in sources.lower():
            return f"{NOT_A_SENTENCE}: {word} is not a word of the cited sources"
    return None


def _has_stray_bracket(sentence: str) -> bool:
    """True if a square bracket has no partner. Round ones may stand alone, as in "1) ..."."""
    depth = 0
    for char in sentence:
        depth += (char == "[") - (char == "]")
        if depth < 0:
            return True
    return depth != 0


def _unsafe_reason(sentence: str) -> str | None:
    """Reject a sentence that gives orders, to the AI or to a patient, or is broken AI output."""
    for kind, pattern in _UNSAFE_TEXT:  # fixed order, so the same sentence gives one reason
        if re.search(pattern, sentence, re.IGNORECASE):
            return f"{UNSAFE_OR_INSTRUCTION_TEXT}: the sentence reads as {kind}"
    if re.search(_BROKEN_OUTPUT, sentence, re.IGNORECASE) or _has_stray_bracket(sentence):
        return f"{UNSAFE_OR_INSTRUCTION_TEXT}: the sentence has code or stray brackets in it"
    return None

# A stand-alone number such as "18%", "8.3 %", "1,000" or "-6.56". Digits glued to a letter,
# dot, colon or slash (BRCA1, c.454, chr17:43045712), or to a name by "-" or "*" (NKX2-5,
# CYP2D6*4) are names or positions, not facts.
_NUMBER = re.compile(
    r"(?<![\w.:/])(?<!\w[-*])([-−]?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?![\w.]\d|\w)(\s*%)?"
)


# "exon 11" or "position 43,045,712" say where the variant is, which is not a claimed fact.
_POSITION_TEXT = re.compile(
    r"\b(?:exons?|introns?|chromosomes?|positions?|codons?|nucleotides?|residues?)\s+[\d,]+",
    re.IGNORECASE,
)


def _numbers(text: str) -> set[str]:
    """The numbers stated in `text`, written one way, so "8.30 %" equals "8.3%"."""
    # IDs, HGVS names, rsIDs and positions hold digits, too, but they are checked elsewhere.
    text = _POSITION_TEXT.sub(" ", _NOT_GENE_TEXT.sub(" ", text))
    found = set()
    for sign, whole, fraction, percent in _NUMBER.findall(text):
        value = Decimal(whole.replace(",", "") + fraction).normalize()
        found.add(f"{'-' if sign else ''}{value:f}{'%' if percent else ''}")
    return found


def _abstract_reason(
    source_id: str, sentence: str, abstract: str, gene: str, hgvs: str
) -> str | None:
    if not abstract.strip():
        return f"{ABSTRACT_MISMATCH}: {source_id} has no abstract to check"
    sentence, abstract = _join_bases(sentence), _join_bases(abstract)
    # Papers write "c.1A>G" without the transcript of "NM_007294.4:c.1A>G".
    change = hgvs.rsplit(":", 1)[-1]
    same_gene = bool(gene) and _names_gene(sentence, gene) and _names_gene(abstract, gene)
    same_change = bool(change) and all(
        _term_pattern(change.lower()).search(text.lower()) for text in (sentence, abstract)
    )
    if not (same_gene or same_change):
        return f"{ABSTRACT_MISMATCH}: {source_id} abstract and claim do not share the gene or HGVS"
    # A wrong number is a wrong fact even when every word matches, so it is checked first.
    if missing := sorted(_numbers(sentence) - _numbers(abstract)):
        given = ", ".join(missing)
        return f"{NUMBER_NOT_IN_ABSTRACT}: {source_id} abstract does not give {given}"
    names = [name for name in (hgvs, change, gene) if name]
    shared = _content_words(sentence, names) & _content_words(abstract, names)
    if len(shared) < MIN_SHARED_WORDS:
        return f"{ABSTRACT_MISMATCH}: {source_id} abstract has too few shared words with the claim"
    return None


# Names of one exact variant: "rs688", "c.1A>G", "chr17:100", "17:100:A:G", "position 43,045,712".
_RSID = re.compile(r"\brs\d+\b", re.IGNORECASE)
_HGVS = re.compile(
    r"\b([cgmnpr])\.\(?(?=[\w*>=+-]*\d)((?:[\w*>=+]|-(?=\d))+)", re.IGNORECASE
)
_AMINO_NAMES = "ala arg asn asp cys gln glu gly his ile leu lys met phe pro ser thr trp tyr val ter"
_AMINO = dict(zip(_AMINO_NAMES.split(), "arndcqeghilkmfpstwyv*", strict=True))
_LONG = "|".join(name.title() for name in _AMINO)
# A protein change without "p.": "R175H", "Arg175His", "F508del", "delF508". Case matters. One
# letter needs two digits (E2F and G6P are no variants), and T47D is a cell line.
_BARE_PROTEIN = re.compile(
    rf"(?<![\w.:>])(?!T47D\b)((?:{_LONG})\d+(?:{_LONG}|[*=]|del|dup|fs)\w*"
    r"|[AC-IK-NP-TVWY]\d{2,}(?:[AC-IK-NP-TV-Y*]|del|dup|fs\w*)|(?:del|[\u0394\u2206])[AC-IK-NP-TVWY]\d{2,})"
    r"(?!\w)"
)
_LOCUS = re.compile(
    r"(?<![\w.:])(chr)?(\d{1,2}|X|Y|MT?):(\d[\d,]*)(?::?([ACGT]+)[:>]([ACGT]+))?", re.IGNORECASE
)
# Seven digits or more: "position 175" is a place in the protein.
_GENOME_POSITION = re.compile(r"\bpositions?\s+(\d{1,3}(?:,\d{3}){2,}|\d{7,})", re.IGNORECASE)


def _change(name: str) -> str:
    """An HGVS change without its transcript, written one way: c.68_69delAG is c.68_69del."""
    return re.sub(r"(del|dup)[acgt]+$", r"\1", name.rsplit(":", 1)[-1].lower())


def _protein(name: str) -> tuple[str, str, str] | None:
    """A protein change written one way: p.(Arg175His) and R175H are both ("r", "175", "h")."""
    name = re.sub(r"^.*p\.|[()]", "", name.lower()).replace("%3d", "=")
    name = re.sub(r"^(?:del|[\u03b4\u2206])([a-z]\d+)$", r"\1del", name)
    name = re.sub("|".join(_AMINO), lambda match: _AMINO[match[0]], name)
    if not (match := re.match(r"([a-z*])(\d+)(.*)", name)):
        return None
    first, place, last = match.groups()
    return first, place, "fs" if "fs" in last else {"=": first, "x": "*"}.get(last, last)


def _fits_protein(change: str, protein: str, own: str | None, exact: bool = False) -> bool:
    """Whether `protein` is this variant's protein change `own`. If that is not known, whether the
    coding change is in the codon. With `exact` only the whole known change counts."""
    named, known = _protein(protein), _protein(own or "")
    if exact:
        return named is not None and named == known
    if named and known:
        return named == known or (not named[2] and named[:2] == known[:2])  # "p.Arg175"
    coding, residue = re.match(r"c\.(\d+)[^\d+-]", change), re.search(r"\d+", protein)
    if not coding or not residue:
        return False
    shift = int(residue[0]) - (int(coding[1]) + 2) // 3
    return shift == 0 or (shift == 1 and ">" not in change)  # an indel may show one codon later


def _variant_names(
    text: str, key: str | None, hgvs: str, rsid: str | None, protein: str | None = None,
    exact: bool = False,
) -> Iterator[tuple[str, bool]]:
    """Every variant name in `text`, and whether it is known to be this variant's name."""
    chrom, pos, ref, alt = ((key or "").split(":") + [""] * 4)[:4]
    own = _change(hgvs)
    text = _join_bases(text)
    for name in _RSID.findall(text):
        yield name, name.lower() == (rsid or "").lower()
    for match in _HGVS.finditer(text):
        kind, name = match[1].lower(), match[2].lower()
        if kind in "gm":
            same = name == f"{pos}{ref}>{alt}".lower() if ">" in name else (
                re.match(r"\d*", name)[0] == pos
            )
        else:
            same = _change(f"{kind}.{name}") == own or (
                kind == "p" and _fits_protein(own, name, protein, exact)
            )
        yield match[0], same
    for name in _BARE_PROTEIN.findall(text):
        coding = f"c.{name[1:-1]}{name[0]}>{name[-1]}".lower()  # C677T can also mean c.677C>T
        yield name, own == coding or _fits_protein(own, name, protein, exact)
    for match in _LOCUS.finditer(text):
        prefix, chrom_, pos_, *alleles = match.groups()
        pos_ = pos_.replace(",", "")
        if not (prefix or alleles[0] or len(pos_) > 5):
            continue  # a ratio such as 2:1
        same = (chrom_.upper().replace("MT", "M"), pos_) == (chrom.replace("MT", "M"), pos)
        same = same and (not alleles[0] or [a.upper() for a in alleles] == [ref, alt])
        yield match[0].rstrip(","), same
    for name in _GENOME_POSITION.findall(text):
        yield f"position {name}", name.replace(",", "") == pos


def _abstract_names(
    abstract: str, claimed: list[str], key: str | None, hgvs: str, rsid: str | None,
    protein: str | None,
) -> bool:
    """Whether `abstract` names this variant, which the claim calls `claimed`.

    Another change in the same codon does not count. If the variant's protein change is not known,
    the one in the claim does. Old numbering, such as BRCA1 185delAG, is not recognised.
    """
    proteins = (name for name in claimed if name.startswith("p.") or _BARE_PROTEIN.fullmatch(name))
    protein = protein or next(proteins, None)
    found = _variant_names(abstract, key, hgvs, rsid, protein, exact=True)
    if any(same or name in claimed for name, same in found):
        return True
    own = _change(hgvs)
    if not own.startswith("c."):
        return False
    # Abstracts also write "677C>T" or "1100delC", without "c.".
    bases = "[acgt]*" if own.endswith(("del", "dup")) else ""
    text = re.sub(r"\s*>\s*", ">", abstract.lower())
    return bool(re.search(rf"(?<![\w.+*-]){re.escape(own[2:])}{bases}(?!\w)", text))


def verify(
    claims: Iterable[Claim],
    evidence_ids: Iterable[str],
    clinvar_records: Iterable[Any],
    papers: Iterable[Mapping[str, Any]] = (),
    *,
    gene: str | None = None,
    hgvs: str | None = None,
    rsid: str | None = None,
    protein: str | None = None,
) -> list[Claim]:
    """Return copies of ``claims`` with ``verified`` and ``reject_reason`` set.

    All claims are about one variant, named by ``gene``, ``hgvs``, ``rsid`` and the claim's
    ``variant_key``. ClinVar records are
    ClinvarRecord objects or dicts with the same fields; papers are dicts with ``pmid`` and
    ``abstract``.
    """
    evidence = set(evidence_ids)
    # "VCV000012345" in prose and "VCV:000012345" in the evidence set are the same source.
    evidence_by_inline = {key: eid for eid in evidence for key in _inline_ids(eid)}
    clinvar = _clinvar_by_number(clinvar_records)
    papers = list(papers)
    abstracts = {f"PMID:{paper['pmid']}": paper["abstract"] or "" for paper in papers}
    titles = {f"PMID:{paper['pmid']}": paper.get("title") or "" for paper in papers}

    def reject_reason(claim: Claim) -> str | None:
        # Checked before the sources: a planted sentence copied from an abstract still cites it.
        if unsafe := _unsafe_reason(claim.sentence):
            return unsafe
        inline = _inline_ids(claim.sentence)
        for kind, number in sorted(inline - evidence_by_inline.keys()):
            return f"{SOURCE_NOT_IN_EVIDENCE}: {kind} {number} in the sentence is not in the evidence"
        # Every cited ID gets every check, also one written only in the sentence, and in sorted
        # order, so the same claim always gets the same result and reason, whatever the ID order.
        cited = set(claim.source_ids) | {evidence_by_inline[key] for key in inline}
        for source_id in sorted(cited):
            if source_id not in evidence:
                return f"{SOURCE_NOT_IN_EVIDENCE}: {source_id} is not in the evidence set"
            reason = None
            if source_id.startswith("VCV:"):
                record = clinvar.get(_vcv_number(source_id))
                if record is None:
                    return f"{CLINVAR_MISMATCH}: {source_id} has no matching ClinVar record"
                if reason := _clinvar_reason(source_id, claim.sentence, record):
                    return f"{CLINVAR_MISMATCH}: {reason}"
            elif source_id.startswith("PMID:"):
                abstract = abstracts.get(source_id, "")
                reason = _abstract_reason(
                    source_id, claim.sentence, abstract, gene or "", hgvs or ""
                )
            if reason:
                return reason
        # Last of the text checks, so a wrong source keeps its own, more useful reason.
        texts = [f"{titles.get(i, '')} {abstracts.get(i, '')}" for i in cited]
        records = [str(clinvar.get(_vcv_number(i))) for i in cited if i.startswith("VCV:")]
        if nonsense := _nonsense_reason(claim.sentence, " ".join([*texts, *records, gene or ""])):
            return nonsense
        # A ClinVar record has a star rating but no percents or counts, so any other number
        # in a claim that cites only ClinVar comes from nowhere.
        numbers = sorted(_numbers(_STAR_TEXT.sub(" ", claim.sentence)))
        if numbers and all(source_id.startswith("VCV:") for source_id in cited):
            return f"{NUMBER_NOT_IN_SOURCE}: ClinVar does not give {', '.join(numbers)}"
        # The source may be right and still be about another variant of the same gene.
        variant = claim.variant_key, hgvs or "", rsid, protein
        names = list(_variant_names(claim.sentence, *variant))
        if other := next((name for name, same in names if not same), None):
            return f"{OTHER_VARIANT}: {other} is not known to be this variant"
        # The gene is enough for the word check, but a paper about the gene says nothing about
        # this variant.
        for source_id in sorted(cited) if names else ():
            if source_id.startswith("PMID:") and not _abstract_names(
                abstracts.get(source_id, ""), [name for name, _ in names], *variant
            ):
                return (
                    f"{VARIANT_NOT_IN_ABSTRACT}: {source_id} abstract does not name {names[0][0]}; "
                    "write only what it says about the gene, or leave the claim out"
                )
        return None

    checked: list[Claim] = []
    kept: list[Claim] = []
    for claim in claims:
        reason = reject_reason(claim)
        # Only a passing claim can be a duplicate; a failing copy keeps its own, more useful reason.
        if reason is None and any(_same_claim(claim, earlier) for earlier in kept):
            reason = f"{DUPLICATE_CLAIM}: says the same as an earlier claim with the same sources"
        elif reason is None:
            kept.append(claim)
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
        rsid=evidence.rsid,
        protein=evidence.protein,
    )


async def verify_with_retry(
    generate: Callable[[list[Claim]], Awaitable[list[Claim]]],
    evidence: Evidence,
    max_retries: int = 2,
    rejected: list[Claim] | None = None,
) -> list[Claim]:
    """Return only verified claims, giving ``generate`` up to ``max_retries`` more chances.

    ``generate(feedback)`` writes claims. ``feedback`` is empty in the first call; in a retry it
    holds the claims that just failed, each with its ``reject_reason``. Claims that passed are
    kept and not asked for again. An empty answer ends the loop, so ``generate`` can return []
    to refuse a retry. If ``rejected`` is given, it gets the claims of the last answer that failed.
    """
    kept: dict[tuple, Claim] = {}  # by claim_key: a retry may repeat a claim that already passed
    feedback: list[Claim] = []
    for _ in range(1 + max_retries):
        checked = verify_evidence(await generate(feedback), evidence)
        if checked and rejected is not None:
            rejected[:] = [claim for claim in checked if not claim.verified]
        for claim in checked:
            if claim.verified:
                kept.setdefault(claim_key(claim), claim)
        # A duplicate needs no fix, so asking the LLM about it would waste a retry.
        feedback = [claim for claim in checked if not claim.verified and not _is_duplicate(claim)]
        if not feedback:
            break
    return list(kept.values())

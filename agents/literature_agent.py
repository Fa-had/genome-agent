"""Find and rank papers for one variant (T-20). No LLM call; titles and abstracts are untrusted."""

import logging
import re
from datetime import date
from http.client import HTTPException

from tools import europepmc, pubmed

log = logging.getLogger("literature")

TOP = 5
CANDIDATES = 20  # per query and source; Europe PMC order is not relevance, so look past the top 5

# Weights add up to 1. The weakest match (one of three terms, abstract only) gives
# 0.9 * 0.5 / 3 = 0.15, so the recency bonus can never lift an off-topic paper above it.
MATCH_WEIGHT = 0.9
RECENCY_WEIGHT = 0.1
ABSTRACT_ONLY = 0.5  # a title match counts 1
RECENT_YEARS = 10

# Drops papers labelled as animal-only. A new paper without labels yet is kept.
HUMAN_ONLY = "NOT (animals[mh] NOT humans[mh])"  # PubMed syntax

_GENE_WORD = (
    r"\b(?i:genes?|genetics?|variants?|mutations?|mutated|mutants?|exomes?|carriers?|alleles?"
    r"|polymorphisms?|SNPs?|missense|truncating|encod\w+)\b"
)

# A new line starts a new abstract section, so it also ends a sentence.
_SENTENCE_END = re.compile(
    r"\n+|(?<=[.!?])(?<!\bvs\.)(?<!\bal\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\b[Ff]ig\.)"
    r"[ \t]+(?=[^a-z]|[a-z]+\d)"
)


def _clean(value: str | None) -> str:
    """Trimmed text without quotes, which would break the quoted query; "." is empty in a VCF."""
    value = (value or "").replace('"', "").strip()
    return "" if value == "." else value


def _queries(gene: str, rsid: str, change: str) -> list[str]:
    variants = [term for term in (rsid, change) if term]
    if not gene:
        return [f'"{term}"' for term in variants]
    return [f'"{gene}" AND "{term}"' for term in variants] or [f'"{gene}"']


def _patterns(gene: str, rsid: str, change: str) -> list[re.Pattern]:
    """Whole-word patterns, so BRCA1 does not match BRCA10."""
    patterns = []
    if gene:
        # Case matters: the genes MET, SET and CAT are also ordinary words.
        names = "|".join(re.escape(name) for name in (gene, gene.upper()))
        patterns.append(re.compile(rf"(?<!\w)(?:{names})(?!\w)"))
    for term in (rsid, change):
        if term:
            name = re.escape(term).replace(">", r"\s*>\s*")  # some papers write "c.1A > G"
            patterns.append(re.compile(rf"(?<!\w){name}(?!\w)", re.IGNORECASE))
    return patterns


def _on_topic(paper: dict, gene: str, patterns: list[re.Pattern]) -> bool:
    """Whether the paper names the variant, or uses the symbol as a gene: TTN is also a disease."""
    text = f"{paper['title']}\n{paper['abstract']}"
    if any(pattern.search(text) for pattern in patterns[bool(gene):]):
        return True
    if not gene or not patterns[0].search(text):
        return False
    symbol, gap = patterns[0].pattern, r"[^.\n]{0,60}"  # near, in the same sentence
    near = f"{_GENE_WORD}{gap}{symbol}|{symbol}{gap}{_GENE_WORD}"
    return bool(re.search(_GENE_WORD, paper["title"]) or re.search(near, text))


def _score(paper: dict, patterns: list[re.Pattern], this_year: int) -> float:
    points = 0.0
    for pattern in patterns:
        if pattern.search(paper["title"]):
            points += 1
        elif pattern.search(paper["abstract"]):
            points += ABSTRACT_ONLY
    recency = 0.0
    if paper["year"]:
        age = max(0, this_year - paper["year"])
        recency = max(0.0, 1 - age / RECENT_YEARS)
    return round(MATCH_WEIGHT * points / len(patterns) + RECENCY_WEIGHT * recency, 3)


def _summary(abstract: str) -> str:
    """The first two sentences, one per line."""
    sentences = [part.strip() for part in _SENTENCE_END.split(abstract) if part.strip()]
    return "\n".join(sentences[:2])


def _collect(queries: list[str]) -> list[dict]:
    """Search both sources and merge by PMID. One failing source does not stop the other."""
    papers: dict[str, dict] = {}
    error = None
    answered = False
    for source in (pubmed, europepmc):
        for query in queries:
            try:
                term = f"({query}) {HUMAN_ONLY}" if source is pubmed else query
                found = source.search(term, CANDIDATES)
            except (HTTPException, OSError, ValueError) as exc:
                log.warning("%s search failed: %s", source.__name__, type(exc).__name__)
                error = exc
                break  # the tool already retried; do not wait for the next query too
            answered = True
            for paper in found:
                if not re.fullmatch(r"[0-9]+", paper["pmid"]):
                    continue
                known = papers.setdefault(paper["pmid"], dict(paper))
                for field, value in paper.items():
                    known[field] = known[field] or value  # e.g. an abstract only one source has
    if error and not answered:
        raise error  # "no source answered" must not look like "no papers exist"
    return list(papers.values())


def find_papers(gene: str | None, rsid: str | None, hgvs: str | None) -> list[dict]:
    """Return up to 5 papers, best score first. Blocking: call it with asyncio.to_thread."""
    gene, rsid = _clean(gene), _clean(rsid)
    # Papers write c.5266dupC, rarely NM_007294.4:c.5266dupC.
    change = _clean(hgvs).rpartition(":")[2].strip()
    patterns = _patterns(gene, rsid, change)
    if not patterns:
        return []
    this_year = date.today().year
    results = [
        {
            "pmid": paper["pmid"],
            "title": paper["title"],
            "year": paper["year"],
            "journal": paper["journal"],
            "score": _score(paper, patterns, this_year),
            "summary": _summary(paper["abstract"]),
            "abstract": paper["abstract"],
        }
        for paper in _collect(_queries(gene, rsid, change))
        if _on_topic(paper, gene, patterns)
    ]
    results.sort(key=lambda paper: (-paper["score"], int(paper["pmid"])))
    return results[:TOP]

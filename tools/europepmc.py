import hashlib
import html
import json
import re
from urllib.parse import urlencode
from urllib.request import Request

from tools.pubmed import _cache_read, _cache_write, _send

URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
PER_SECOND = 3  # no published limit; stay as polite as with PubMed


def _text(value) -> str:
    """Plain text: one line per abstract section, as in tools/pubmed.py."""
    if not isinstance(value, str):
        return ""
    value = re.sub(r"<h4>(.*?)</h4>", r"\n\1: ", value, flags=re.DOTALL)
    # Needs a letter after "<", so "p < 0.05" is kept.
    value = html.unescape(re.sub(r"</?[A-Za-z][^<>]*>", "", value))
    lines = (" ".join(line.split()) for line in value.split("\n"))
    return "\n".join(line for line in lines if line)


def _paper(record: dict) -> dict:
    info = record.get("journalInfo")
    journal = info.get("journal") if isinstance(info, dict) else None
    year = str(record.get("pubYear", ""))
    return {
        "pmid": record["pmid"],
        "title": _text(record.get("title")),
        "abstract": _text(record.get("abstractText")),
        "journal": _text(journal.get("title")) if isinstance(journal, dict) else "",
        "year": int(year) if re.fullmatch(r"[0-9]{4}", year) else None,
    }


def _papers(raw: bytes) -> list[dict]:
    payload = json.loads(raw)
    result = payload.get("resultList") if isinstance(payload, dict) else None
    records = result.get("result") if isinstance(result, dict) else None
    if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
        raise ValueError("expected a list of Europe PMC results")
    papers = {}
    for record in records:
        pmid = record.get("pmid")
        # Preprints, patents and some full texts have no PMID, so they cannot be cited.
        if isinstance(pmid, str) and re.fullmatch(r"[0-9]+", pmid):
            papers.setdefault(pmid, _paper(record))
    return list(papers.values())


def search(query: str, max_results: int = 5) -> list[dict]:
    """Return papers in the default Europe PMC order. Titles and abstracts are untrusted text."""
    query = query.strip()
    if not query or max_results < 1:
        raise ValueError("query must not be empty and max_results must be at least 1")
    digest = hashlib.sha256(json.dumps([query, max_results]).encode()).hexdigest()
    key = f"europepmc:search:{digest}"
    cached = _cache_read(key)
    if cached is not None:
        return cached
    params = {
        # SRC:MED asks only for PubMed records, so skipped results do not use up the page.
        "query": f"({query}) AND SRC:MED",
        "resultType": "core",
        "pageSize": max_results,
        "format": "json",
    }
    request = Request(f"{URL}?{urlencode(params)}", headers={"Accept": "application/json"})
    papers = _papers(_send(request, PER_SECOND))
    _cache_write(key, papers)
    return papers

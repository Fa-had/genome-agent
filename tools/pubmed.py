import hashlib
import json
import re
import time
from http.client import HTTPException
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

import psycopg
from psycopg.types.json import Jsonb
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import settings

URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
CACHE_DAYS = 7
RETRY_DELAYS = (1, 2)  # seconds before each retry
MAX_RETRY_AFTER = 30  # so a long Retry-After cannot stall the job

_rate_lock = Lock()
_next_request = 0.0


class NCBI(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="NCBI_", env_ignore_empty=True, extra="ignore"
    )
    api_key: SecretStr = SecretStr("")
    email: SecretStr = SecretStr("")


def _wait(per_second: int) -> None:
    """Space out requests from every thread in this process."""
    global _next_request
    with _rate_lock:
        delay = _next_request - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        _next_request = time.monotonic() + 1 / per_second


def _retry_delay(exc: Exception, default: int) -> int:
    value = exc.headers.get("Retry-After", "") if isinstance(exc, HTTPError) else ""
    # The HTTP-date form is rare; it falls back to the default delay.
    return min(int(value), MAX_RETRY_AFTER) if re.fullmatch(r"[0-9]+", value) else default


def _send(request: Request, per_second: int) -> bytes:
    """Retry 429, 5xx and network errors; every attempt counts toward the rate limit."""
    for delay in (*RETRY_DELAYS, None):
        _wait(per_second)
        try:
            with urlopen(request, timeout=30) as response:
                return response.read()
        except (HTTPException, OSError) as exc:  # HTTPError is an OSError
            permanent = isinstance(exc, HTTPError) and exc.code != 429 and exc.code < 500
            if permanent or delay is None:
                raise
            time.sleep(_retry_delay(exc, delay))
    raise AssertionError("unreachable")


def _post(endpoint: str, params: dict) -> bytes:
    ncbi = NCBI()
    key = ncbi.api_key.get_secret_value().strip()
    email = ncbi.email.get_secret_value().strip()
    params = {"db": "pubmed", **params}
    if key:
        params["api_key"] = key
    if email:
        params["email"] = email
    # POST keeps the key and email out of URLs, and so out of logs.
    request = Request(
        URL + endpoint,
        urlencode(params).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    return _send(request, 10 if key else 3)


def _ids(raw: bytes) -> list[str]:
    payload = json.loads(raw)
    result = payload.get("esearchresult") if isinstance(payload, dict) else None
    ids = result.get("idlist") if isinstance(result, dict) else None
    if (
        not isinstance(ids, list)
        or "ERROR" in result
        or any(not isinstance(pmid, str) or not pmid.isdigit() for pmid in ids)
    ):
        raise ValueError("expected a PubMed ID list")
    return ids


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def _year(article) -> int | None:
    # PubDate holds either <Year> or free text such as "1998 Dec-1999 Jan".
    for path in ("Journal/JournalIssue/PubDate", "ArticleDate"):
        node = article.find(path)
        if node is not None and (match := re.search(r"\b\d{4}\b", " ".join(node.itertext()))):
            return int(match.group())
    return None


def _paper(record) -> dict:
    article = record.find("MedlineCitation/Article")
    pmid = _text(record.find("MedlineCitation/PMID"))
    if article is None or not pmid:
        raise ValueError("expected a PubMed article with a PMID")
    sections = []
    for part in article.findall("Abstract/AbstractText"):
        if text := _text(part):
            label = part.get("Label")
            sections.append(f"{label}: {text}" if label else text)
    return {
        "pmid": pmid,
        "title": _text(article.find("ArticleTitle")),
        "abstract": "\n".join(sections),
        "journal": _text(article.find("Journal/Title")),
        "year": _year(article),
    }


def _papers(raw: bytes, ids: list[str]) -> list[dict]:
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as exc:
        raise ValueError("expected PubMed XML") from exc
    # len(root) == 0: IDs were found, so an empty set is a failed fetch, not "no papers".
    if root.tag != "PubmedArticleSet" or len(root) == 0:
        raise ValueError("expected a set of PubMed articles")
    # Book chapters (PubmedBookArticle) have no journal and are skipped.
    papers = {paper["pmid"]: paper for paper in map(_paper, root.findall("PubmedArticle"))}
    return [papers[pmid] for pmid in ids if pmid in papers]


def _cache_read(key: str) -> list[dict] | None:
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        row = conn.execute(
            "SELECT response FROM api_cache WHERE key = %s AND expires_at > now()", (key,)
        ).fetchone()
    return row[0] if row else None


def _cache_write(key: str, papers: list[dict]) -> None:
    with psycopg.connect(settings.database_url, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO api_cache (key, response, expires_at) "
            "VALUES (%s, %s, now() + make_interval(days => %s)) "
            "ON CONFLICT (key) DO UPDATE SET response = EXCLUDED.response, "
            "created_at = now(), expires_at = EXCLUDED.expires_at",
            (key, Jsonb(papers), CACHE_DAYS),
        )


def search(query: str, max_results: int = 5) -> list[dict]:
    """Return papers in PubMed relevance order. Titles and abstracts are untrusted text."""
    query = query.strip()
    if not query or max_results < 1:
        raise ValueError("query must not be empty and max_results must be at least 1")
    digest = hashlib.sha256(json.dumps([query, max_results]).encode()).hexdigest()
    key = f"pubmed:search:{digest}"
    cached = _cache_read(key)
    if cached is not None:
        return cached
    ids = _ids(_post("esearch.fcgi", {
        "term": query, "retmax": max_results, "sort": "relevance", "retmode": "json",
    }))
    papers = []
    if ids:
        papers = _papers(_post("efetch.fcgi", {"id": ",".join(ids), "retmode": "xml"}), ids)
    _cache_write(key, papers)
    return papers

import json
import os
from email.message import Message
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from uuid import uuid4

import pytest
import vcr
from alembic import command
from alembic.config import Config

from tools import pubmed

QUERY = "BRCA1 pathogenic variant breast cancer"


def _clean_response(response):
    keep = {"content-type"}  # drops NCBI session cookies
    response["headers"] = {k: v for k, v in response["headers"].items() if k.lower() in keep}
    return response


replay = vcr.VCR(
    cassette_library_dir=str(Path(__file__).parents[1] / "cassettes"),
    record_mode="none",
    match_on=["method", "uri", "body"],
    filter_post_data_parameters=["api_key", "email"],
    before_record_response=_clean_response,
)


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """No .env values, no waiting, no network; the cache is a dict."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NCBI_API_KEY", raising=False)
    monkeypatch.delenv("NCBI_EMAIL", raising=False)
    monkeypatch.setattr(pubmed, "_wait", lambda per_second: None)
    cache = {}
    monkeypatch.setattr(pubmed, "_cache_read", cache.get)
    monkeypatch.setattr(pubmed, "_cache_write", cache.__setitem__)
    return cache


def _answers(monkeypatch, *bodies):
    """Serve these bodies in order; any further request fails the test."""
    left = list(bodies)
    calls = []

    def post(endpoint, params):
        calls.append(endpoint)
        assert left, f"unexpected request to {endpoint}"
        return left.pop(0)

    monkeypatch.setattr(pubmed, "_post", post)
    return calls


def _found(*ids):
    return json.dumps({"esearchresult": {"idlist": list(ids)}}).encode()


def test_brca1_search_replays_and_is_cached():
    with replay.use_cassette("pubmed_brca1.yaml") as cassette:
        papers = pubmed.search(QUERY)
        assert cassette.play_count == 2
        assert pubmed.search(QUERY) == papers
        assert cassette.play_count == 2  # second search came from the cache
        found = json.loads(cassette.responses[0]["body"]["string"])["esearchresult"]["idlist"]
    assert [paper["pmid"] for paper in papers] == found  # relevance order
    assert len(papers) == 5
    for paper in papers:
        assert set(paper) == {"pmid", "title", "abstract", "journal", "year"}
        assert paper["title"] and paper["journal"]
        assert 1990 <= paper["year"] <= 2100
    assert any("BRCA1" in paper["abstract"] for paper in papers)


def test_empty_result_is_cached_without_fetching(monkeypatch, offline):
    calls = _answers(monkeypatch, _found())
    assert pubmed.search("no such paper") == []
    assert pubmed.search("no such paper") == []
    assert calls == ["esearch.fcgi"]
    assert list(offline.values()) == [[]]


@pytest.mark.parametrize("bodies", [
    [b"<html>Service unavailable</html>"],
    [b"[]"],
    [b'{"error": "API rate limit exceeded"}'],
    [b'{"esearchresult": {"ERROR": "Invalid query", "idlist": []}}'],
    [b'{"esearchresult": {"idlist": ["12&db=gene"]}}'],
    [_found("1"), b"<PubmedArticleSet><PubmedArticle>"],
    [_found("1"), b"<html/>"],
    [_found("1"), b"<PubmedArticleSet/>"],
    [_found("1"), b"<PubmedArticleSet><PubmedArticle/></PubmedArticleSet>"],
])
def test_bad_response_raises_and_is_not_cached(monkeypatch, offline, bodies):
    _answers(monkeypatch, *bodies)
    with pytest.raises(ValueError):
        pubmed.search("BRCA1")
    assert offline == {}


def test_article_parsing_and_order(monkeypatch):
    def article(pmid, date, abstract=""):
        return (
            f"<PubmedArticle><MedlineCitation><PMID>{pmid}</PMID><Article>"
            f"<Journal><JournalIssue><PubDate>{date}</PubDate></JournalIssue>"
            "<Title>Test Journal</Title></Journal>"
            f"<ArticleTitle>The <i>BRCA1</i> gene</ArticleTitle>{abstract}"
            "</Article></MedlineCitation></PubmedArticle>"
        )

    abstract = (
        '<Abstract><AbstractText Label="METHODS">We  <b>tested</b> it.</AbstractText>'
        "<AbstractText>Done.</AbstractText></Abstract>"
    )
    xml = (
        "<PubmedArticleSet>"
        + article(1, "<MedlineDate>1998 Dec-1999 Jan</MedlineDate>")
        + article(99, "<Year>2001</Year>")  # never asked for
        + article(2, "<Year>2020</Year>", abstract)
        + "</PubmedArticleSet>"
    )
    _answers(monkeypatch, _found("2", "1"), xml.encode())
    second, first = pubmed.search("BRCA1")
    assert second == {
        "pmid": "2", "title": "The BRCA1 gene", "abstract": "METHODS: We tested it.\nDone.",
        "journal": "Test Journal", "year": 2020,
    }
    assert (first["pmid"], first["year"], first["abstract"]) == ("1", 1998, "")


@pytest.mark.parametrize("key, rate", [("", 3), ("fixture-key", 10)])
def test_key_and_email_are_sent_only_when_set(monkeypatch, key, rate):
    monkeypatch.setenv("NCBI_API_KEY", key)
    monkeypatch.setenv("NCBI_EMAIL", "lab@example.test" if key else "")
    rates, requests = [], []

    class Stop(Exception):
        pass

    def stop(request, timeout):
        requests.append(request)
        raise Stop

    monkeypatch.setattr(pubmed, "_wait", rates.append)
    monkeypatch.setattr(pubmed, "urlopen", stop)
    with pytest.raises(Stop):
        pubmed.search("BRCA1")
    body = requests[0].data.decode()
    assert rates == [rate]
    assert ("api_key=fixture-key" in body) == bool(key)
    assert ("email=lab%40example.test" in body) == bool(key)
    assert "fixture-key" not in requests[0].full_url


def _http_error(code, retry_after=None):
    headers = Message()
    if retry_after:
        headers["Retry-After"] = retry_after
    return HTTPError(pubmed.URL, code, "fixture", headers, BytesIO())


@pytest.mark.parametrize("answers, sleeps, succeeds", [
    ([_http_error(429, "7"), b"ok"], [7], True),
    ([_http_error(429, "3600"), b"ok"], [30], True),  # capped
    ([_http_error(429, "Wed, 21 Oct 2026 07:28:00 GMT"), b"ok"], [1], True),
    ([_http_error(503), URLError("no route"), b"ok"], [1, 2], True),
    ([_http_error(500), TimeoutError(), _http_error(429)], [1, 2], False),
    ([_http_error(400)], [], False),
])
def test_retry(monkeypatch, answers, sleeps, succeeds):
    left, slept, waits = list(answers), [], []

    def respond(request, timeout):
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return BytesIO(answer)

    monkeypatch.setattr(pubmed, "urlopen", respond)
    monkeypatch.setattr(pubmed, "_wait", waits.append)
    monkeypatch.setattr(pubmed.time, "sleep", slept.append)
    if succeeds:
        assert pubmed._post("esearch.fcgi", {"term": "BRCA1"}) == b"ok"
    else:
        with pytest.raises(type(answers[-1])) as error:
            pubmed._post("esearch.fcgi", {"term": "BRCA1"})
        assert error.value is answers[-1]
    assert slept == sleeps
    assert waits == [3] * len(answers)  # retries are rate limited too
    assert left == []


def test_rate_limit_spacing(monkeypatch):
    monkeypatch.undo()  # the real _wait
    now, slept = [100.0], []

    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(pubmed, "_next_request", 0.0)
    monkeypatch.setattr(pubmed.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(pubmed.time, "sleep", sleep)
    for _ in range(3):
        pubmed._wait(3)
    assert slept == pytest.approx([1 / 3, 1 / 3])
    now[0] += 5
    pubmed._wait(10)
    pubmed._wait(10)
    assert slept[2:] == pytest.approx([1 / 10])


def test_cache_round_trip_and_expiry_in_postgres(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    monkeypatch.undo()  # the real cache functions and the repo root
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(pubmed.settings, "database_url", url)
    command.upgrade(Config("alembic.ini"), "head")
    key = f"pubmed:fixture:{uuid4().hex}"
    assert pubmed._cache_read(key) is None
    pubmed._cache_write(key, [{"pmid": "1"}])
    assert pubmed._cache_read(key) == [{"pmid": "1"}]
    monkeypatch.setattr(pubmed, "CACHE_DAYS", -1)
    pubmed._cache_write(key, [])
    assert pubmed._cache_read(key) is None

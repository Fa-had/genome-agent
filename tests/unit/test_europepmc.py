import json
from email.message import Message
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest
import vcr

from tools import europepmc, pubmed

QUERY = "BRCA1 pathogenic variant breast cancer"


def _clean_response(response):
    keep = {"content-type"}
    response["headers"] = {k: v for k, v in response["headers"].items() if k.lower() in keep}
    return response


replay = vcr.VCR(
    cassette_library_dir=str(Path(__file__).parents[1] / "cassettes"),
    record_mode="none",
    match_on=["method", "uri", "body"],
    before_record_response=_clean_response,
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No waiting and no database; the cache is a dict."""
    monkeypatch.setattr(pubmed, "_wait", lambda per_second: None)
    cache = {}
    monkeypatch.setattr(europepmc, "_cache_read", cache.get)
    monkeypatch.setattr(europepmc, "_cache_write", cache.__setitem__)
    return cache


def _answers(monkeypatch, *answers):
    """Serve these in order instead of the network; any further request fails the test."""
    left = list(answers)

    def respond(request, timeout):
        assert left, "unexpected request"
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return BytesIO(answer)

    monkeypatch.setattr(pubmed, "urlopen", respond)
    return left


def _results(*records):
    return json.dumps({"resultList": {"result": list(records)}}).encode()


def test_brca1_search_replays_and_is_cached():
    with replay.use_cassette("europepmc_brca1.yaml") as cassette:
        papers = europepmc.search(QUERY)
        assert cassette.play_count == 1
        assert europepmc.search(QUERY) == papers
        assert cassette.play_count == 1  # second search came from the cache
        found = json.loads(cassette.responses[0]["body"]["string"])["resultList"]["result"]
    assert [paper["pmid"] for paper in papers] == [item["pmid"] for item in found]
    assert len(papers) == 5
    for paper in papers:
        assert set(paper) == {"pmid", "title", "abstract", "journal", "year"}
        assert paper["title"] and paper["journal"]
        assert 1990 <= paper["year"] <= 2100
        assert "<h4>" not in paper["abstract"]
    assert any("BRCA1" in paper["abstract"] for paper in papers)


def test_results_without_a_pmid_are_skipped_and_text_is_cleaned(monkeypatch):
    full = {
        "pmid": "2",
        "title": "The <i>BRCA1</i> gene",
        "abstractText": "<h4>Methods</h4>We  <b>tested</b> it.<h4>Results</h4>p < 0.05 &amp; n > 3.",
        "journalInfo": {"journal": {"title": "Test Journal"}},
        "pubYear": "2020",
    }
    _answers(monkeypatch, _results({"id": "PPR1", "title": "Preprint"}, full, {"pmid": "1"}, full))
    assert europepmc.search("BRCA1") == [
        {
            "pmid": "2", "title": "The BRCA1 gene",
            "abstract": "Methods: We tested it.\nResults: p < 0.05 & n > 3.",
            "journal": "Test Journal", "year": 2020,
        },
        {"pmid": "1", "title": "", "abstract": "", "journal": "", "year": None},
    ]


def test_empty_result_is_cached(monkeypatch, offline):
    _answers(monkeypatch, _results())
    assert europepmc.search("no such paper") == []
    assert europepmc.search("no such paper") == []
    assert list(offline.values()) == [[]]


@pytest.mark.parametrize("body", [
    b"<html>Service unavailable</html>",
    b"[]",
    b'{"errCode": 404, "errMsg": "Invalid query"}',
    b'{"resultList": {"result": ["text"]}}',
])
def test_bad_response_raises_and_is_not_cached(monkeypatch, offline, body):
    _answers(monkeypatch, body)
    with pytest.raises(ValueError):
        europepmc.search("BRCA1")
    assert offline == {}


def test_retries_after_429(monkeypatch):
    headers = Message()
    headers["Retry-After"] = "4"
    slept = []
    monkeypatch.setattr(pubmed.time, "sleep", slept.append)
    left = _answers(
        monkeypatch, HTTPError(europepmc.URL, 429, "fixture", headers, BytesIO()),
        _results({"pmid": "1"}),
    )
    assert [paper["pmid"] for paper in europepmc.search("BRCA1")] == ["1"]
    assert slept == [4]
    assert left == []


@pytest.mark.parametrize("query, size", [("  ", 5), ("BRCA1", 0)])
def test_invalid_arguments(query, size):
    with pytest.raises(ValueError):
        europepmc.search(query, size)

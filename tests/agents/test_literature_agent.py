from datetime import date

import pytest

from agents import literature_agent
from agents.literature_agent import find_papers

YEAR = date.today().year
VARIANT = ("BRCA1", "rs80357906", "NM_007294.4:c.5266dupC")


def paper(pmid, title="Unrelated title", abstract="", year=2000, journal="Test Journal"):
    return {
        "pmid": pmid, "title": title, "abstract": abstract, "journal": journal, "year": year,
    }


@pytest.fixture
def search(monkeypatch):
    """Serve fake results; an exception as the result is raised. Returns the queries sent."""
    def install(pubmed=(), europepmc=()):
        queries = {"pubmed": [], "europepmc": []}

        def fake(name, result):
            def run(query, max_results=5):
                queries[name].append(query)
                if isinstance(result, Exception):
                    raise result
                return list(result)
            return run

        monkeypatch.setattr(literature_agent.pubmed, "search", fake("pubmed", pubmed))
        monkeypatch.setattr(literature_agent.europepmc, "search", fake("europepmc", europepmc))
        return queries

    return install


def pmids(papers):
    return [item["pmid"] for item in papers]


@pytest.mark.parametrize("found, kept", [(0, 0), (1, 1), (5, 5), (8, 5)])
def test_returns_zero_to_five_papers_with_the_agreed_fields(search, found, kept):
    search(pubmed=[paper(str(n), "BRCA1 gene study") for n in range(1, found + 1)])
    papers = find_papers(*VARIANT)
    assert len(papers) == kept
    for item in papers:
        assert set(item) == {
            "pmid", "title", "year", "journal", "score", "summary", "abstract",
        }
        assert item["pmid"].isdigit()
        assert 0 <= item["score"] <= 1


def test_papers_without_a_numeric_pmid_are_dropped(search):
    search(pubmed=[paper("PPR123", "BRCA1 gene"), paper("", "BRCA1 gene"), paper("7", "BRCA1 gene")])
    assert pmids(find_papers(*VARIANT)) == ["7"]


def test_sorted_by_score_and_ties_by_numeric_pmid(search):
    search(
        pubmed=[
            paper("100", "BRCA1 carriers"),
            paper("20", "BRCA1 carriers"),
            paper("3", abstract="We studied BRCA1 variants."),
        ],
        europepmc=[paper("4", "BRCA1 c.5266dupC (rs80357906)", year=YEAR)],
    )
    papers = find_papers(*VARIANT)
    assert pmids(papers) == ["4", "20", "100", "3"]
    assert papers[0]["score"] == 1
    assert papers[1]["score"] == papers[2]["score"]


def test_new_off_topic_paper_is_dropped(search):
    search(pubmed=[
        paper("1", "Crop yields", "BRCA10 and rs803579061 are other names.", year=YEAR),
        paper("2", abstract="We studied BRCA1 variants.", year=1995),
    ])
    assert pmids(find_papers(*VARIANT)) == ["2"]


def test_newer_paper_wins_when_matches_are_equal(search):
    search(pubmed=[
        paper("1", "BRCA1 gene", year=None),
        paper("2", "BRCA1 gene", year=YEAR - 1),
        paper("3", "BRCA1 gene", year=YEAR + 1),
    ])
    assert pmids(find_papers(*VARIANT)) == ["3", "2", "1"]


def test_gene_that_is_also_a_word_matches_only_as_a_symbol(search):
    search(pubmed=[paper("1", "Patients who met the criteria"), paper("2", "MET gene amplification")])
    assert pmids(find_papers("MET", None, None)) == ["2"]


def test_both_sources_are_merged_by_pmid_and_gaps_are_filled(search):
    search(
        pubmed=[paper("1", "BRCA1 gene", abstract="")],
        europepmc=[paper("1", "Other title", "From Europe PMC."), paper("2", "BRCA1 gene")],
    )
    papers = find_papers(*VARIANT)
    assert sorted(pmids(papers)) == ["1", "2"]
    first = next(item for item in papers if item["pmid"] == "1")
    assert (first["title"], first["summary"]) == ("BRCA1 gene", "From Europe PMC.")


@pytest.mark.parametrize("variant, expected", [
    (VARIANT, ['"BRCA1" AND "rs80357906"', '"BRCA1" AND "c.5266dupC"']),
    (("BRCA1", "rs80357906", None), ['"BRCA1" AND "rs80357906"']),
    (("BRCA1", ".", ""), ['"BRCA1"']),
    ((None, "rs80357906", None), ['"rs80357906"']),
    ((None, ".", ""), []),
])
def test_queries_are_short_and_sent_to_both_sources(search, variant, expected):
    queries = search()
    assert find_papers(*variant) == []
    human = [f"({query}) NOT (animals[mh] NOT humans[mh])" for query in expected]
    assert queries == {"pubmed": human, "europepmc": expected}


@pytest.mark.parametrize("abstract, summary", [
    ("", ""),
    ("Only one sentence.", "Only one sentence."),
    ("One is 0.05. Two follows! Three is cut.", "One is 0.05.\nTwo follows!"),
    ("BACKGROUND: First\nRESULTS: Second. Third.", "BACKGROUND: First\nRESULTS: Second."),
    ("We follow Smith et al. 2019 here. p53 was normal. Third.",
     "We follow Smith et al. 2019 here.\np53 was normal."),
])
def test_summary_is_the_first_two_sentences(search, abstract, summary):
    search(pubmed=[paper("1", "BRCA1 gene", abstract)])
    found = find_papers(*VARIANT)[0]
    assert found["summary"] == summary
    assert found["abstract"] == abstract  # the full text, not cut


def test_one_failing_source_does_not_lose_the_other(search):
    queries = search(pubmed=OSError("down"), europepmc=[paper("1", "BRCA1 gene")])
    assert pmids(find_papers(*VARIANT)) == ["1"]
    assert len(queries["pubmed"]) == 1


def test_error_is_raised_when_no_source_answers(search):
    search(pubmed=OSError("down"), europepmc=ValueError("bad answer"))
    with pytest.raises(ValueError, match="bad answer"):
        find_papers(*VARIANT)


@pytest.mark.parametrize("title, abstract, kept", [
    ("Transient tachypnoea", "Transient tachypnoea of the neonate (TTN) is common.", False),
    ("The Cas12m effector", "It recognizes a 5'-TTN' motif. It has no known gene target.", False),
    ("Titin in the heart", "Heart failure was linked to rare variants in TTN and BAG3.", True),
    ("Assessment of Genes in Dilated Cardiomyopathy", "Evidence was strong for TTN.", True),
    ("Genes in crop yields", "TTN10 was measured.", False),  # the symbol itself is missing
    ("Case report", "We saw c.1A > G in one family.", True),  # exact variant, no symbol
    ("Case report", "We saw RS7 in one family.", True),
])
def test_symbol_must_be_used_as_a_gene_unless_the_variant_is_named(search, title, abstract, kept):
    search(pubmed=[paper("1", title, abstract)])
    assert pmids(find_papers("TTN", "rs7", "c.1A>G")) == (["1"] if kept else [])

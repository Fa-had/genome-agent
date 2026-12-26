from pathlib import Path
from unittest.mock import MagicMock
from urllib.error import URLError

import pytest
import vcr

from bio import annotation
from bio.annotation import _myvariant, _vep
from tools import myvariant, vep

replay = vcr.VCR(
    cassette_library_dir=str(Path(__file__).parents[1] / "cassettes"),
    record_mode="none",
    match_on=["method", "uri", "body"],
)


@replay.use_cassette("myvariant_grch38.yaml")
def test_myvariant_grch38_batch():
    ids = ["chr11:g.5227002T>A", "chr7:g.140753336A>T"]
    hits = myvariant.annotate(ids, "GRCh38")
    assert set(hits) == set(ids)
    assert hits[ids[0]]["clinvar"]["variant_id"] == 15333
    assert _myvariant(hits[ids[0]]) == {
        "gene": "HBB", "consequence": "missense_variant", "hgvs": "c.20A>T",
        "gnomad_af": 0.0126564, "sift": 0.025, "polyphen": 0.001, "cadd": 14.4,
    }


@replay.use_cassette("vep_grch38.yaml")
def test_vep_grch38_batch():
    key = "11 5227002 . T A . . ."
    hit = vep.annotate([key], "GRCh38")[key]
    parsed = _vep(hit, "A")
    assert parsed["gene"] == "HBB"
    assert parsed["consequence"] == "missense_variant"
    assert parsed["hgvs"].endswith(":c.20A>T")
    assert parsed["cadd"] == 14.4


@pytest.mark.parametrize("in_vcf, in_myvariant, in_vep, expected", [
    ("rs1", "rs2", ["rs3"], "rs1"),
    (None, "rs2", ["rs3"], "rs2"),
    (None, None, ["COSV9", "rs3"], "rs3"),
    (None, None, ["COSV9"], None),
    (None, None, [], None),
])
def test_rsid_comes_from_the_vcf_then_myvariant_then_vep(
    monkeypatch, in_vcf, in_myvariant, in_vep, expected
):
    row = {"id": 1, "chrom": "1", "pos": 100, "ref": "A", "alt": "G", "variation_id": None,
           "clnsig": None, "review_status": None, "clinvar_gene": None, "rsid": in_vcf}
    hits = {
        myvariant: {"chr1:g.100A>G": {"dbsnp": {"rsid": in_myvariant}} if in_myvariant else {}},
        vep: {"1 100 . A G . . .": {"colocated_variants": [{"id": name} for name in in_vep]}},
    }
    monkeypatch.setattr(annotation, "cached_call", lambda _store, provider, *_: hits[provider])
    [result] = annotation._annotate_batch(None, [row], "GRCh38", [], [], MagicMock())
    assert result["raw"].obj == ({"rsid": expected} if expected else {})


def _store(count):
    """A fake store with a job of `count` variants."""
    store = MagicMock()
    conn = store.connect.return_value.__enter__.return_value
    conn.execute.return_value.fetchall.return_value = [
        {"id": n, "chrom": "1", "pos": n, "ref": "A", "alt": "G", "variation_id": None,
         "clnsig": None, "review_status": None, "clinvar_gene": None, "rsid": None}
        for n in range(1, count + 1)
    ]
    return store


def _messages(store):
    return [call.args[2] for call in store.add_event.call_args_list]


@pytest.mark.parametrize("count, first, written", [
    (1371, "160 of 1,371", 9),  # VEP gets 80 at a time, and 80 is less than 10%
    (20_000, "2,000 of 20,000", 9),
    (5, None, 0), (0, None, 0),  # done in one request
])
def test_progress_is_written_about_every_ten_percent(monkeypatch, count, first, written):
    monkeypatch.setattr(annotation, "cached_call", lambda *_: {})
    store = _store(count)
    annotation.annotate_job(store, "job", "GRCh38")
    messages = _messages(store)
    assert len(messages) == written
    assert not first or messages[0] == f"Annotating variants: {first}"


@pytest.mark.parametrize("error, vep_calls", [
    (TimeoutError(), 3), (URLError(TimeoutError()), 3),
    (OSError("refused"), 5),  # fails at once, so it costs no time
])
def test_vep_is_skipped_for_the_rest_of_the_job_after_three_timeouts(
    monkeypatch, error, vep_calls
):
    store = _store(400)  # five VEP batches of 80
    calls = []

    def cached_call(_store, provider, _ids, _build):
        calls.append(provider)
        if provider is annotation.vep:
            raise error
        return {}

    monkeypatch.setattr(annotation, "cached_call", cached_call)
    assert annotation.annotate_job(store, "job", "GRCh38") == (0, 400)
    assert calls.count(annotation.vep) == vep_calls
    steps = [f"Annotating variants: {done} of 400" for done in (80, 160, 240, 320)]
    messages = _messages(store)
    if vep_calls == 3:
        skip_note, total = messages.pop(3), messages.pop()  # at once, and the number at the end
        assert "VEP did not answer 3 times, so it is skipped" in skip_note
        assert "3 timeouts), so 160 variants" in total
    assert messages == steps

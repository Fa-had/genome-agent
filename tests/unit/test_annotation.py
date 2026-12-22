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


@pytest.mark.parametrize("error, vep_calls", [
    (TimeoutError(), 3), (URLError(TimeoutError()), 3),
    (OSError("refused"), 5),  # fails at once, so it costs no time
])
def test_vep_is_skipped_for_the_rest_of_the_job_after_three_timeouts(
    monkeypatch, error, vep_calls
):
    rows = [
        {"id": n, "chrom": "1", "pos": n, "ref": "A", "alt": "G", "variation_id": None,
         "clnsig": None, "review_status": None, "clinvar_gene": None}
        for n in range(1, 401)  # five VEP batches of 80
    ]
    store = MagicMock()
    conn = store.connect.return_value.__enter__.return_value
    conn.execute.return_value.fetchall.return_value = rows
    calls = []

    def cached_call(_store, provider, _ids, _build):
        calls.append(provider)
        if provider is annotation.vep:
            raise error
        return {}

    monkeypatch.setattr(annotation, "cached_call", cached_call)
    assert annotation.annotate_job(store, "job", "GRCh38") == (0, 400)
    assert calls.count(annotation.vep) == vep_calls
    messages = [call.args[2] for call in store.add_event.call_args_list]
    if vep_calls == 3:
        assert len(messages) == 1 and "3 timeouts), so 160 variants" in messages[0]
    else:
        assert messages == []

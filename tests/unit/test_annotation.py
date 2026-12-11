from pathlib import Path

import vcr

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

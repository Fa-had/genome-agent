from http.client import IncompleteRead
from pathlib import Path

import pytest
import vcr

from bio import reference
from bio.vcf import parse_vcf
from tools import ucsc

ROOT = Path(__file__).parents[2]
replay = vcr.VCR(cassette_library_dir=str(ROOT / "tests/cassettes"), record_mode="none")


def test_every_demo_variant_has_saved_dna_with_its_ref_at_the_position():
    variants = parse_vcf(ROOT / "data/sample/demo_grch38.vcf").variants
    assert len(variants) == 100
    for v in variants:
        place = reference.window("GRCh38", v.chrom, v.pos)
        dna = reference.demo_sequence(place)
        assert dna and len(dna) == 101 and dna[50 : 50 + len(v.ref)] == v.ref


def test_the_window_is_50_bp_each_side_and_stops_at_the_chromosome_ends():
    assert reference.window("GRCh38", "17", 43106487)[2:4] == (43106437, 43106537)
    assert reference.window("GRCh38", "MT", 5)[2:4] == (1, 55)
    assert reference.window("GRCh38", "MT", 16569)[2:4] == (16519, 16569)
    for build, chrom, pos in [
        ("GRCh38", "MT", 16570), ("GRCh38", "1", 0), ("GRCh38", "alt_contig", 5), (None, "1", 5),
    ]:
        assert reference.window(build, chrom, pos) is None


def test_the_demo_file_is_only_for_its_own_build():
    place = reference.window("GRCh38", "1", 5864050)
    assert reference.demo_sequence(place)
    assert reference.demo_sequence(place._replace(build="GRCh37")) is None


def test_ref_check_with_a_ref_longer_than_the_window():
    place = reference.window("GRCh38", "1", 1000)
    dna = "A" * 50 + "C" + "G" * 50
    assert reference.matches(place, dna, 1000, "C" + "G" * 80)
    assert reference.matches(place, dna, 1000, "cg")
    assert not reference.matches(place, dna, 1000, "T")


@replay.use_cassette("ucsc_sequence.yaml")
def test_ucsc_answers_in_both_builds_and_for_mitochondria():
    # The HBB sickle cell position: REF is T on the forward strand, at another place in each build.
    assert ucsc.sequence("GRCh38", "11", 5227000, 5227004)[2] == "T"
    assert ucsc.sequence("GRCh37", "11", 5248230, 5248234)[2] == "T"
    # GRCh37 files use rCRS, which has A at 73. UCSC's hg19 has G there.
    assert ucsc.sequence("GRCh37", "MT", 73, 73) == "A"


@pytest.mark.parametrize(
    ("body", "error"),
    [(b'{"dna": "ACG"}', ValueError), (b'{"dna": "<b>x"}', ValueError), (b"[]", ValueError),
     (b"<html>", ValueError), (IncompleteRead(b""), OSError)],
)
def test_a_bad_ucsc_answer_is_an_error(monkeypatch, body, error):
    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def read(self):
            if isinstance(body, Exception):
                raise body
            return body

    monkeypatch.setattr(ucsc, "urlopen", lambda *_, **__: Reply())
    with pytest.raises(error):
        ucsc.sequence("GRCh38", "1", 100, 104)

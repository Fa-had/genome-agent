import pytest

from bio.keys import (
    is_small_variant,
    make_key,
    myvariant_id,
    normalize_chrom,
    parse_key,
    trim_alleles,
    variant_type,
)


def test_normalize_chrom():
    assert normalize_chrom("chr1") == "1" and normalize_chrom("1") == "1"
    assert normalize_chrom("chrX") == "X" and normalize_chrom("chry") == "Y"
    assert (
        normalize_chrom("chrM") == "MT"
        and normalize_chrom("M") == "MT"
        and normalize_chrom("MT") == "MT"
    )
    assert normalize_chrom("chrUn_KI270302v1") == "Un_KI270302v1"


def test_key_is_the_same_with_or_without_chr_prefix_and_case():
    assert make_key("chr17", 100, "g", "a") == make_key("17", 100, "G", "A") == "17:100:G:A"


@pytest.mark.parametrize(
    "pos,ref,alt,expected",
    [
        (100, "A", "G", (100, "A", "G")),  # SNV unchanged
        (100, "GCT", "GC", (101, "CT", "C")),  # deletion: prefix trimmed down to the anchor
        (100, "ACTT", "ACT", (101, "CT", "C")),  # suffix then prefix
        (100, "ATG", "ACG", (101, "T", "C")),  # MNV that is really an SNV
        (100, "C", "CAT", (100, "C", "CAT")),  # insertion keeps its anchor
        (100, "AT", "GC", (100, "AT", "GC")),  # real MNV unchanged
    ],
)
def test_trim_alleles(pos, ref, alt, expected):
    assert trim_alleles(pos, ref, alt) == expected


@pytest.mark.parametrize(
    "ref,alt", [("A", "<DEL>"), ("A", "*"), ("A", "."), ("N", "A"), ("A", "A")]
)
def test_make_key_rejects_unsupported_alleles(ref, alt):
    with pytest.raises(ValueError):
        make_key("1", 10, ref, alt)


def test_parse_key_round_trip():
    key = make_key("chr7", 117559590, "ATCT", "A")
    assert parse_key(key) == ("7", 117559590, "ATCT", "A")


def test_variant_type():
    assert variant_type("A", "G") == "snv"
    assert variant_type("AT", "GC") == "mnv"
    assert variant_type("CT", "C") == "deletion"
    assert variant_type("C", "CAT") == "insertion"
    assert variant_type("CT", "GAA") == "delins"


@pytest.mark.parametrize(
    "args,expected",
    [
        (("chr7", 140453136, "A", "T"), "chr7:g.140453136A>T"),
        (("7", 100, "CT", "C"), "chr7:g.101del"),  # one base deleted
        (("7", 100, "CTAG", "C"), "chr7:g.101_103del"),  # three bases deleted
        (("7", 100, "C", "CAT"), "chr7:g.100_101insAT"),
        (("7", 100, "CT", "GAA"), "chr7:g.100_101delinsGAA"),
        (("chrM", 8993, "T", "G"), "chrMT:g.8993T>G"),
        (("X", 50, "GCT", "GC"), "chrX:g.52del"),  # trimmed first
    ],
)
def test_myvariant_id(args, expected):
    assert myvariant_id(*args) == expected


def test_is_small_variant():
    assert is_small_variant("A", "G") and is_small_variant("ACT", "A")
    assert not is_small_variant("A", "<DEL>") and not is_small_variant("A" * 60, "A")
    assert not is_small_variant("N", "A")


def test_refseq_chromosome_names_are_primary_chromosomes():
    names = ["NC_000001.11", "NC_000022.10", "NC_000023.11", "nc_000024.9", "NC_012920.1"]
    assert [normalize_chrom(name) for name in names] == ["1", "22", "X", "Y", "MT"]
    # The Epstein-Barr virus and the old hg19 chrM are no human reference chromosomes here.
    others = ["NC_007605.1", "NC_001807.4", "NC_000025.1", "NT_167222.1"]
    assert [normalize_chrom(name) for name in others] == others

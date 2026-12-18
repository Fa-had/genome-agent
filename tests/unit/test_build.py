from pathlib import Path

import pytest

from bio.build import GRCH37_LENGTHS, GRCH38_LENGTHS, detect_build, is_known_contig
from bio.vcf import VcfError, parse_vcf
from tests.helpers_vcf import row, write_vcf

GRCH37_FILE = Path("tests/fixtures/test_grch37.vcf")
DEMO_FILE = Path("data/sample/demo_grch38.vcf")


def contigs(lengths, prefix="chr", only=None):
    return [
        f"##contig=<ID={prefix}{c},length={n}>" for c, n in lengths.items() if not only or c in only
    ]


def vcf(tmp_path, rows, *meta):
    return parse_vcf(write_vcf(tmp_path / "t.vcf", rows, ["##fileformat=VCFv4.2", *meta]))


def test_grch37_test_file_is_grch37():
    p = parse_vcf(GRCH37_FILE)
    r = detect_build(p.header, p.variants)
    assert (r.build, r.method, r.confidence, r.needs_confirmation) == (
        "GRCh37",
        "header_lengths",
        "high",
        False,
    )


def test_grch38_header_is_grch38(tmp_path):
    p = vcf(tmp_path, [row()], *contigs(GRCH38_LENGTHS))
    assert detect_build(p.header, p.variants).build == "GRCh38"


@pytest.mark.skipif(not DEMO_FILE.exists(), reason="run `make demo-vcf` first (T-08)")
def test_the_demo_file_is_grch38():
    p = parse_vcf(DEMO_FILE)
    r = detect_build(p.header, p.variants)
    assert r.build == "GRCh38" and not r.needs_confirmation and len(p.variants) == 100


def test_prefix_does_not_matter(tmp_path):
    for prefix in ("chr", ""):
        p = vcf(tmp_path, [row()], *contigs(GRCH37_LENGTHS, prefix))
        assert detect_build(p.header, p.variants).build == "GRCh37"


def test_reference_tag_when_the_header_has_no_lengths(tmp_path):
    for tag, build in [
        ("GRCh38.p14", "GRCh38"),
        ("file:///x/hg19.fa", "GRCh37"),
        ("human_g1k_v37.fasta", "GRCh37"),
    ]:
        p = vcf(tmp_path, [row()], f"##reference={tag}")
        r = detect_build(p.header, p.variants)
        assert (r.build, r.method, r.confidence) == (build, "reference_tag", "medium")


def test_reference_allele_suggests_build_without_header(tmp_path):
    p = vcf(tmp_path, [row(chrom="19", pos=45411941, ref="T", alt="C")])
    r = detect_build(p.header, p.variants)
    assert (r.build, r.method, r.needs_confirmation) == ("GRCh37", "reference_alleles", True)


def test_reference_allele_conflict_requires_confirmation(tmp_path):
    p = vcf(tmp_path, [row(chrom="19", pos=45411941, ref="T", alt="C")], "##reference=GRCh38")
    r = detect_build(p.header, p.variants)
    assert r.build is None and r.needs_confirmation and "conflict" in r.warnings[0]


@pytest.mark.parametrize("ref,legacy", [("G", True), ("A", False)])
def test_chr_m_warns_about_legacy_hg19_without_voting_for_assembly(tmp_path, ref, legacy):
    p = vcf(tmp_path, [row(chrom="chrM", pos=73, ref=ref, alt="T")])
    r = detect_build(p.header, p.variants)
    assert r.build is None
    assert any("Legacy hg19" in warning for warning in r.warnings) == legacy


def test_positions_that_only_fit_one_build(tmp_path):
    p37 = vcf(tmp_path, [row(chrom="1", pos=249_000_000)])  # longer than chr1 in GRCh38
    r = detect_build(p37.header, p37.variants)
    assert (r.build, r.method, r.needs_confirmation) == ("GRCh37", "position_range", True)
    p38 = vcf(tmp_path, [row(chrom="3", pos=198_200_000)])  # longer than chr3 in GRCh37
    assert detect_build(p38.header, p38.variants).build == "GRCh38"


def test_undecidable_file_asks_the_user(tmp_path):
    p = vcf(tmp_path, [row(chrom="1", pos=1000), row(chrom="2", pos=2000)])
    r = detect_build(p.header, p.variants)
    assert r.build is None and r.method == "none" and r.needs_confirmation


def test_header_lengths_beat_the_reference_tag(tmp_path):
    p = vcf(tmp_path, [row()], "##reference=GRCh37", *contigs(GRCH38_LENGTHS))
    assert detect_build(p.header, p.variants).build == "GRCh38"


def test_mixed_header_asks_the_user(tmp_path):
    meta = [*contigs(GRCH37_LENGTHS, only={"1", "2"}), *contigs(GRCH38_LENGTHS, only={"3", "4"})]
    p = vcf(tmp_path, [row()], *meta)
    r = detect_build(p.header, p.variants)
    assert r.build is None and r.needs_confirmation


def test_declared_build_with_impossible_positions_asks_the_user(tmp_path):
    p = vcf(tmp_path, [row(chrom="1", pos=249_000_000)], *contigs(GRCH38_LENGTHS))
    r = detect_build(p.header, p.variants)
    assert r.build == "GRCh38" and r.needs_confirmation and r.warnings


@pytest.mark.parametrize(
    "meta,rows",
    [
        (["##contig=<ID=1,length=195471971>"], []),  # mouse chr1 length
        (["##contig=<ID=chr1,length=248387328>"], []),  # T2T-CHM13 chr1
        (["##contig=<ID=chr1,length=247249719>"], []),  # hg18 chr1
        ([], [row(chrom="scaffold_12")]),  # not a human contig
        ([], [row(chrom="chr1"), row(chrom="Chr1_mouse")]),
        (["##contig=<ID=contig_7,length=500>"], []),
        ([], [row(chrom="1", pos=300_000_000)]),  # past the end of chr1 in both builds
    ],
)
def test_unknown_contigs_and_assemblies_are_unsupported_build(tmp_path, meta, rows):
    p = vcf(tmp_path, rows, *meta)
    with pytest.raises(VcfError) as e:
        detect_build(p.header, p.variants)
    assert e.value.code == "UNSUPPORTED_BUILD"


def test_alt_decoy_and_mito_contigs_are_allowed(tmp_path):
    names = [
        "GL000207.1",
        "chrUn_KI270302v1",
        "chr1_KI270706v1_random",
        "chr6_GL000250v2_alt",
        "hs37d5",
        "NC_007605",
        "HLA-A*01:01",
        "MT",
        "chrM",
    ]
    assert all(is_known_contig(n) for n in names)
    p = vcf(
        tmp_path,
        [row(chrom="GL000207.1")],
        *contigs(GRCH37_LENGTHS),
        "##contig=<ID=GL000207.1,length=4262>",
    )
    assert detect_build(p.header, p.variants).build == "GRCh37"
    assert not is_known_contig("scaffold_1") and not is_known_contig("chr23")

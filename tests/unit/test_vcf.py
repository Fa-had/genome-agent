import gzip
from pathlib import Path

import pytest

from bio.vcf import VcfError, check_upload_file, parse_vcf
from tests.helpers_vcf import COLS, row, write_vcf

GRCH37_FILE = Path("tests/fixtures/test_grch37.vcf")


def test_parses_a_simple_file(tmp_path):
    p = parse_vcf(
        write_vcf(tmp_path / "a.vcf", [row(pos=100), row(chrom="chr2", pos=200, ref="CT", alt="C")])
    )
    assert p.n_records == 2 and len(p.variants) == 2
    v = p.variants[1]
    assert (v.chrom, v.pos, v.ref, v.alt, v.key) == ("2", 200, "CT", "C", "2:200:CT:C")
    assert (v.qual, v.filter, v.dp, v.gt, v.line) == (50.0, "PASS", 20, "0/1", 5)
    assert p.header.samples == ["S1"] and p.header.fileformat == "VCFv4.2"


def test_multiallelic_record_is_split_into_one_variant_per_alt(tmp_path):
    p = parse_vcf(
        write_vcf(
            tmp_path / "m.vcf",
            [row(alt="G,T", sample="1/2:30"), row(pos=200, alt="C,T", sample="0/1:30")],
        )
    )
    assert p.n_records == 2 and len(p.variants) == 4
    a, b, c, d = p.variants
    assert (a.alt, a.allele_index, a.n_alts, a.carries_alt) == ("G", 1, 2, True)
    assert (b.alt, b.allele_index, b.carries_alt) == ("T", 2, True)
    assert (c.alt, c.carries_alt) == ("C", True) and (d.alt, d.carries_alt) == (
        "T",
        False,
    )  # 0/1 carries allele 1 only
    assert a.dp == b.dp == 30 and a.qual == b.qual and a.line == b.line


def test_genotype_flags(tmp_path):
    p = parse_vcf(
        write_vcf(
            tmp_path / "g.vcf",
            [row(sample="0/0:20"), row(pos=2, sample="./.:20"), row(pos=3, fmt="DP", sample="20")],
        )
    )
    assert [v.carries_alt for v in p.variants] == [False, None, None]


def test_dp_falls_back_to_info_dp(tmp_path):
    p = parse_vcf(
        write_vcf(
            tmp_path / "d.vcf",
            [
                row(info="DP=77;AF=0.5", fmt="GT", sample="0/1"),
                row(pos=2, info="DP=77", sample="0/1:15"),
            ],
        )
    )
    assert [v.dp for v in p.variants] == [77, 15]  # FORMAT/DP wins over INFO/DP


def test_missing_values_become_none(tmp_path):
    p = parse_vcf(write_vcf(tmp_path / "n.vcf", [row(qual=".", flt=".", fmt="GT", sample="0/1")]))
    v = p.variants[0]
    assert (v.qual, v.filter, v.dp) == (None, None, None)


def test_unsupported_alleles_are_skipped_and_counted_not_errors(tmp_path):
    rows = [
        row(alt="<DEL>"),
        row(pos=2, alt="*"),
        row(pos=3, alt="G]17:198982]"),
        row(pos=4, ref="N"),
        row(pos=5, alt="."),
        row(pos=6, ref="A" * 60, alt="A"),
        row(pos=7, alt="G,<DUP>"),
    ]
    p = parse_vcf(write_vcf(tmp_path / "s.vcf", rows))
    assert p.n_records == 7
    assert [v.alt for v in p.variants] == ["G"]  # only the plain G of the last record survives
    assert p.skipped == {
        "symbolic_or_breakend": 3,
        "spanning_deletion": 1,
        "ambiguous_base": 1,
        "no_alt": 1,
        "too_long": 1,
    }


def test_header_contigs_and_reference(tmp_path):
    meta = [
        "##fileformat=VCFv4.2",
        "##reference=GRCh38",
        "##contig=<ID=chr1,length=248956422>",
        "##contig=<ID=chrM,length=16569>",
    ]
    p = parse_vcf(write_vcf(tmp_path / "h.vcf", [], meta=meta))
    assert p.header.contigs == {"1": 248956422, "MT": 16569} and p.header.reference == "GRCh38"
    assert p.variants == [] and p.n_records == 0


def test_plain_and_gzip_give_the_same_result(tmp_path):
    plain = write_vcf(tmp_path / "a.vcf", [row(), row(pos=2, alt="G,T")])
    gz = tmp_path / "a.vcf.gz"
    gz.write_bytes(gzip.compress(plain.read_bytes()))
    assert parse_vcf(gz).variants == parse_vcf(plain).variants


@pytest.mark.parametrize(
    "rows,meta,line,fragment",
    [
        ([row(), "1\t100\t.\tA\tG"], None, 5, "expected 10 columns, found 5"),
        ([row(pos="abc")], None, 4, "POS must be a positive integer"),
        ([row(pos=0)], None, 4, "POS must be a positive integer"),
        ([row(ref="XYZ")], None, 4, "REF must be letters"),
        ([row(alt="G,12")], None, 4, "invalid ALT allele"),
        ([row(qual="high")], None, 4, "QUAL must be a number"),
        ([row(), row(chrom="")], None, 5, "empty CHROM"),
    ],
)
def test_bad_lines_report_the_line_number(tmp_path, rows, meta, line, fragment):
    with pytest.raises(VcfError) as e:
        parse_vcf(write_vcf(tmp_path / "bad.vcf", rows, meta))
    assert e.value.code == "INVALID_VCF" and e.value.line == line and fragment in e.value.message


def test_structure_errors(tmp_path):
    p = tmp_path / "x.vcf"
    p.write_text("not a vcf\n")
    with pytest.raises(VcfError, match=r"first line must start with ##fileformat"):
        parse_vcf(p)
    p.write_text("")
    with pytest.raises(VcfError, match="empty"):
        parse_vcf(p)
    p.write_text("##fileformat=VCFv4.2\n1\t100\t.\tA\tG\t50\tPASS\t.\n")
    with pytest.raises(VcfError, match="before the #CHROM") as e:
        parse_vcf(p)
    assert e.value.line == 2
    p.write_text("##fileformat=VCFv4.2\n##contig=<ID=1,length=5>\n")
    with pytest.raises(VcfError, match="missing the #CHROM"):
        parse_vcf(p)
    p.write_text("##fileformat=VCFv4.2\n#CHROM\tPOS\tREF\n")
    with pytest.raises(VcfError, match="#CHROM line must start"):
        parse_vcf(p)


def test_binary_garbage_is_invalid_vcf(tmp_path):
    p = tmp_path / "b.vcf"
    p.write_bytes(b"##fileformat=VCFv4.2\n\xff\xfe\x00\x80\n")
    with pytest.raises(VcfError) as e:
        parse_vcf(p)
    assert e.value.code == "INVALID_VCF"


def test_check_upload_file(tmp_path):
    ok = write_vcf(tmp_path / "ok.vcf", [row()])
    check_upload_file(ok, "ok.vcf")
    gz = tmp_path / "ok.vcf.gz"
    gz.write_bytes(gzip.compress(ok.read_bytes()))
    check_upload_file(gz, "ok.vcf.gz")
    for path, name in [(ok, "ok.txt"), (ok, "fake.vcf.gz"), (gz, "wrong.vcf")]:
        with pytest.raises(VcfError) as e:
            check_upload_file(path, name)
        assert e.value.code == "INVALID_VCF"
    notvcf = tmp_path / "n.vcf"
    notvcf.write_text("hello\nworld\n")
    with pytest.raises(VcfError, match="##fileformat"):
        check_upload_file(notvcf, "n.vcf")


def test_agrees_with_cyvcf2_on_a_real_style_file():
    cyvcf2 = pytest.importorskip("cyvcf2")
    mine = [(v.chrom, v.pos, v.ref, v.alt) for v in parse_vcf(GRCH37_FILE).variants]
    theirs = [(r.CHROM, r.POS, r.REF, a) for r in cyvcf2.VCF(str(GRCH37_FILE)) for a in r.ALT]
    assert mine == theirs


def test_a_damaged_gzip_is_an_invalid_file_not_a_crash(tmp_path):
    lines = "".join(row(pos=n * 7 + 1) + "\n" for n in range(1, 5000))
    good = gzip.compress(write_vcf(tmp_path / "a.vcf", []).read_bytes() + lines.encode())
    bad = tmp_path / "bad.vcf.gz"
    kinds = set()
    for place in range(200, len(good) - 100, len(good) // 40):  # each place breaks it differently
        bad.write_bytes(good[:place] + bytes(b ^ 0xFF for b in good[place:place + 40]) + good[place + 40:])
        with pytest.raises(VcfError) as e:
            check_upload_file(bad, "bad.vcf.gz")
        assert e.value.code == "INVALID_VCF"
        kinds.add(e.value.message)
    assert "the .gz file is damaged and cannot be unpacked" in kinds


BIG = "99999999999"


@pytest.mark.parametrize("bad, text", [
    (row(chrom="GL000220.1", pos=BIG), "POS is too large"),
    (row(pos="9" * 5000), "POS is too large"),
    (row(sample=f"0/1:{BIG}"), "DP is too large"),
    (row(flt="PA\0SS"), "NUL character"),
    (row(qual="nan"), "QUAL must be a number"), (row(qual="1e999"), "QUAL must be a number"),
])
def test_values_the_database_cannot_store_are_refused_with_the_line(tmp_path, bad, text):
    path = write_vcf(tmp_path / "x.vcf", [row(), bad])
    with pytest.raises(VcfError, match=text) as e:
        parse_vcf(path, keep=False)  # as the upload does
    assert (e.value.code, e.value.line) == ("INVALID_VCF", 5)


def test_the_largest_values_the_database_can_store_are_fine(tmp_path):
    most = 2_147_483_647
    path = write_vcf(tmp_path / "x.vcf", [row(chrom="GL000220.1", pos=most, sample=f"0/1:{most}")])
    [variant] = parse_vcf(path).variants
    assert (variant.pos, variant.dp) == (most, most)


@pytest.mark.parametrize("length", ["4\u00b2", "9" * 5000])
def test_a_contig_length_that_is_no_real_number_is_ignored(tmp_path, length):
    meta = ["##fileformat=VCFv4.2", f"##contig=<ID=1,length={length}>"]
    path = tmp_path / "x.vcf"
    path.write_text("\n".join([*meta, COLS, row()]) + "\n", encoding="utf-8")
    assert parse_vcf(path).header.contigs == {}

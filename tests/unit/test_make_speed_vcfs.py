from bio.qc import qc_filter
from bio.vcf import parse_vcf
from scripts.make_speed_vcfs import parse, sample, write

INFO = "platforms=5"


def _line(pos=100, ref="A", alt="G", qual="50", status="PASS", dp="30"):
    return f"chr1\t{pos}\t.\t{ref}\t{alt}\t{qual}\t{status}\t{INFO}\tGT:DP:GQ\t0/1:{dp}:99\n"


def test_only_records_that_pass_qc_as_one_variant_are_used():
    assert parse(_line()) == ("1", 100, "A", "G", "30")
    bad = ({"alt": "G,T"}, {"alt": "*"}, {"qual": "20"}, {"status": "LowQ"}, {"dp": "5"}, {"dp": "."})
    assert [parse(_line(**change)) for change in bad] == [None] * len(bad)


def test_the_sample_is_fixed_and_the_small_one_is_part_of_the_large_one():
    lines = ["#header\n", _line(1, alt="G,T"), *(_line(pos) for pos in range(2, 300))]
    large = sample(lines, 50)
    assert len({record[1] for record in large}) == 50 and large == sample(lines, 50)
    assert sample(lines, 10) == large[:10]
    assert len(sample(lines, 1000)) == 298


def test_the_file_is_read_by_the_pipeline_and_passes_qc(tmp_path):
    path = tmp_path / "speed.vcf"
    header = ["##fileformat=VCFv4.2\n", "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS\n"]
    write(path, header, [("10", 5, "A", "G", "30"), ("2", 9, "AT", "A", "30"), ("2", 3, "C", "T", "30")])
    passed, stats = qc_filter(parse_vcf(path).variants)
    assert [v.key for v in passed] == ["2:3:C:T", "2:9:AT:A", "10:5:A:G"]
    assert stats.n_failed == 0

import shutil
import subprocess
from pathlib import Path

import pytest

from bio.qc import fail_reasons, qc_filter
from bio.vcf import parse_vcf
from tests.helpers_vcf import HEADER_META, row, write_vcf

DECLARATIONS = [
    '##INFO=<ID=DP,Number=1,Type=Integer,Description="Depth">',
    '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
    '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Depth">',
]

DEMO_FILE = Path("data/sample/demo_grch38.vcf")
DEMO_TRUTH = Path("data/sample/demo_grch38.truth.tsv")

# One row per rule: (position, row kwargs, passes?)
CASES = [
    (100, {}, True),
    (200, {'flt': "LowQual"}, False),
    (300, {'qual': "20"}, False),
    (400, {'sample': "0/1:5"}, False),
    (500, {'qual': "."}, False),  # missing QUAL fails (same as bcftools)
    (600, {'flt': "."}, False),  # FILTER '.' is not PASS
    (700, {'fmt': "GT", 'sample': "0/1"}, False),  # no DP at all fails
    (800, {'alt': "G,T", 'sample': "1/2:20"}, True),  # multiallelic: both alts pass
    (900, {'qual': "30", 'sample': "0/1:10"}, True),  # thresholds are inclusive (>=)
    (1000, {'qual': "29.9"}, False),
]


@pytest.fixture()
def cases_file(tmp_path):
    return write_vcf(
        tmp_path / "qc.vcf", [row(pos=p, **kw) for p, kw, _ in CASES], [*HEADER_META, *DECLARATIONS]
    )


def test_default_rule_on_every_case(cases_file):
    parsed = parse_vcf(cases_file)
    passed, stats = qc_filter(parsed.variants)
    expected = {p for p, _, ok in CASES if ok}
    assert {v.pos for v in passed} == expected
    assert (
        stats.n_variants == 11 and stats.n_passed == 4 and stats.n_failed == 7
    )  # 800 splits into 2 variants


def test_fail_reasons_are_reported_per_check(cases_file):
    _, stats = qc_filter(parse_vcf(cases_file).variants)
    assert stats.fail_reasons == {
        "filter_not_pass": 2,
        "low_qual": 2,
        "missing_qual": 1,
        "low_dp": 1,
        "missing_dp": 1,
    }


def test_a_variant_failing_two_checks_counts_under_both(tmp_path):
    p = parse_vcf(write_vcf(tmp_path / "two.vcf", [row(flt="LowQual", qual="10")]))
    passed, stats = qc_filter(p.variants)
    assert passed == [] and stats.n_failed == 1
    assert stats.fail_reasons == {"filter_not_pass": 1, "low_qual": 1}


def test_user_can_change_or_switch_off_each_check(cases_file):
    v = parse_vcf(cases_file).variants
    assert len(qc_filter(v, pass_only=False, min_qual=None, min_dp=None)[0]) == len(v)
    assert {x.pos for x in qc_filter(v, pass_only=False, min_qual=None, min_dp=None)[0]} >= {
        200,
        300,
        400,
    }
    assert {x.pos for x in qc_filter(v, min_qual=15, min_dp=3)[0]} == {
        100,
        300,
        400,
        800,
        900,
        1000,
    }
    assert {x.pos for x in qc_filter(v, min_qual=100)[0]} == set()  # QUAL is 50 or less everywhere


def test_multiallelic_alleles_share_their_fate(tmp_path):
    p = parse_vcf(write_vcf(tmp_path / "m.vcf", [row(alt="G,T", qual="5")]))
    passed, stats = qc_filter(p.variants)
    assert passed == [] and stats.n_failed == 2


def test_empty_input():
    passed, stats = qc_filter([])
    assert passed == [] and stats.n_variants == stats.n_passed == stats.n_failed == 0


def test_fail_reasons_function(tmp_path):
    v = parse_vcf(write_vcf(tmp_path / "f.vcf", [row(qual="5", sample="0/1:2")])).variants[0]
    assert fail_reasons(v) == ["low_qual", "low_dp"]
    assert fail_reasons(v, min_qual=None, min_dp=None) == []


@pytest.mark.skipif(shutil.which("bcftools") is None, reason="bcftools not installed")
def test_passed_count_equals_bcftools(cases_file):
    """FR-03 'Done when': same count as `bcftools view` with the same filter."""
    out = subprocess.run(
        [
            "bcftools",
            "view",
            "-H",
            "-f",
            "PASS",
            "-i",
            "QUAL>=30 && FMT/DP[0]>=10",
            str(cases_file),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    bcftools_positions = {int(line.split("\t")[1]) for line in out.splitlines()}
    mine = {v.pos for v in qc_filter(parse_vcf(cases_file).variants)[0]}
    assert mine == bcftools_positions


@pytest.mark.skipif(shutil.which("bcftools") is None, reason="bcftools not installed")
def test_other_thresholds_also_match_bcftools(cases_file):
    for q, d in [(15, 3), (40, 10), (50, 20)]:
        out = subprocess.run(
            [
                "bcftools",
                "view",
                "-H",
                "-f",
                "PASS",
                "-i",
                f"QUAL>={q} && FMT/DP[0]>={d}",
                str(cases_file),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        expected = {int(line.split("\t")[1]) for line in out.splitlines()}
        assert {
            v.pos for v in qc_filter(parse_vcf(cases_file).variants, min_qual=q, min_dp=d)[0]
        } == expected


@pytest.mark.skipif(not DEMO_FILE.exists(), reason="run `make demo-vcf` first (T-08)")
def test_demo_file_has_90_passing_variants_as_the_truth_file_says():
    _, stats = qc_filter(parse_vcf(DEMO_FILE).variants)
    truth = [ln.split("\t")[-1] for ln in DEMO_TRUTH.read_text().splitlines()[1:]]
    assert stats.n_variants == 100 and stats.n_passed == truth.count("pass") == 90
    if shutil.which("bcftools"):
        n = subprocess.run(
            [
                "bcftools",
                "view",
                "-H",
                "-f",
                "PASS",
                "-i",
                "QUAL>=30 && FMT/DP[0]>=10",
                str(DEMO_FILE),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.count("\n")
        assert n == 90


@pytest.mark.parametrize("limits, passes", [
    ({}, False),  # the default limits still fail missing values
    ({"pass_only": False, "min_qual": 0, "min_dp": 0}, True),
    ({"pass_only": True, "min_qual": 0, "min_dp": 0}, False),
    ({"pass_only": False, "min_qual": 0}, False),
    ({"pass_only": False, "min_dp": 0}, False),
])
def test_a_limit_of_0_switches_the_check_off_for_missing_values(tmp_path, limits, passes):
    path = write_vcf(tmp_path / "x.vcf", [row(qual=".", flt=".", fmt="GT", sample="0/1")])
    assert bool(qc_filter(parse_vcf(path).variants, **limits)[0]) is passes

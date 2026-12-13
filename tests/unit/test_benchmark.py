"""T-26: benchmark VCF builder, on a small synthetic ClinVar file (no download)."""

import csv
from collections import Counter
from pathlib import Path

import pytest

from bio.benchmark import AF_BINS, COMMON_BIN, af_bin, allocate, build_benchmark
from bio.demo import CHROM_ORDER, GOOD_REVIEW
from bio.qc import qc_filter
from bio.vcf import parse_vcf
from tests.helpers_clinvar import info

EXPERT = "reviewed_by_expert_panel"
MULTI = "criteria_provided,_multiple_submitters,_no_conflicts"
SINGLE = "criteria_provided,_single_submitter"
SNV = "single_nucleotide_variant"
SIZES = {"n_pathogenic": 6, "n_matched": 30, "n_common": 10}


def make_source(path: Path, rare_benign: int = 80) -> Path:
    rows = []

    def add(n, sig, rev, af, gene=None, ref="A", alt="G", vc=SNV):
        for _ in range(n):
            i = len(rows)
            inf = info(sig, rev, vc, gene or f"G{i}", af)
            rows.append(f"{i % 22 + 1}\t{100_000 + i * 37}\t{1000 + i}\t{ref}\t{alt}\t.\t.\t{inf}")

    add(20, "Pathogenic", EXPERT, 0.00005)
    add(10, "Pathogenic", MULTI, 0.0005, ref="ACT", alt="A", vc="Deletion")
    add(20, "Pathogenic", EXPERT, 0.00005, gene="BRCA1")
    add(rare_benign, "Benign", MULTI, 0.00005)
    add(80, "Likely_benign", MULTI, 0.0005)
    add(80, "Benign/Likely_benign", EXPERT, 0.3)
    # must never be picked
    add(40, "Pathogenic", SINGLE, 0.00005, gene="BAD")
    add(40, "Pathogenic", EXPERT, None, gene="BAD")
    add(40, "Uncertain_significance", MULTI, 0.00005, gene="BAD")
    add(40, "Benign", SINGLE, 0.00005, gene="BAD")
    add(40, "Benign", MULTI, None, gene="BAD")
    path.write_text("##fileformat=VCFv4.1\n" + "\n".join(rows) + "\n")
    return path


def build(tmp_path, seed=42, name="a"):
    vcf, truth = tmp_path / f"{name}.vcf", tmp_path / f"{name}.tsv"
    build_benchmark(make_source(tmp_path / "clinvar.vcf"), vcf, truth, seed, **SIZES)
    return vcf, truth


def read_truth(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def test_counts_labels_and_review_status(tmp_path):
    rows = read_truth(build(tmp_path)[1])
    assert Counter(r["group"] for r in rows) == {
        "pathogenic": 6,
        "matched_benign": 30,
        "common_benign": 10,
    }
    assert Counter(r["label"] for r in rows) == {"pathogenic": 6, "benign": 40}
    for r in rows:
        assert (r["label"] == "pathogenic") == (r["clnsig"] == "Pathogenic")
        assert r["review_status"] in GOOD_REVIEW
        assert r["gene"] != "BAD"
        assert r["af_bin"] == af_bin(float(r["af"]))


def test_pathogenic_genes_are_distinct(tmp_path):
    genes = [r["gene"] for r in read_truth(build(tmp_path)[1]) if r["label"] == "pathogenic"]
    assert len(set(genes)) == len(genes) == 6


@pytest.mark.parametrize("seed", range(5))
def test_matched_benign_has_the_pathogenic_af_shares(tmp_path, seed):
    rows = read_truth(build(tmp_path, seed)[1])
    bins = {
        g: Counter(r["af_bin"] for r in rows if r["group"] == g)
        for g in ("pathogenic", "matched_benign", "common_benign")
    }
    # 30 matched for 6 pathogenic: exactly 5 per pathogenic variant in every bin
    assert bins["matched_benign"] == {b: 5 * n for b, n in bins["pathogenic"].items()}
    assert bins["common_benign"] == {COMMON_BIN: 10}


def test_same_seed_same_bytes_and_other_seed_differs(tmp_path):
    a, b, c = build(tmp_path, 1, "a"), build(tmp_path, 1, "b"), build(tmp_path, 2, "c")
    assert [p.read_bytes() for p in a] == [p.read_bytes() for p in b]
    assert a[1].read_bytes() != c[1].read_bytes()


def check_vcf_matches_truth(vcf, truth):
    parsed = parse_vcf(vcf)
    passed, stats = qc_filter(parsed.variants)
    assert stats.n_failed == 0
    assert all(v.carries_alt for v in passed)
    keys = [v.key for v in passed]
    assert keys == [r["key"] for r in read_truth(truth)]
    assert len(set(keys)) == len(keys)
    order = [(CHROM_ORDER[v.chrom], v.pos) for v in passed]
    assert order == sorted(order)


def test_vcf_is_sorted_passes_qc_and_matches_truth(tmp_path):
    check_vcf_matches_truth(*build(tmp_path))


def test_short_af_bin_is_an_error(tmp_path):
    src = make_source(tmp_path / "clinvar.vcf", rare_benign=2)
    with pytest.raises(ValueError, match="benign variants in AF bin"):
        build_benchmark(src, tmp_path / "x.vcf", tmp_path / "x.tsv", **SIZES)


def test_af_bin_edges():
    assert [af_bin(a) for a in (0, 1e-5, 1e-4, 1e-3, 1e-2, 5e-2)] == list(AF_BINS)


def test_allocate_sums_to_total():
    assert allocate({"a": 1, "b": 1, "c": 1}, 10) == {"a": 4, "b": 3, "c": 3}


def test_committed_benchmark_is_valid():
    """Guards the checked-in files against a hand edit or a partial regeneration."""
    base = Path(__file__).parents[2] / "data/benchmark/benchmark_grch38"
    vcf, truth = base.with_suffix(".vcf"), base.with_suffix(".truth.tsv")
    check_vcf_matches_truth(vcf, truth)
    rows = read_truth(truth)
    assert Counter(r["label"] for r in rows) == {"pathogenic": 30, "benign": 1000}
    assert len({r["gene"] for r in rows if r["label"] == "pathogenic"}) == 30

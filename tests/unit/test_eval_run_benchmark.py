import sys

import pytest

from evaluation import run_benchmark
from evaluation.benchmark_io import load_rows, read_annotations, read_truth
from evaluation.rankings import rank
from tests.helpers_vcf import row, write_vcf

TRUTH = (
    "key\tlabel\tgene\treview_status\taf\taf_bin\tgroup\tclnsig\tclinvar_variation_id\n"
    "1:100:A:G\tpathogenic\tG1\treviewed_by_expert_panel\t1e-5\tx\tpathogenic\tPathogenic\t1\n"
    "1:200:A:G\tbenign\tG2\treviewed_by_expert_panel\t1e-3\tx\tmatched_benign\tBenign\t2\n"
    "1:300:A:G\tbenign\tG3\treviewed_by_expert_panel\t0.2\tx\tcommon_benign\tBenign\t3\n"
)
# 1:300 is missing on purpose: not every variant is found in MyVariant.
SNAPSHOT = (
    "# fake snapshot\n"
    "key\tgene\tconsequence\thgvs\tgnomad_af\tsift\tpolyphen\tcadd\n"
    "1:100:A:G\tG1\tstop_gained\t\t1e-05\t\t\t35.5\n"
    "1:200:A:G\tG2\tmissense_variant\t\t0.001\t0.2\t0.1\t\n"
)


@pytest.fixture
def files(tmp_path):
    vcf = write_vcf(tmp_path / "b.vcf", [row(pos=100), row(pos=200), row(pos=300)])
    (tmp_path / "truth.tsv").write_text(TRUTH, encoding="utf-8")
    (tmp_path / "ann.tsv").write_text(SNAPSHOT, encoding="utf-8")
    return vcf, tmp_path / "truth.tsv", tmp_path / "ann.tsv"


def test_load_rows_joins_vcf_truth_and_snapshot(files):
    vcf, truth, ann = files
    rows = {r["key"]: r for r in load_rows(vcf, read_truth(truth), read_annotations(ann))}
    assert rows["1:100:A:G"]["cadd"] == 35.5 and rows["1:100:A:G"]["gnomad_af"] == 1e-5
    assert rows["1:100:A:G"]["clinvar_sig"] == "Pathogenic"
    assert rows["1:200:A:G"]["cadd"] is None and rows["1:200:A:G"]["hgvs"] is None
    assert rows["1:300:A:G"]["consequence"] is None  # not in the snapshot


def test_vcf_variant_missing_from_truth_is_an_error(files, tmp_path):
    _, truth, ann = files
    vcf = write_vcf(tmp_path / "extra.vcf", [row(pos=999)])
    with pytest.raises(ValueError, match="not in the truth file"):
        load_rows(vcf, read_truth(truth), read_annotations(ann))


def test_truth_key_missing_from_vcf_is_an_error(files, tmp_path):
    _, truth, ann = files
    vcf = write_vcf(tmp_path / "short.vcf", [row(pos=200), row(pos=300)])  # pathogenic gone
    with pytest.raises(ValueError, match="1 truth keys are not in the VCF, e.g. 1:100:A:G"):
        load_rows(vcf, read_truth(truth), read_annotations(ann))


def test_duplicate_key_is_an_error(tmp_path):
    path = tmp_path / "dup.tsv"
    path.write_text(SNAPSHOT + SNAPSHOT.splitlines()[-1] + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate key 1:200:A:G"):
        read_annotations(path)


def _af_rows(afs):
    return [
        {
            "key": f"1:{i + 1}:A:G",
            "chrom": "1",
            "pos": i + 1,
            "ref": "A",
            "alt": "G",
            "gnomad_af": af,
        }
        for i, af in enumerate(afs)
    ]


def test_tie_across_the_cut_is_reported():
    # 18 distinct rare values, then 6 rows tied at 0.01 at ranks 19-24, then a common one.
    rows = _af_rows([i * 1e-5 for i in range(18)] + [0.01] * 6 + [0.5])
    ranked = rank(rows, "af_only")
    positives = {"1:19:A:G", "1:24:A:G"}  # both in the tie group, one inside the top 20
    assert run_benchmark.tie_at_cut(ranked, "af_only", 20, positives) == (2, 6, 2)


def test_tie_inside_the_cut_or_short_ranking_is_not_reported():
    ranked = rank(_af_rows([0.01] * 5 + [0.5] * 20), "af_only")
    assert run_benchmark.tie_at_cut(ranked, "af_only", 5, set()) is None
    assert run_benchmark.tie_at_cut(ranked, "af_only", 30, set()) is None


def test_main_writes_results_table(files, tmp_path, monkeypatch):
    vcf, truth, ann = files
    out = tmp_path / "results.md"
    argv = ["run", "--vcf", str(vcf), "--truth", str(truth), "--annotations", str(ann)]
    monkeypatch.setattr(sys, "argv", [*argv, "--out", str(out)])
    run_benchmark.main()

    text = out.read_text()
    assert "Research use only" in text
    assert "| mode | recall@20 | recall@30 | precision@20 |" in text
    # One positive among three variants: every mode finds it in the top 20.
    for mode in ("clinvar_on", "clinvar_off", "af_only", "cadd_only"):
        assert f"| {mode} | 1.000 | 1.000 | 0.050 |" in text
    assert "`clinvar_on` is optimistic" in text
    assert "CADD 1, consequence 2 of 3" in text
    assert "| clinvar_off | none | none |" in text  # fewer rows than the cut: no tie

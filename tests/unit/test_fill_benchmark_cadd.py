"""The CADD fill script with a fake VEP: only empty cadd cells may change."""

from scripts.fill_benchmark_cadd import TRIES, fetch_cadd, fill, missing_keys

SNAPSHOT = (
    "# old snapshot\n"
    "key\tgene\tconsequence\thgvs\tgnomad_af\tsift\tpolyphen\tcadd\n"
    "1:100:A:G\tG1\tstop_gained\t\t1e-05\t\t\t35.5\n"
    "1:200:A:G\tG2\tintron_variant\t\t\t\t\t\n"
    "1:300:AT:A\t\t\t\t\t\t\t\n"
)


def _hit(cadd):
    return {"transcript_consequences": [{"gene_symbol": "X", "cadd_phred": cadd}]}


def test_only_empty_cadd_cells_are_filled():
    assert missing_keys(SNAPSHOT) == ["1:200:A:G", "1:300:AT:A"]
    text = fill(SNAPSHOT, {"1:100:A:G": 1.0, "1:200:A:G": 7.2}, "2026-01-01")
    lines = text.splitlines()
    assert lines[1] == "# 1 empty cadd cells filled from Ensembl VEP (GRCh38), fetched 2026-01-01."
    assert lines[3] == SNAPSHOT.splitlines()[2]  # had a value: kept
    assert lines[4] == "1:200:A:G\tG2\tintron_variant\t\t\t\t\t7.2"
    assert missing_keys(text) == ["1:300:AT:A"]


def test_nothing_new_leaves_the_file_as_it_was():
    assert fill(SNAPSHOT, {}, "2026-01-01") == SNAPSHOT


def test_a_timeout_is_tried_again():
    calls = []

    def flaky(regions, build):
        calls.append(build)
        if len(calls) == 1:
            raise TimeoutError
        return {"1 200 . A G . . .": _hit(7.2), "1 300 . AT A . . .": _hit(None)}

    assert fetch_cadd(["1:200:A:G", "1:300:AT:A"], flaky, pause=0) == {"1:200:A:G": 7.2}
    assert calls == ["GRCh38"] * 2


def test_a_batch_that_keeps_failing_is_left_out():
    calls = []

    def down(regions, build):
        calls.append(len(regions))
        if "1 1 . A G . . ." in regions:
            raise TimeoutError
        return {region: _hit(3.0) for region in regions}

    found = fetch_cadd([f"1:{pos}:A:G" for pos in range(1, 23)], down, pause=0)
    assert found == {"1:21:A:G": 3.0, "1:22:A:G": 3.0}
    assert calls == [20] * TRIES + [2]

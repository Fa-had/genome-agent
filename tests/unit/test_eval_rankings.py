import pytest

from evaluation.rankings import MODES, primary_key, rank


def _row(name, chrom, pos, consequence, af, clinvar, cadd):
    return {
        "name": name,
        "chrom": chrom,
        "pos": pos,
        "ref": "A",
        "alt": "G",
        "qual": 50,
        "consequence": consequence,
        "gnomad_af": af,
        "clinvar_sig": clinvar,
        "cadd": cadd,
    }


# Scores (consequence + rarity + clinvar + cadd), ClinVar on / off:
# a 3+2-5+2 = 2 / 7, b 0+3+5+0 = 8 / 3, c 3-3+0+2 = 2 / 2, d 5+3+0+0 = 8 / 8
ROWS = [
    _row("a", "1", 100, "missense_variant", 5e-4, "Benign", 25.0),
    _row("b", "1", 200, "synonymous_variant", 5e-5, "Pathogenic", 10.0),
    _row("c", "2", 50, "missense_variant", 0.2, None, 30.0),
    _row("d", "1", 300, "stop_gained", None, None, None),
]


def _names(mode, rows=ROWS):
    return [row["name"] for row in rank(rows, mode)]


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("clinvar_on", ["b", "d", "a", "c"]),  # b/d tie on 8, a/c on 2: broken by position
        ("clinvar_off", ["d", "a", "b", "c"]),
        ("af_only", ["d", "b", "a", "c"]),  # missing AF counts as rarest
        ("cadd_only", ["c", "a", "b", "d"]),  # missing CADD goes last
    ],
)
def test_each_mode_orders_rows(mode, expected):
    assert _names(mode) == expected


@pytest.mark.parametrize("mode", MODES)
def test_input_order_does_not_change_ranking(mode):
    assert _names(mode, list(reversed(ROWS))) == _names(mode)


def test_baseline_ties_use_position():
    rows = [
        _row("late", "1", 900, None, 1e-3, None, 22.0),
        _row("early", "1", 5, None, 1e-3, None, 22.0),
    ]
    assert _names("af_only", rows) == ["early", "late"]
    assert _names("cadd_only", rows) == ["early", "late"]


def test_clinvar_off_leaves_input_rows_unchanged():
    rank(ROWS, "clinvar_off")
    assert ROWS[1]["clinvar_sig"] == "Pathogenic"


def test_unknown_mode_is_rejected():
    with pytest.raises(ValueError, match="unknown mode"):
        rank(ROWS, "random")
    with pytest.raises(ValueError, match="unknown mode"):
        primary_key(ROWS[0], "random")


@pytest.mark.parametrize("mode", MODES)
def test_ranking_follows_primary_key(mode):
    keys = [primary_key(row, mode) for row in rank(ROWS, mode)]
    assert keys == sorted(keys)

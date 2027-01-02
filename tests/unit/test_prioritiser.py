"""Research priority score (T-16, FR-05). All variants here are synthetic."""

import random

import pytest

from bio.prioritiser import normalize_clnsig, rank_variants, score_variant

TWO_STARS = "criteria_provided,_multiple_submitters,_no_conflicts"
ONE_STAR = "criteria_provided,_single_submitter"


def variant(pos=100, **values):
    return {"chrom": "1", "pos": pos, "ref": "A", "alt": "G", "qual": 50, **values}


def points(factor, **values):
    return score_variant(variant(**values)).breakdown[factor]


@pytest.mark.parametrize(
    "raw, bucket",
    [
        ("Pathogenic/Likely_pathogenic", "pathogenic"),
        ("Benign/Likely_benign", "benign"),
        ("Conflicting_classifications_of_pathogenicity", "conflicting"),
        ("Pathogenic", "pathogenic"),
        ("Pathogenic|drug_response", "pathogenic"),
        ("Likely pathogenic", "likely_pathogenic"),
        ("Likely_pathogenic/Likely_risk_allele", "likely_pathogenic"),
        ("Likely_pathogenic,_low_penetrance", "likely_pathogenic"),
        ("Likely_benign", "likely_benign"),
        ("Uncertain_significance", "vus"),
        ("drug_response", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_clnsig(raw, bucket):
    assert normalize_clnsig(raw) == bucket


@pytest.mark.parametrize(
    "consequence, expected",
    [
        ("stop_gained", 5),
        ("frameshift_variant", 5),
        ("splice_acceptor_variant", 5),
        ("splice_donor_variant", 5),
        ("start_lost", 4),
        ("missense_variant", 3),
        ("inframe_deletion", 2),
        ("inframe_insertion", 2),
        ("splice_region_variant", 2),
        ("synonymous_variant", 0),
        ("intron_variant", 0),
        (None, 0),
        ("intron_variant&splice_acceptor_variant", 5),
        ("disruptive_inframe_deletion&splice_region_variant", 2),
        ("conservative_inframe_insertion", 2),
    ],
)
def test_consequence_points(consequence, expected):
    assert points("consequence", consequence=consequence) == expected


@pytest.mark.parametrize(
    "af, qual, expected",
    [
        (0.0, 50, 3),
        (0.00009, 50, 3),
        (0.0001, 50, 2),
        (0.001, 50, 1),
        (0.01, 50, -3),
        (0.5, 50, -3),
        (None, 30, 3),
        (None, 29.9, 0),
        (None, None, 0),
    ],
)
def test_rarity_points(af, qual, expected):
    assert points("rarity", gnomad_af=af, qual=qual) == expected


@pytest.mark.parametrize(
    "label, expected",
    [
        ("Pathogenic", 5),
        ("Likely_pathogenic", 4),
        ("Uncertain_significance", 1),
        ("Conflicting_classifications_of_pathogenicity", 1),
        ("Likely_benign", -3),
        ("Benign", -5),
        ("risk_factor", 0),
        (None, 0),
    ],
)
def test_clinvar_points(label, expected):
    assert points("clinvar", clinvar_sig=label) == expected


@pytest.mark.parametrize(
    "tool, value, expected",
    [
        ("cadd", 20, 2),
        ("cadd", 19.9, 0),
        ("cadd", None, 0),
        ("sift", 0.0, 1),
        ("sift", 0.049, 1),
        ("sift", 0.05, 0),
        ("sift", None, 0),
        ("polyphen", 0.453, 1),
        ("polyphen", 0.452, 0),
        ("polyphen", None, 0),
    ],
)
def test_prediction_points(tool, value, expected):
    assert points(tool, **{tool: value}) == expected


@pytest.mark.parametrize(
    "values, flags",
    [
        ({"clinvar_sig": "Pathogenic", "clinvar_review": TWO_STARS}, []),
        ({"clinvar_sig": "Uncertain_significance", "clinvar_review": TWO_STARS}, ["vus"]),
        (
            {
                "clinvar_sig": "Conflicting_classifications_of_pathogenicity",
                "clinvar_review": "criteria_provided,_conflicting_classifications",
            },
            ["conflicting_clinvar", "low_review_stars"],
        ),
        ({"clinvar_sig": "Pathogenic", "clinvar_review": ONE_STAR}, ["low_review_stars"]),
        ({"clinvar_sig": "Pathogenic", "clinvar_review": None}, ["low_review_stars"]),
        ({}, []),  # not in ClinVar: nothing to say about its review status
        ({"gnomad_af": None}, ["missing_gnomad"]),
        ({"gnomad_af": None, "gnomad_checked": False}, ["gnomad_not_checked"]),
    ],
)
def test_uncertainty_flags(values, flags):
    assert score_variant(variant(**{"gnomad_af": 0.00001, **values})).flags == flags


def test_score_is_the_sum_of_its_breakdown():
    result = score_variant(
        variant(
            consequence="missense_variant",
            gnomad_af=0.00001,
            clinvar_sig="Pathogenic",
            clinvar_review=TWO_STARS,
            cadd=28.1,
            sift=0.01,
            polyphen=0.99,
        )
    )
    assert result.breakdown == {
        "consequence": 3,
        "rarity": 3,
        "clinvar": 5,
        "cadd": 2,
        "sift": 1,
        "polyphen": 1,
    }
    assert result.score == sum(result.breakdown.values()) == 15


def test_variant_without_annotation_is_scored():
    result = score_variant(variant(qual=None))
    assert (result.score, result.flags) == (0, ["missing_gnomad"])


def test_ties_break_by_chrom_pos_ref_alt():
    keys = [("1", 5, "A", "G"), ("1", 9, "A", "C"), ("1", 9, "A", "T"), ("1", 9, "C", "A"), ("2", 1, "A", "G")]
    rows = [dict(zip(("chrom", "pos", "ref", "alt"), key, strict=True)) for key in reversed(keys)]
    assert [tuple(row.values()) for row, _ in rank_variants(rows)] == keys


def test_spiked_pathogenic_variant_is_in_the_top_20_in_any_input_order():
    """100 background variants, 30 of them rare and damaging-looking, plus one known pathogenic."""
    background = [
        variant(pos, consequence="missense_variant", gnomad_af=0.0005, cadd=22, sift=0.01)
        if pos <= 30
        else variant(pos, consequence="synonymous_variant", gnomad_af=0.2, clinvar_sig="Benign")
        for pos in range(1, 101)
    ]
    spiked = variant(
        999,
        consequence="missense_variant",
        gnomad_af=0.00001,
        clinvar_sig="Pathogenic",
        clinvar_review=TWO_STARS,
        cadd=27,
    )
    rows = [*background, spiked]
    expected = rank_variants(rows)
    assert spiked in [row for row, _ in expected[:20]]
    for seed in range(5):
        random.Random(seed).shuffle(rows)
        assert rank_variants(rows) == expected


@pytest.mark.parametrize("checked, points", [(False, 0), (None, 3)])  # None: a source answered
def test_no_rarity_points_when_gnomad_was_never_checked(checked, points):
    result = score_variant(variant(gnomad_af=None, qual=50, gnomad_checked=checked))
    assert result.breakdown["rarity"] == points

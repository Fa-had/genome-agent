"""Research priority score (T-16, FR-05): fixed rules, no model, no database, no LLM.

The score only orders variants for reading. It is not a clinical classification.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

# SRS v1.1 §4.4 starting point - tune in week 7
WEIGHTS: dict[str, Any] = {
    "consequence": {
        "stop_gained": 5,
        "frameshift_variant": 5,
        "splice_acceptor_variant": 5,
        "splice_donor_variant": 5,
        "start_lost": 4,
        "missense_variant": 3,
        "inframe_deletion": 2,
        "inframe_insertion": 2,
        "splice_region_variant": 2,
        "synonymous_variant": 0,
    },
    "rarity": {
        "af_below": ((1e-4, 3), (1e-3, 2), (1e-2, 1)),  # first match wins
        "common": -3,
        "not_in_gnomad": 3,  # only when QUAL >= min_qual: do not boost low-quality novel calls
        "min_qual": 30,
    },
    "clinvar": {
        "pathogenic": 5,
        "likely_pathogenic": 4,
        "vus": 1,
        "conflicting": 1,
        "likely_benign": -3,
        "benign": -5,
    },
    "cadd": {"min": 20, "points": 2},
    "sift": 1,
    "polyphen": 1,
}

# Not in the SRS: it scores SIFT/PolyPhen labels, but annotations store numbers.
# These are the dbNSFP label cutoffs (PolyPhen-2 HDIV, "possibly damaging" and above).
SIFT_DELETERIOUS_BELOW = 0.05
POLYPHEN_DAMAGING_FROM = 0.453

# Not in the SRS: 0 or 1 ClinVar star counts as a low review status.
LOW_REVIEW_MAX_STARS = 1
REVIEW_STARS = {
    "practice_guideline": 4,
    "reviewed_by_expert_panel": 3,
    "criteria_provided,_multiple_submitters,_no_conflicts": 2,
    "criteria_provided,_multiple_submitters": 2,
    "criteria_provided,_conflicting_classifications": 1,
    "criteria_provided,_conflicting_interpretations": 1,
    "criteria_provided,_single_submitter": 1,
}


@dataclass(frozen=True)
class Priority:
    score: int  # research priority score, always the sum of breakdown
    breakdown: dict[str, int]
    flags: list[str]


def _normalise(text: str) -> str:
    return text.strip().lower().replace(" ", "_")


def normalize_clnsig(raw: str | None) -> str | None:
    """Map a ClinVar CLNSIG value (e.g. 'Pathogenic/Likely_pathogenic') to one bucket."""
    if not raw:
        return None
    value = _normalise(raw)
    if "conflicting" in value:
        return "conflicting"
    terms = {term.strip("_") for term in re.split(r"[/|,;]", value)}
    # A combined label takes its stronger term, as in the SRS examples.
    if not terms & {"benign", "likely_benign"}:
        for bucket in ("pathogenic", "likely_pathogenic"):
            if bucket in terms:
                return bucket
    for bucket in ("benign", "likely_benign"):
        if bucket in terms:
            return bucket
    if "uncertain" in value:
        return "vus"
    return None  # drug_response, risk_factor, etc.


def _consequence_points(consequence: str | None) -> int:
    """Best-scoring term: SnpEff joins several with '&' and prefixes some in-frame indels."""
    terms = (
        re.sub(r"^(conservative|disruptive)_(?=inframe_)", "", term.strip())
        for term in (consequence or "").split("&")
    )
    return max(WEIGHTS["consequence"].get(term, 0) for term in terms)


def _rarity_points(af: float | None, qual: float | None, checked: bool) -> int:
    rule = WEIGHTS["rarity"]
    if af is None:
        if not checked:
            return 0  # nobody could look it up, so we do not know that it is rare
        return rule["not_in_gnomad"] if (qual or 0) >= rule["min_qual"] else 0
    return next((points for limit, points in rule["af_below"] if af < limit), rule["common"])


def score_variant(row: Mapping[str, Any]) -> Priority:
    """Score one variants + annotations row. Missing annotation values are None or absent."""
    af, cadd = row.get("gnomad_af"), row.get("cadd")
    sift, polyphen = row.get("sift"), row.get("polyphen")
    clinvar = normalize_clnsig(row.get("clinvar_sig"))
    checked = row.get("gnomad_checked") is not False  # absent: a source answered
    breakdown = {
        "consequence": _consequence_points(row.get("consequence")),
        "rarity": _rarity_points(af, row.get("qual"), checked),
        "clinvar": WEIGHTS["clinvar"].get(clinvar, 0),
        "cadd": WEIGHTS["cadd"]["points"]
        if cadd is not None and cadd >= WEIGHTS["cadd"]["min"]
        else 0,
        "sift": WEIGHTS["sift"] if sift is not None and sift < SIFT_DELETERIOUS_BELOW else 0,
        "polyphen": WEIGHTS["polyphen"]
        if polyphen is not None and polyphen >= POLYPHEN_DAMAGING_FROM
        else 0,
    }

    flags = []
    if clinvar == "vus":
        flags.append("vus")
    if clinvar == "conflicting":
        flags.append("conflicting_clinvar")
    if row.get("clinvar_sig"):
        stars = REVIEW_STARS.get(_normalise(row.get("clinvar_review") or ""), 0)
        if stars <= LOW_REVIEW_MAX_STARS:
            flags.append("low_review_stars")
    if af is None:
        flags.append("missing_gnomad" if checked else "gnomad_not_checked")
    return Priority(sum(breakdown.values()), breakdown, flags)


def tie_break_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    """Order for equal scores: chrom, pos, ref, alt, so input order never matters."""
    return tuple(row[field] for field in ("chrom", "pos", "ref", "alt"))


def rank_variants(
    rows: Iterable[Mapping[str, Any]],
) -> list[tuple[Mapping[str, Any], Priority]]:
    """Highest score first; ties break by tie_break_key."""
    scored = [(row, score_variant(row)) for row in rows]
    return sorted(scored, key=lambda item: (-item[1].score, *tie_break_key(item[0])))

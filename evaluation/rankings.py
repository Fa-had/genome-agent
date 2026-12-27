"""Rankings the harness compares: the research priority score with ClinVar on and off,
and two single-signal baselines (AF-only, CADD-only).

Every mode breaks ties with bio.prioritiser.tie_break_key, so results never depend on
input order.
"""

import math
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from bio.prioritiser import rank_variants, score_variant, tie_break_key

Row = Mapping[str, Any]

MODES = ("clinvar_on", "clinvar_off", "af_only", "cadd_only")


def _by_score(rows: Iterable[Row]) -> list[Row]:
    return [row for row, _ in rank_variants(rows)]


def _without_clinvar(rows: Iterable[Row]) -> list[Row]:
    # Hide only the ClinVar signal; the benchmark labels come from ClinVar, so this is the
    # mode that shows what the score does without seeing the answer.
    return _by_score({**row, "clinvar_sig": None} for row in rows)


def _af_key(row: Row) -> float:
    # Rarer first. No gnomAD AF counts as rarest (ties with a real AF of 0.0). Simpler than
    # the score, which gives "not in gnomAD" points only when QUAL >= 30.
    af = row.get("gnomad_af")
    return 0.0 if af is None else af


def _cadd_key(row: Row) -> float:
    # Higher CADD first. No CADD ranks last.
    cadd = row.get("cadd")
    return math.inf if cadd is None else -cadd


def _by_key(key: Callable[[Row], float]) -> Callable[[Iterable[Row]], list[Row]]:
    def rank(rows: Iterable[Row]) -> list[Row]:
        return sorted(rows, key=lambda row: (key(row), *tie_break_key(row)))

    return rank


_RANKERS: dict[str, Callable[[Iterable[Row]], list[Row]]] = {
    "clinvar_on": _by_score,
    "clinvar_off": _without_clinvar,
    "af_only": _by_key(_af_key),
    "cadd_only": _by_key(_cadd_key),
}


_PRIMARY: dict[str, Callable[[Row], float]] = {
    "clinvar_on": lambda row: -score_variant(row).score,
    "clinvar_off": lambda row: -score_variant({**row, "clinvar_sig": None}).score,
    "af_only": _af_key,
    "cadd_only": _cadd_key,
}


def _check(mode: str) -> None:
    if mode not in _RANKERS:
        raise ValueError(f"unknown mode {mode!r}; expected one of {MODES}")


def rank(rows: Iterable[Row], mode: str) -> list[Row]:
    """Rows in ranked order (best first) for one of MODES."""
    _check(mode)
    return _RANKERS[mode](rows)


def primary_key(row: Row, mode: str) -> float:
    """The value a mode ranks by, lower first, before the tie-break. Equal values are ties."""
    _check(mode)
    return _PRIMARY[mode](row)

"""QC filter (FR-03): FILTER=PASS, QUAL >= 30, DP >= 10 (the user can change them).

Matches `bcftools view -f PASS -i 'QUAL>=30 && FMT/DP[0]>=10'`:
a missing FILTER ('.'), QUAL or DP counts as failing when that check is on.
A limit of 0 (or None) switches that check off, so a missing QUAL or DP passes, too.
DP is the first sample's FORMAT/DP, else INFO/DP. (If a file only has INFO/DP, compare with
`-i 'QUAL>=30 && INFO/DP>=10'`.) A multiallelic record shares QUAL, FILTER and DP, so all its
split variants pass or fail together.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field

from bio.vcf import Variant


@dataclass
class QcStats:
    n_variants: int = 0
    n_passed: int = 0
    n_failed: int = 0
    # a variant failing two checks is counted under both reasons
    fail_reasons: dict[str, int] = field(default_factory=dict)


def fail_reasons(
    v: Variant, pass_only: bool = True, min_qual: float | None = 30, min_dp: int | None = 10
) -> list[str]:
    reasons = []
    if pass_only and v.filter != "PASS":
        reasons.append("filter_not_pass")
    if min_qual and (v.qual is None or v.qual < min_qual):
        reasons.append("low_qual" if v.qual is not None else "missing_qual")
    if min_dp and (v.dp is None or v.dp < min_dp):
        reasons.append("low_dp" if v.dp is not None else "missing_dp")
    return reasons


def qc_filter(
    variants: Iterable[Variant],
    pass_only: bool = True,
    min_qual: float | None = 30,
    min_dp: int | None = 10,
) -> tuple[list[Variant], QcStats]:
    """Return (variants that passed, stats). 0 or None switches a numeric check off."""
    passed: list[Variant] = []
    stats = QcStats()
    reasons_count: dict[str, int] = {}
    for v in variants:
        stats.n_variants += 1
        why = fail_reasons(v, pass_only, min_qual, min_dp)
        if why:
            stats.n_failed += 1
            for r in why:
                reasons_count[r] = reasons_count.get(r, 0) + 1
        else:
            passed.append(v)
    stats.n_passed = len(passed)
    stats.fail_reasons = reasons_count
    return passed, stats

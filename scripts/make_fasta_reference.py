"""Make tests/fixtures/fasta_reference.json: the Biopython reference run for FR-14 (T-33).

Uses Biopython only, never bio.fasta, and reads the differences from the two printed rows of the
alignment. bio.fasta reads them from the coordinates, so a mistake there does not repeat here.
The sequences are synthetic (fixed seed). Run: python scripts/make_fasta_reference.py
"""

import json
import random
from itertools import groupby
from pathlib import Path

import Bio
from Bio.Align import PairwiseAligner

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "fasta_reference.json"


def mutate(rng: random.Random, seq: str, substitutions: int, gaps: int) -> str:
    bases = list(seq)
    for i in rng.sample(range(len(bases)), substitutions):
        bases[i] = rng.choice("ACGT".replace(bases[i], ""))
    for _ in range(gaps):
        i, n = rng.randrange(len(bases) - 20), rng.randint(1, 15)
        if rng.random() < 0.5:
            del bases[i : i + n]
        else:
            bases[i:i] = rng.choices("ACGT", k=n)
    return "".join(bases)


def make_pairs() -> dict[str, tuple[str, str]]:
    rng = random.Random(33)
    short, long = ("".join(rng.choices("ACGT", k=n)) for n in (300, 3000))
    repeat = "CAG" * 20
    return {
        "identical": (short, short),
        "short_mutated": (short, mutate(rng, short, 6, 3)),
        "long_mutated": (long, mutate(rng, long, 60, 12)),
        "repeat_expansion": (short[:50] + repeat + short[50:], short[:50] + repeat * 2 + short[50:]),
        "one_base_run": ("ACGTTTTTGCA", "ACGTTTTGCA"),
        "unrelated": (short[:120], "".join(rng.choices("ACGT", k=90))),
        "ends_missing": (short, short[15:-20]),
        "unclear_bases": ("ACGTNNRYACGT", "ACGTNARCACGT"),
    }


def reference(a: str, b: str) -> dict:
    aligner = PairwiseAligner(
        mode="global", match_score=2, mismatch_score=-1, open_gap_score=-4, extend_gap_score=-1
    )
    best = aligner.align(a, b)[0]
    row_a, row_b = best[0], best[1]

    def kind(column: tuple[str, str]) -> str:
        x, y = column
        return "insertion" if x == "-" else "deletion" if y == "-" else "same" if x == y else "sub"

    differences, pos = [], 0
    for what, group in groupby(zip(row_a, row_b, strict=True), key=kind):
        columns = list(group)
        in_a = "".join(x for x, _ in columns).replace("-", "")
        in_b = "".join(y for _, y in columns).replace("-", "")
        if what == "insertion":
            differences.append(["insertion", pos, pos, "", in_b])
        elif what == "deletion":
            differences.append(["deletion", pos + 1, pos + len(in_a), in_a, ""])
        elif what == "sub":
            for i, (x, y) in enumerate(columns, start=pos + 1):
                differences.append(["substitution", i, i, x, y])
        pos += len(in_a)
    counts = best.counts()
    return {
        "a": a,
        "b": b,
        "identity_percent": 100 * counts.identities / len(row_a),
        "matches": counts.identities,
        "substitutions": counts.mismatches,
        "aligned_a": row_a,
        "aligned_b": row_b,
        "differences": differences,
    }


if __name__ == "__main__":
    cases = {name: reference(*pair) for name, pair in make_pairs().items()}
    data = {"biopython": Bio.__version__, "cases": cases}
    OUT.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(cases)} cases, Biopython {Bio.__version__}: {OUT}")

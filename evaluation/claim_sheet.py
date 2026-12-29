"""T-34: the 50-claim sheet that two people fill in, and the score of the filled sheets.

  uv run --with openpyxl python -m evaluation.claim_sheet make --out my-work/t34-claim-check \
    --database-url postgresql://... [--database-url postgresql://...]
  uv run --with openpyxl python -m evaluation.claim_sheet score person_1.xlsx person_2.xlsx

Read-only on the databases, no AI. The sample is random with a fixed seed. claim_sample.tsv says
which claims were drawn; the sheets do not say what the verifier or the AI thought.
"""

import argparse
import csv
import random
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from agents.citation_verifier import verify_evidence
from agents.pipeline import _evidence, _load_sources
from agents.state import Claim
from evaluation.saved_claims import ReadOnlyStore

SAMPLE_SIZE = 50
SEED = 34
MARKS = ("supported", "partial", "no")
COLUMNS = ("No", "Claim", "Gene / variant", "Source", "Evidence", "Your mark", "Comment")
HELP = (
    (
        "Read the claim, then the evidence next to it. Choose one mark. Do not discuss the claims "
        "with the other person before both sheets are full."
    ),
    "supported = the evidence says everything in the claim.",
    "partial = the evidence says a part of it, or the claim is stronger than the evidence.",
    "no = the evidence does not say it, or says the opposite.",
    "Use only the evidence in the sheet, not your own knowledge. Research use only.",
)
SHOWN = """
SELECT j.id AS job_id, c.sentence, c.source_ids,
       concat_ws(':', v.chrom, v.pos, v.ref, v.alt) AS key
FROM claims c JOIN jobs j ON j.id = c.job_id JOIN variants v ON v.id = c.variant_id
WHERE c.verified AND j.state = 'done' AND j.created_at >= %s ORDER BY j.created_at DESC, c.id
"""


def evidence_text(source: Mapping[str, Any], source_ids: Iterable[str]) -> str:
    """The cited records in full, as the people should read them."""
    papers = {f"PMID:{paper['pmid']}": paper for paper in source["papers"]}
    parts = []
    for source_id in source_ids:
        if paper := papers.get(source_id):
            parts.append(f"{source_id}\n{paper['title']}\n{paper['abstract']}")
        elif (record := source["clinvar"]) and source_id.startswith("VCV:"):
            row = source["row"]
            parts.append(
                f"{source_id}, ClinVar record of {row['gene']} {row['hgvs']} ({row['consequence']})\n"
                f"Significance: {record['clnsig']}\nReview status: {record['review_status']}"
            )
    return "\n\n".join(parts)


def pool(stores: Iterable[ReadOnlyStore], since: str) -> list[dict[str, Any]]:
    """All shown claims that today's verifier also accepts, each sentence about a variant once."""
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for store in stores:
        with store.connect() as conn:
            rows = conn.execute(SHOWN, (since,)).fetchall()
        by_job: dict[Any, list] = {}
        for row in rows:
            by_job.setdefault(row["job_id"], []).append(row)
        for job, claims in by_job.items():
            sources = _load_sources(store, job, sorted({row["key"] for row in claims}))
            for row in claims:
                same = (row["key"], " ".join(row["sentence"].lower().split()))
                source = sources[row["key"]]
                claim = Claim(
                    sentence=row["sentence"], source_ids=row["source_ids"], variant_key=row["key"]
                )
                if same in found or not verify_evidence([claim], _evidence(source))[0].verified:
                    continue
                name = " ".join(filter(None, (source["row"]["gene"], source["row"]["hgvs"])))
                found[same] = {
                    "job_id": str(job), "variant_key": row["key"], "variant": name,
                    "source_ids": ", ".join(row["source_ids"]), "sentence": row["sentence"],
                    "evidence": evidence_text(source, row["source_ids"]),
                }
    return [found[key] for key in sorted(found)]


def draw(claims: Sequence[dict[str, Any]], size: int = SAMPLE_SIZE) -> list[dict[str, Any]]:
    if len(claims) < size:
        raise ValueError(f"only {len(claims)} claims, {size} needed")
    return random.Random(SEED).sample(list(claims), size)


def write_sheet(path: Path, claims: Sequence[Mapping[str, Any]], person: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    book = Workbook()
    sheet = book.active
    sheet.title = "Claims"
    sheet.append(COLUMNS)
    for number, claim in enumerate(claims, 1):
        sheet.append((
            number, claim["sentence"], claim["variant"], claim["source_ids"], claim["evidence"],
        ))
    wrap = Alignment(wrap_text=True, vertical="top")
    for row in sheet.iter_rows(min_row=2, max_col=len(COLUMNS)):
        for cell in row:
            cell.alignment = wrap
        row[5].fill = PatternFill("solid", fgColor="FFF2CC")
        # About 95 letters fit in one line of the evidence column.
        lines = sum(len(part) // 95 + 1 for part in str(row[4].value).split("\n"))
        sheet.row_dimensions[row[0].row].height = min(409, max(60, 15 * lines))
    for cell in sheet[1]:
        cell.font, cell.alignment = Font(bold=True), wrap
    for letter, width in zip("ABCDEFG", (5, 45, 22, 18, 95, 14, 30), strict=True):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "C2"
    choice = DataValidation(
        type="list", formula1=f'"{",".join(MARKS)}"', allow_blank=True, showErrorMessage=True
    )
    sheet.add_data_validation(choice)
    choice.add(f"F2:F{len(claims) + 1}")
    guide = book.create_sheet("How to mark")
    guide.column_dimensions["A"].width = 110
    for line in (f"Claim check, {person}", *HELP):
        guide.append((line,))
        guide.cell(guide.max_row, 1).alignment = wrap
    book.save(path)


def read_marks(path: Path) -> dict[int, tuple[str, str]]:
    """Number -> (claim, mark). Raises if a mark is missing or not one of MARKS."""
    from openpyxl import load_workbook

    rows = load_workbook(path, read_only=True)["Claims"].iter_rows(min_row=2, values_only=True)
    marks = {
        int(row[0]): (str(row[1]), str(row[5] or "").strip().lower()) for row in rows if row[0]
    }
    if bad := [number for number, (_, mark) in marks.items() if mark not in MARKS]:
        raise ValueError(f"{path.name}: no valid mark for claims {bad}")
    return marks


def score(one: Mapping[int, tuple[str, str]], two: Mapping[int, tuple[str, str]]) -> str:
    if {n: text for n, (text, _) in one.items()} != {n: text for n, (text, _) in two.items()}:
        raise ValueError("the two sheets do not hold the same claims")
    total = len(one)
    pairs = Counter((one[n][1], two[n][1]) for n in one)
    agreed = sum(pairs[mark, mark] for mark in MARKS)
    lines = [
        "# T-34 claim support", "",
        f"Research use only. {total} random shown claims, each checked by 2 people.", "",
        "| mark | person 1 | person 2 | both |", "| --- | --- | --- | --- |",
    ]
    for mark in MARKS:
        first = sum(value == mark for _, value in one.values())
        second = sum(value == mark for _, value in two.values())
        lines.append(f"| {mark} | {first} | {second} | {pairs[mark, mark]} |")
    lines += ["", f"- Same mark from both people: {agreed} of {total} ({agreed / total:.1%}).", ""]
    if differ := [n for n in one if one[n][1] != two[n][1]]:
        lines += ["Different marks:", ""]
        lines += [f"- {n}. {one[n][0]} ({one[n][1]} / {two[n][1]})" for n in differ]
        lines.append("")
    return "\n".join(lines)


def make(urls: list[str], since: str, out: Path) -> None:
    claims = pool([ReadOnlyStore(url) for url in urls], since)
    drawn = draw(claims)
    out.mkdir(parents=True, exist_ok=True)
    for person in (1, 2):
        path = out / f"claims_person_{person}.xlsx"
        if path.exists():
            raise SystemExit(f"{path} exists and may hold marks: move it away first")
        write_sheet(path, drawn, f"person {person}")
    with open(Path(__file__).parent / "claim_sample.tsv", "w", encoding="utf-8", newline="") as fh:
        fh.write(
            f"# {len(drawn)} claims drawn at random (seed {SEED}) from {len(claims)} distinct shown "
            f"claims of jobs since {since}. Research use only.\n"
        )
        fields = ("no", "job_id", "variant_key", "source_ids", "sentence")
        writer = csv.writer(fh, delimiter="\t", lineterminator="\n")
        writer.writerow(fields)
        for number, claim in enumerate(drawn, 1):
            writer.writerow((number, *(claim[name] for name in fields[1:])))
    print(f"{len(drawn)} of {len(claims)} claims, sheets in {out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="action", required=True)
    maker = sub.add_parser("make")
    maker.add_argument("--database-url", action="append", required=True)
    maker.add_argument("--since", default="2026-12-26", help="date of the oldest job, UTC")
    maker.add_argument("--out", type=Path, required=True)
    scorer = sub.add_parser("score")
    scorer.add_argument("sheets", nargs=2, type=Path)
    a = ap.parse_args()
    if a.action == "make":
        make(a.database_url, a.since, a.out)
        return
    text = score(*(read_marks(path) for path in a.sheets))
    out = Path(__file__).parent / "claim_support.md"
    out.write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()

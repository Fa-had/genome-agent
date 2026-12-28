"""T-34: catch rate, citation validity and the verifier on/off ablation. No AI calls.

  uv run python -m evaluation.verifier_benchmark \
    --database-url postgresql://genome:genome@localhost:5432/genome

Writes verifier_results.md. The database is only read.
"""

import argparse
import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evaluation.catch_rate import by_kind, check_injected, load_injected
from evaluation.saved_claims import ReadOnlyStore, measure


def share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({part / whole:.1%})" if whole else "not measured"


def _cell(text: str) -> str:
    return text.replace("|", "/")


def render(injected: list[dict[str, Any]], saved: dict[str, Any], measured: str) -> str:
    caught = sum(item["reject_reason"] is not None for item in injected)
    reasons = sorted(saved["reasons"].items(), key=lambda item: -item[1])
    return "\n".join([
        "# T-34 citation verifier results",
        "",
        f"Research use only. Measured {measured}, without new AI calls.",
        "",
        "## Catch rate",
        "",
        f"Rejected: {share(caught, len(injected))} injected wrong claims.",
        "",
        "| kind of error | rejected |",
        "| --- | --- |",
        *(f"| {kind} | {hit} of {total} |" for kind, (hit, total) in by_kind(injected).items()),
        "",
        "| wrong claim | why it is wrong | verifier |",
        "| --- | --- | --- |",
        *(
            f"| {_cell(item['sentence'])} | {_cell(item['why_wrong'])} | "
            f"{(item['reject_reason'] or '**missed**').split(':')[0]} |"
            for item in injected
        ),
        "",
        ("- The claims were committed before the verifier was run on them. Their author knew the "
        "verifier's rules and chose the mix of errors, so another mix gives another rate."),
        "- Limitation: the verifier checks sources, not meaning. It compares IDs, words and numbers.",
        "",
        "## Citation validity",
        "",
        (f"- Shown claims (verifier on) that cite only sources of the evidence set: "
        f"{share(saved['shown_valid'], saved['shown'])}, in {saved['jobs']} saved jobs. Jobs that "
        "ran the same file repeat claims."),
        f"- First AI answers (verifier off): {share(saved['valid_ids'], saved['claims'])}.",
        "",
        "## Verifier off (ablation)",
        "",
        "| first AI answers, before any correction | value |",
        "| --- | --- |",
        f"| distinct answers | {saved['answers']} |",
        f"| claims in them | {saved['claims']} |",
        (f"| claims the verifier rejects, shown if it were off | "
        f"{share(saved['rejected'], saved['claims'])} |"),
        f"| duplicates, not counted as wrong | {saved['duplicates']} |",
        *(f"| answers from {model} | {n} |" for model, n in saved["models"].items()),
        *(f"| reason {code} | {n} |" for code, n in reasons),
        "",
        (f"- {saved['missing']} first answers (job and variant) are not in the cache under today's "
        "prompt and evidence, so they are not in this table."),
        ("- Rejected does not always mean unsupported: the verifier also rejects what it can not "
        "check. The check by 2 people measures real support."),
        "",
    ])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", action="append", help="can be given more than once")
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "verifier_results.md")
    a = ap.parse_args()
    urls = a.database_url or [os.environ["DATABASE_URL"]]
    saved = asyncio.run(measure([ReadOnlyStore(url) for url in urls]))
    today = datetime.now(UTC).date().isoformat()
    text = render(check_injected(load_injected()), saved, today)
    a.out.write_text(text, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()

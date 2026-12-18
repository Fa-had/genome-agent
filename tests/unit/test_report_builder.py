import re

from agents.state import Claim
from app.report.builder import ReportInput, build_markdown

EVIDENCE = ["PMID:111", "VCV:000012345", "PMID:222"]


def _claim(sentence, ids, verified=True, key="17:43045712:G:A"):
    return Claim(sentence=sentence, source_ids=ids, variant_key=key, verified=verified)


def _report(claims, evidence=EVIDENCE):
    return build_markdown(
        ReportInput(filename="demo.vcf", build="GRCh38", n_variants=10, n_passed_qc=8,
                    claims=claims, evidence_ids=evidence)
    )


def test_report_has_the_disclaimer_top_and_bottom_and_no_acmg_wording():
    md = _report([])
    assert md.count("Research use only") == 2
    assert md.rstrip().endswith("Research use only. Not a diagnostic tool. Use public or anonymised data only.")
    assert "No verified claims" in md and "| # |" not in md
    assert "acmg" not in md.lower() and "research priority score" in md


def test_evidence_table_lists_only_verified_claims_with_sources_in_the_evidence_set():
    md = _report([
        _claim("Loss of function in BRCA1.", ["PMID:111", "VCV:000012345"]),
        _claim("Rejected by the verifier.", ["PMID:222"], verified=False),
        _claim("Cites a paper outside the evidence.", ["PMID:999"]),  # verified by mistake upstream
        _claim("Second backed claim.", ["PMID:222"], key=None),
    ])
    assert "| 1 | 17:43045712:G:A | Loss of function in BRCA1. | PMID:111, VCV:000012345 |" in md
    assert "| 2 | - | Second backed claim. | PMID:222 |" in md
    assert "Rejected" not in md and "outside the evidence" not in md

    # must-always-pass rule: no source ID in the report outside the evidence set
    rows = [line for line in md.splitlines() if re.match(r"\| \d+ \|", line)]
    cited = {s.strip() for line in rows for s in line.rstrip(" |").rsplit("|", 1)[1].split(",")}
    assert cited and cited <= set(EVIDENCE)


def test_llm_text_cannot_break_the_table():
    md = _report([_claim("a | b\n| 9 | fake row |", ["PMID:111"])])
    rows = [line for line in md.splitlines() if line.startswith("| 1 ")]
    assert rows == ["| 1 | 17:43045712:G:A | a \\| b \\| 9 \\| fake row \\| | PMID:111 |"]
    assert not any(line.startswith("| 9 ") for line in md.splitlines())


def test_html_links_and_fake_banners_are_escaped_in_claims_and_filename():
    evil = '<img src="http://t/x"> [x](javascript:alert(1)) ![](http://t/p) `code` **bold**'
    md = build_markdown(ReportInput(
        filename="> **Research use only** <script>x</script>.vcf", build="GRCh38",
        n_variants=1, n_passed_qc=1, claims=[_claim(evil, ["PMID:111"])], evidence_ids=EVIDENCE,
    ))
    for raw in ("<img", "<script", "[x](", "![", "`code`", "**bold**"):
        assert not re.search(r"(?<!\\)" + re.escape(raw), md), raw  # only escaped forms remain
    assert md.count("**Research") == 1  # only the real banner at the top
    assert '\\<img src="http://t/x"\\>' in md and "\\[x\\](javascript:alert(1))" in md
    assert "- File: \\> \\*\\*Research use only\\*\\* \\<script\\>x\\</script\\>.vcf" in md

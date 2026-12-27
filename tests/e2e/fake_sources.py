"""Free, repeatable annotations, papers and ClinVar rows for the end-to-end test (T-32).

The variants, genes and ClinVar records are the real ones of the demo file. The effects, scores,
c. names and papers are made up. Call `install()` in the api and the worker, `load_clinvar()` once.
"""

import csv
import re
from pathlib import Path

from bio.keys import myvariant_id, parse_key
from tools import europepmc, myvariant, pubmed, vep

TRUTH = Path(__file__).parents[2] / "data/sample/demo_grch38.truth.tsv"
with TRUTH.open(encoding="utf-8") as _file:
    ROWS = [(*parse_key(row["key"]), row) for row in csv.DictReader(_file, delimiter="\t")]
GENES = sorted({row["gene"] for *_, row in ROWS if row["gene"]})
# category in the truth file: (consequence, impact, gnomAD AF, CADD)
_EFFECTS = {
    "pathogenic_indel": ("frameshift_variant", "HIGH", 0.00001, 33.0),
    "pathogenic_snv": ("missense_variant", "MODERATE", 0.00001, 29.0),
    "likely_pathogenic_snv": ("missense_variant", "MODERATE", 0.00001, 26.0),
    "vus": ("missense_variant", "MODERATE", 0.0001, 18.0),
    "rare_benign": ("synonymous_variant", "LOW", 0.002, 5.0),
    "common_benign": ("synonymous_variant", "LOW", 0.2, 2.0),
    "benign_indel": ("inframe_deletion", "MODERATE", 0.05, 4.0),
}
VEP_ONLY = {i for i, (*_, row) in enumerate(ROWS) if row["category"] == "common_benign"}


def _change(i: int, ref: str, alt: str) -> str:
    place = f"c.{i + 100}"
    if len(ref) == len(alt) == 1:
        return f"{place}{ref}>{alt}"
    return f"{place}del" if len(ref) > len(alt) else f"{place}dup"


def _myvariant(ids: list[str], build: str) -> dict[str, dict]:
    hits = {}
    for i, (chrom, pos, ref, alt, row) in enumerate(ROWS):
        ident = myvariant_id(chrom, pos, ref, alt)
        if ident in ids and i not in VEP_ONLY:  # the others test the VEP fallback
            effect, impact, af, cadd = _EFFECTS[row["category"]]
            ann = {"genename": row["gene"], "effect": effect, "putative_impact": impact,
                   "feature_id": "NM_000000.1", "hgvs_c": _change(i, ref, alt)}
            hits[ident] = {"query": ident, "snpeff": {"ann": ann}, "cadd": {"phred": cadd},
                           "gnomad_genome": {"af": {"af": af}}}
    return hits


def _vep(variants: list[str], build: str) -> dict[str, dict]:
    hits = {}
    for i, (chrom, pos, ref, alt, row) in enumerate(ROWS):
        ident = f"{chrom} {pos} . {ref} {alt} . . ."
        if ident in variants:
            effect, _, af, cadd = _EFFECTS[row["category"]]
            transcript = {"gene_symbol": row["gene"], "consequence_terms": [effect],
                          "hgvsc": f"ENST00000000000.1:{_change(i, ref, alt)}", "cadd_phred": cadd}
            hits[ident] = {"input": ident, "transcript_consequences": [transcript],
                           "colocated_variants": [{"frequencies": {alt: {"gnomadg": af}}}]}
    return hits


def _search(query: str, max_results: int = 5) -> list[dict]:
    """One paper per demo gene, the same from both sources. The PMIDs are not real ones."""
    match = re.search(r'"([^"]+)"', query)
    if not match or (gene := match[1]) not in GENES:
        return []
    return [{
        "pmid": str(990_000_000 + GENES.index(gene)), "journal": "Fixture Journal", "year": 2024,
        "title": f"Fixture study of {gene} variants",
        "abstract": f"This is a test abstract. Variants in {gene} altered protein function in "
                    "cultured cells. More research is needed.",
    }]


def install() -> None:
    myvariant.annotate, vep.annotate = _myvariant, _vep
    pubmed.search = europepmc.search = _search


def load_clinvar(conn) -> None:
    """Add the demo variants to clinvar_local. Rows that are already there stay as they are."""
    with conn.cursor() as cursor:
        cursor.executemany(
            "INSERT INTO clinvar_local (build, chrom, pos, ref, alt, variation_id, clnsig, "
            "review_status, gene) VALUES ('GRCh38', %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            [(*place, row["clinvar_variation_id"], row["clnsig"], row["review_status"], row["gene"])
             for *place, row in ROWS],
        )

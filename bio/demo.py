"""Build the ~100-variant GRCh38 demo VCF from the public ClinVar file (T-08).

Why from ClinVar: every variant then has a real GRCh38 position, so annotation (FR-04) and
the ClinVar join work. The genotypes, QUAL and DP are synthetic. Deterministic for a seed.
Output: a VCF plus a "truth" TSV (what each variant is) used by tests of FR-03/04/05.
"""
import random
from pathlib import Path
from typing import Iterable

from bio.clinvar import ClinvarRecord, iter_records
from bio.keys import PRIMARY_CHROMS

# GRCh38 primary assembly contig lengths (VCF header lets build detection work, FR-02)
GRCH38_LENGTHS = {
    "1": 248956422, "2": 242193529, "3": 198295559, "4": 190214555, "5": 181538259,
    "6": 170805979, "7": 159345973, "8": 145138636, "9": 138394717, "10": 133797422,
    "11": 135086622, "12": 133275309, "13": 114364328, "14": 107043718, "15": 101991189,
    "16": 90338345, "17": 83257441, "18": 80373285, "19": 58617616, "20": 64444167,
    "21": 46709983, "22": 50818468, "X": 156040895, "Y": 57227415,
}
CHROM_ORDER = {c: i for i, c in enumerate(PRIMARY_CHROMS)}

# 100 variants. The last 10 "rare_benign" ones get a failing QC value on purpose (FR-03).
COUNTS = {
    "pathogenic_snv": 8,
    "likely_pathogenic_snv": 4,
    "pathogenic_indel": 3,
    "vus": 8,
    "common_benign": 20,
    "rare_benign": 55,
    "benign_indel": 2,
}
QC_FAILS = ["LowQual"] * 5 + ["LowQual_QUAL"] * 3 + ["LowDP"] * 2  # applied to the last 10 rare_benign
GOOD_REVIEW = {
    "reviewed_by_expert_panel",
    "practice_guideline",
    "criteria_provided,_multiple_submitters,_no_conflicts",
}
BENIGN = {"Benign", "Likely_benign", "Benign/Likely_benign"}
DISTINCT_GENES = {"pathogenic_snv", "likely_pathogenic_snv", "pathogenic_indel", "vus"}


def categorize(r: ClinvarRecord) -> str | None:
    if r.chrom not in GRCH38_LENGTHS:
        return None
    snv = r.vc == "single_nucleotide_variant"
    good = r.review_status in GOOD_REVIEW
    if r.clnsig == "Pathogenic" and good:
        return "pathogenic_snv" if snv else "pathogenic_indel"
    if r.clnsig == "Likely_pathogenic" and good and snv:
        return "likely_pathogenic_snv"
    if r.clnsig == "Uncertain_significance" and snv:
        return "vus"
    if r.clnsig in BENIGN:
        if not snv:
            return "benign_indel"
        if r.af is not None and r.af > 0.05:
            return "common_benign"
        if r.af is None or r.af < 0.01:
            return "rare_benign"
    return None


def select(records: Iterable[ClinvarRecord], counts: dict[str, int], seed: int = 42) -> list[tuple[str, ClinvarRecord]]:
    """Reservoir-sample each category (10x oversampled), then pick distinct genes where needed."""
    rng = random.Random(seed)
    cap = {k: v * 10 for k, v in counts.items()}
    pools: dict[str, list[ClinvarRecord]] = {k: [] for k in counts}
    seen = {k: 0 for k in counts}
    for r in records:
        cat = categorize(r)
        if cat not in pools:
            continue
        seen[cat] += 1
        pool = pools[cat]
        if len(pool) < cap[cat]:
            pool.append(r)
        else:
            j = rng.randrange(seen[cat])
            if j < cap[cat]:
                pool[j] = r
    chosen: list[tuple[str, ClinvarRecord]] = []
    for cat, want in counts.items():
        pool = sorted(pools[cat], key=lambda r: (CHROM_ORDER[r.chrom], r.pos, r.alt))
        rng.shuffle(pool)
        genes: set[str | None] = set()
        picked = []
        for r in pool:
            if len(picked) >= want:
                break
            if cat in DISTINCT_GENES and r.gene in genes:
                continue
            genes.add(r.gene)
            picked.append(r)
        chosen.extend((cat, r) for r in picked)
    return chosen


def _genotype_fields(cat: str, qc_fail: str | None, rng: random.Random) -> tuple[str, str, str, int, int]:
    qual = round(rng.uniform(60, 300), 1)
    dp = rng.randint(20, 80)
    flt = "PASS"
    if qc_fail == "LowQual":
        flt = "LowQual"
    elif qc_fail == "LowQual_QUAL":
        qual = round(rng.uniform(10, 25), 1)
    elif qc_fail == "LowDP":
        dp = rng.randint(4, 8)
    gt = "1/1" if rng.random() < 0.2 and cat != "pathogenic_snv" else "0/1"
    gq = rng.randint(40, 99)
    return gt, flt, str(qual), dp, gq


def write_demo(chosen: list[tuple[str, ClinvarRecord]], vcf_path: Path, truth_path: Path, seed: int = 42) -> int:
    rng = random.Random(seed + 1)
    rows = sorted(chosen, key=lambda cr: (CHROM_ORDER[cr[1].chrom], cr[1].pos, cr[1].alt))
    # the last 10 rare_benign (by this sorted order) fail QC
    rare = [i for i, (c, _) in enumerate(rows) if c == "rare_benign"]
    fail_at = dict(zip(rare[-len(QC_FAILS):], QC_FAILS)) if len(rare) >= len(QC_FAILS) else {}

    header = [
        "##fileformat=VCFv4.2",
        "##source=genome-agent make_demo_vcf.py (synthetic genotypes on public ClinVar variants)",
        "##reference=GRCh38",
        *(f"##contig=<ID=chr{c},length={n}>" for c, n in GRCH38_LENGTHS.items()),
        '##FILTER=<ID=PASS,Description="All filters passed">',
        '##FILTER=<ID=LowQual,Description="Low quality">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Read depth">',
        '##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Genotype quality">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tDEMO1",
    ]
    truth = ["key\tchrom\tpos\tref\talt\tclinvar_variation_id\tclnsig\treview_status\tgene\tcategory\tqc"]
    lines = []
    for i, (cat, r) in enumerate(rows):
        fail = fail_at.get(i)
        gt, flt, qual, dp, gq = _genotype_fields(cat, fail, rng)
        lines.append(f"chr{r.chrom}\t{r.pos}\t.\t{r.ref}\t{r.alt}\t{qual}\t{flt}\t.\tGT:DP:GQ\t{gt}:{dp}:{gq}")
        qc = "pass" if flt == "PASS" and float(qual) >= 30 and dp >= 10 else f"fail:{fail}"
        truth.append(
            "\t".join(
                [r.key, r.chrom, str(r.pos), r.ref, r.alt, r.variation_id, r.clnsig or "", r.review_status or "",
                 r.gene or "", cat, qc]
            )
        )
    vcf_path.parent.mkdir(parents=True, exist_ok=True)
    vcf_path.write_text("\n".join(header + lines) + "\n")
    truth_path.write_text("\n".join(truth) + "\n")
    return len(lines)


def build_demo(clinvar_vcf: str | Path, vcf_path: str | Path, truth_path: str | Path,
               seed: int = 42, counts: dict[str, int] | None = None) -> int:
    records = iter_records(clinvar_vcf, "GRCh38")
    chosen = select(records, counts or COUNTS, seed)
    return write_demo(chosen, Path(vcf_path), Path(truth_path), seed)

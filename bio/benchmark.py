"""Build the GRCh38 benchmark VCF and its truth TSV from the public ClinVar file (T-26).

About 30 pathogenic variants are hidden among about 1,000 benign ones. The benign set has two
groups:
  matched_benign  same allele-frequency (AF) bin shares as the pathogenic set
  common_benign   AF >= 5%, the easy background that a real sample also contains
Without the matched group, a score could win by ranking rare variants first. E-02 can report
metrics on the matched group alone, using the `group` column of the truth file.

Positions and labels are real ClinVar data. Genotypes, QUAL and DP are synthetic and pass QC.
The output is deterministic for one ClinVar file and one seed.
"""

import random
from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from bio.build import GRCH38_LENGTHS
from bio.clinvar import ClinvarRecord, iter_records
from bio.demo import BENIGN, CHROM_ORDER, GOOD_REVIEW

N_PATHOGENIC = 30
N_MATCHED = 800
N_COMMON = 200

# Lower bounds are inclusive. The low end is split finely because most pathogenic variants sit
# there, and one wide "rare" bin would hide a difference between the two sets.
AF_EDGES = (1e-5, 1e-4, 1e-3, 1e-2, 5e-2)
AF_BINS = ("<1e-5", "1e-5..1e-4", "1e-4..1e-3", "1e-3..1e-2", "1e-2..5e-2", ">=5e-2")
COMMON_BIN = AF_BINS[-1]

TRUTH_COLUMNS = (
    "key",
    "label",
    "gene",
    "review_status",
    "af",
    "af_bin",
    "group",
    "clnsig",
    "clinvar_variation_id",
)


@dataclass(frozen=True)
class BenchmarkVariant:
    record: ClinvarRecord
    group: str  # pathogenic | matched_benign | common_benign

    @property
    def label(self) -> str:
        return "pathogenic" if self.group == "pathogenic" else "benign"


class _Reservoir:
    """Uniform sample of fixed size from a stream, so the full ClinVar file never sits in memory."""

    def __init__(self, size: int, rng: random.Random):
        self.size, self.rng = size, rng
        self.seen = 0
        self.items: list[ClinvarRecord] = []

    def add(self, r: ClinvarRecord) -> None:
        self.seen += 1
        if len(self.items) < self.size:
            self.items.append(r)
        elif (j := self.rng.randrange(self.seen)) < self.size:
            self.items[j] = r

    def shuffled(self) -> list[ClinvarRecord]:
        """Return the sample in random order, without repeated variant keys."""
        # Slots fill in stream order, so a plain prefix would favour chr1.
        items = list({r.key: r for r in self.items}.values())
        self.rng.shuffle(items)
        return items


def af_bin(af: float) -> str:
    return AF_BINS[bisect_right(AF_EDGES, af)]


def label_of(r: ClinvarRecord) -> str | None:
    """Return 'pathogenic', 'benign', or None when the record must not enter the benchmark."""
    if r.chrom not in GRCH38_LENGTHS or r.gene is None:
        return None
    # A missing AF is not evidence of rarity: ExAC and ESP cover exons only, so a common intronic
    # variant can lack one. Only a measured AF can be matched honestly.
    if r.af is None:
        return None
    # Same review bar for both labels, otherwise review status alone would separate them.
    if r.review_status not in GOOD_REVIEW:
        return None
    if r.clnsig == "Pathogenic":
        return "pathogenic"
    return "benign" if r.clnsig in BENIGN else None


def allocate(shares: dict[str, int], total: int) -> dict[str, int]:
    """Split `total` in proportion to `shares` (largest remainder, so the sum is exact)."""
    weight = sum(shares.values())
    quota = {b: total * n // weight for b, n in shares.items()}
    by_remainder = sorted(shares, key=lambda b: (-(total * shares[b] % weight), b))
    for b in by_remainder[: total - sum(quota.values())]:
        quota[b] += 1
    return quota


def select(
    records: Iterable[ClinvarRecord],
    n_pathogenic: int = N_PATHOGENIC,
    n_matched: int = N_MATCHED,
    n_common: int = N_COMMON,
    seed: int = 42,
) -> list[BenchmarkVariant]:
    """Pick the benchmark variants in one pass over ClinVar.

    Raises ValueError if ClinVar cannot fill a group: a smaller set would silently break the
    AF matching and change what recall@k means.
    """
    rng = random.Random(seed)
    # Oversample, because the distinct-gene rule rejects many candidates (BRCA1, BRCA2, ...).
    pathogenic_pool = _Reservoir(n_pathogenic * 10, rng)
    # The bin shares are known only after the pass, so every bin must be able to fill alone.
    benign_pools = {b: _Reservoir(n_matched + n_common, rng) for b in AF_BINS}
    for r in records:
        label = label_of(r)
        if label == "pathogenic":
            pathogenic_pool.add(r)
        elif label == "benign":
            benign_pools[af_bin(r.af)].add(r)

    # One variant per gene, so one well-studied gene cannot dominate recall.
    by_gene: dict[str, ClinvarRecord] = {}
    for r in pathogenic_pool.shuffled():
        by_gene.setdefault(r.gene, r)
    pathogenic = list(by_gene.values())[:n_pathogenic]
    if len(pathogenic) < n_pathogenic:
        raise ValueError(f"only {len(pathogenic)} of {n_pathogenic} distinct pathogenic genes")
    chosen = [BenchmarkVariant(r, "pathogenic") for r in pathogenic]

    quota = allocate(Counter(af_bin(r.af) for r in pathogenic), n_matched)
    for b in AF_BINS:
        n_bin = quota.get(b, 0)
        n_extra = n_common if b == COMMON_BIN else 0
        pool = benign_pools[b].shuffled()
        if len(pool) < n_bin + n_extra:
            raise ValueError(f"only {len(pool)} of {n_bin + n_extra} benign variants in AF bin {b}")
        chosen += [BenchmarkVariant(r, "matched_benign") for r in pool[:n_bin]]
        chosen += [BenchmarkVariant(r, "common_benign") for r in pool[n_bin : n_bin + n_extra]]
    return sorted(
        chosen,
        key=lambda v: (CHROM_ORDER[v.record.chrom], v.record.pos, v.record.ref, v.record.alt),
    )


def _header() -> list[str]:
    return [
        "##fileformat=VCFv4.2",
        "##source=genome-agent make_benchmark_vcf.py (synthetic genotypes, public ClinVar variants)",
        "##reference=GRCh38",
        *(f"##contig=<ID=chr{c},length={n}>" for c, n in GRCH38_LENGTHS.items()),
        '##FILTER=<ID=PASS,Description="All filters passed">',
        '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
        '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Read depth">',
        '##FORMAT=<ID=GQ,Number=1,Type=Integer,Description="Genotype quality">',
        "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tBENCH1",
    ]


def write_benchmark(
    chosen: list[BenchmarkVariant], vcf_path: Path, truth_path: Path, seed: int = 42
) -> None:
    rng = random.Random(seed + 1)
    vcf, truth = _header(), ["\t".join(TRUTH_COLUMNS)]
    for v in chosen:
        r = v.record
        # Sample values never depend on the label, and the VCF carries no ClinVar ID or INFO,
        # so nothing in the input file gives the answer away.
        qual = round(rng.uniform(60, 300), 1)
        gt = "1/1" if rng.random() < 0.2 else "0/1"
        sample = f"{gt}:{rng.randint(20, 80)}:{rng.randint(40, 99)}"
        vcf.append(
            f"chr{r.chrom}\t{r.pos}\t.\t{r.ref}\t{r.alt}\t{qual}\tPASS\t.\tGT:DP:GQ\t{sample}"
        )
        truth.append(
            "\t".join(
                (
                    r.key,
                    v.label,
                    r.gene,
                    r.review_status,
                    f"{r.af:g}",
                    af_bin(r.af),
                    v.group,
                    r.clnsig,
                    r.variation_id,
                )
            )
        )
    for path, lines in ((vcf_path, vcf), (truth_path, truth)):
        path.parent.mkdir(parents=True, exist_ok=True)
        # Fixed newline: the same seed must give the same bytes on Windows and Linux.
        path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def build_benchmark(
    clinvar_vcf: str | Path,
    vcf_path: str | Path,
    truth_path: str | Path,
    seed: int = 42,
    n_pathogenic: int = N_PATHOGENIC,
    n_matched: int = N_MATCHED,
    n_common: int = N_COMMON,
) -> list[BenchmarkVariant]:
    """Write the VCF and the truth TSV, and return the chosen variants in file order."""
    records = iter_records(clinvar_vcf, "GRCh38")
    chosen = select(records, n_pathogenic, n_matched, n_common, seed)
    write_benchmark(chosen, Path(vcf_path), Path(truth_path), seed)
    return chosen

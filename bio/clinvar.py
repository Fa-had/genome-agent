"""ClinVar VCF parsing and loading into clinvar_local (T-08).

Source files (public, refreshed monthly by NCBI):
  GRCh38: https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz
  GRCh37: https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh37/clinvar.vcf.gz
and clinvar_papu.vcf.gz in the same folders. ClinVar lists a variant in a region shared by X and Y
(PAR) on X in the main file and on Y only in the papu file (patch, alternate, PAR, unplaced).
Only SNVs and small indels are kept (same scope as the whole project).
"""

import gzip
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

import psycopg

from bio.keys import is_small_variant, make_key, normalize_chrom, trim_alleles

URLS = {
    "GRCh38": "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz",
    "GRCh37": "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh37/clinvar.vcf.gz",
}
SMALL_VC = {"single_nucleotide_variant", "Deletion", "Insertion", "Indel", "Duplication"}
AF_KEYS = ("AF_TGP", "AF_EXAC", "AF_ESP")


@dataclass(frozen=True)
class ClinvarRecord:
    build: str
    chrom: str  # normalized, no "chr"
    pos: int  # original VCF position
    ref: str  # original alleles
    alt: str
    variation_id: str
    clnsig: str | None
    review_status: str | None
    gene: str | None
    vc: str
    af: float | None

    @property
    def key(self) -> str:
        return make_key(self.chrom, self.pos, self.ref, self.alt)


def parse_info(info: str) -> dict[str, str]:
    out = {}
    for part in info.split(";"):
        k, _, v = part.partition("=")
        out[k] = v
    return out


def parse_line(line: str, build: str) -> ClinvarRecord | None:
    """One ClinVar VCF data line -> record, or None if it is not a small SNV/indel."""
    if not line or line[0] == "#":
        return None
    f = line.rstrip("\n").split("\t")
    if len(f) < 8:
        return None
    chrom, pos, vid, ref, alt = f[0], f[1], f[2], f[3].upper(), f[4].upper()
    info = parse_info(f[7])
    if info.get("CLNVC") not in SMALL_VC or not is_small_variant(ref, alt):
        return None
    af = None
    for k in AF_KEYS:
        if info.get(k):
            try:
                af = float(info[k])
                break
            except ValueError:
                pass
    gene = (info.get("GENEINFO") or "").split("|")[0].split(":")[0] or None
    return ClinvarRecord(
        build=build,
        chrom=normalize_chrom(chrom),
        pos=int(pos),
        ref=ref,
        alt=alt,
        variation_id=vid,
        clnsig=info.get("CLNSIG") or None,
        review_status=info.get("CLNREVSTAT") or None,
        gene=gene,
        vc=info["CLNVC"],
        af=af,
    )


def iter_records(path: str | Path, build: str, limit: int | None = None) -> Iterator[ClinvarRecord]:
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    n = 0
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            rec = parse_line(line, build)
            if rec is None:
                continue
            yield rec
            n += 1
            if limit and n >= limit:
                return


def download(
    build: str, dest_dir: str | Path = "data/clinvar", force: bool = False, papu: bool = False
) -> Path:
    dest = Path(dest_dir) / f"clinvar_{build}{'_papu' if papu else ''}.vcf.gz"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force:
        return dest
    tmp = dest.with_suffix(".part")
    urllib.request.urlretrieve(
        URLS[build].replace("clinvar.vcf", "clinvar_papu.vcf") if papu else URLS[build], tmp
    )
    tmp.rename(dest)
    return dest


def load_build(
    database_url: str,
    path: str | Path,
    build: str,
    limit: int | None = None,
    papu_path: str | Path | None = None,
) -> int:
    """Replace all clinvar_local rows of one build, in ONE transaction. Returns rows inserted.

    `limit` counts the records of each file. Without `papu_path`, PAR variants on Y are missing.
    """
    paths = [path, papu_path] if papu_path else [path]
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "CREATE TEMP TABLE stage (build text, chrom text, pos int, ref text, alt text, "
                "variation_id text, clnsig text, review_status text, gene text) ON COMMIT DROP"
            )
            with cur.copy(
                "COPY stage (build, chrom, pos, ref, alt, variation_id, clnsig, review_status, gene) "
                "FROM STDIN"
            ) as cp:
                for r in chain.from_iterable(iter_records(p, build, limit) for p in paths):
                    pos, ref, alt = trim_alleles(r.pos, r.ref, r.alt)
                    cp.write_row(
                        (
                            build,
                            r.chrom,
                            pos,
                            ref,
                            alt,
                            r.variation_id,
                            r.clnsig,
                            r.review_status,
                            r.gene,
                        )
                    )
            cur.execute("DELETE FROM clinvar_local WHERE build = %s", (build,))
            cur.execute(
                "INSERT INTO clinvar_local (build, chrom, pos, ref, alt, variation_id, clnsig, "
                "review_status, gene) "
                "SELECT DISTINCT ON (build, chrom, pos, ref, alt) build, chrom, pos, ref, alt, "
                "variation_id, clnsig, review_status, gene FROM stage "
                "ORDER BY build, chrom, pos, ref, alt, variation_id"
            )
            inserted = cur.rowcount
        conn.commit()
    return inserted

"""Annotate QC-passing variants with build-matched public reference data."""

import logging
import math
import re
from itertools import batched
from urllib.error import URLError
from uuid import UUID

from psycopg.types.json import Jsonb

from bio.keys import myvariant_id
from tools import myvariant, vep
from worker.http_cache import cached_call

log = logging.getLogger(__name__)
MAX_VEP_TIMEOUTS = 3  # per job; each one costs 30 s, see tools/_annotation_http.py

SELECT_VARIANTS = """
SELECT v.id, v.chrom, v.pos, v.ref, v.alt, c.variation_id, c.clnsig, c.review_status,
       c.gene AS clinvar_gene, a.raw->>'rsid' AS rsid  -- saved by read_vcf
FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id LEFT JOIN clinvar_local c
    ON (c.build, c.chrom, c.pos, c.ref, c.alt) = (%s, v.chrom, v.pos, v.ref, v.alt)
WHERE v.job_id = %s AND v.passed_qc
ORDER BY v.chrom, v.pos, v.ref, v.alt
"""
UPSERT = """
INSERT INTO annotations (variant_id, gene, consequence, hgvs, gnomad_af, clinvar_id,
                         clinvar_sig, clinvar_review, sift, polyphen, cadd, source, raw)
VALUES (%(id)s, %(gene)s, %(consequence)s, %(hgvs)s, %(gnomad_af)s, %(clinvar_id)s,
        %(clinvar_sig)s, %(clinvar_review)s, %(sift)s, %(polyphen)s, %(cadd)s, %(source)s, %(raw)s)
ON CONFLICT (variant_id) DO UPDATE SET
    gene = EXCLUDED.gene, consequence = EXCLUDED.consequence, hgvs = EXCLUDED.hgvs,
    gnomad_af = EXCLUDED.gnomad_af, clinvar_id = EXCLUDED.clinvar_id,
    clinvar_sig = EXCLUDED.clinvar_sig, clinvar_review = EXCLUDED.clinvar_review,
    sift = EXCLUDED.sift, polyphen = EXCLUDED.polyphen, cadd = EXCLUDED.cadd,
    source = EXCLUDED.source, raw = EXCLUDED.raw
"""

# For variants no source is asked about. Keeps the rsID that read_vcf saved.
MARK_NOT_CHECKED = """
INSERT INTO annotations (variant_id, raw) VALUES (%s, '{"gnomad_checked": false}')
ON CONFLICT (variant_id) DO UPDATE SET
    raw = COALESCE(annotations.raw, '{}'::jsonb) || EXCLUDED.raw
"""


def _field(record, *path):
    if isinstance(record, list):
        return next((value for item in record if (value := _field(item, *path)) is not None), None)
    if not path:
        return record if isinstance(record, (str, int, float)) and record != "" else None
    if isinstance(record, dict):
        return _field(record.get(path[0]), *path[1:])
    return None


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return value
    return None


def _rsid(row, my_hit, vep_hit):
    """The first rsID of: the VCF, MyVariant, VEP (which also lists other IDs, e.g. COSMIC)."""
    colocated = [_field(item, "id") for item in vep_hit.get("colocated_variants", [])]
    names = (row["rsid"], _field(my_hit, "dbsnp", "rsid"), *colocated)
    return next((name for name in names if re.fullmatch(r"rs[0-9]+", str(name))), None)


IMPACTS = ("HIGH", "MODERATE", "LOW", "MODIFIER")
NEARBY = re.compile(r"(upstream|downstream)_gene_variant|intergenic")


def _effect_order(effect):
    """Sorts the best SnpEff effect first: a gene the variant is in goes before a gene nearby, a
    protein-coding transcript (NM_) before another one, and then the highest impact."""
    impact = _field(effect, "putative_impact")
    return (
        bool(NEARBY.search(str(_field(effect, "effect")))),
        not str(_field(effect, "feature_id")).startswith("NM_"),
        IMPACTS.index(impact) if impact in IMPACTS else len(IMPACTS),
    )


def _myvariant(hit):
    snpeff = hit.get("snpeff") or {}
    ann = snpeff.get("ann", [])
    if isinstance(ann, dict):
        ann = [ann]
    # Keep the gene, consequence and HGVS from the same SnpEff effect.
    named = (item for item in ann if _field(item, "genename") and _field(item, "effect"))
    effect = min(named, key=_effect_order, default={})
    af = _number(_field(hit, "gnomad_genome", "af", "af"))
    cadd = _number(_field(hit, "cadd", "phred"))
    return {
        "gene": _field(effect, "genename") or _field(hit, "dbnsfp", "genename"),
        "consequence": _field(effect, "effect"),
        "hgvs": _field(effect, "hgvs_c") or _field(effect, "hgvs_p"),
        "hgvs_p": _field(effect, "hgvs_p"),
        "gnomad_af": af if af is not None else _number(_field(hit, "gnomad_exome", "af", "af")),
        "sift": _number(_field(hit, "dbnsfp", "sift", "score")),
        "polyphen": _number(_field(hit, "dbnsfp", "polyphen2", "hdiv", "score")),
        "cadd": cadd if cadd is not None else _number(_field(hit, "dbnsfp", "cadd", "phred")),
    }


def _vep(hit, alt):
    transcript = next(iter(hit.get("transcript_consequences", [])), {})
    colocated = hit.get("colocated_variants", [])
    af = _number(_field(colocated, "frequencies", alt, "gnomadg"))
    return {
        "gene": _field(transcript, "gene_symbol"),
        "consequence": _field(transcript, "consequence_terms")
        or hit.get("most_severe_consequence"),
        "hgvs": _field(transcript, "hgvsc") or _field(transcript, "hgvsp"),
        "hgvs_p": _field(transcript, "hgvsp"),
        "gnomad_af": af
        if af is not None
        else _number(_field(colocated, "frequencies", alt, "gnomade")),
        "sift": _number(_field(transcript, "sift_score")),
        "polyphen": _number(_field(transcript, "polyphen_score")),
        "cadd": _number(_field(transcript, "cadd_phred")),
    }


def _fetch(store, provider, ids, build, timeouts=None):
    """The provider's records, None after an error. A timeout is added to the list `timeouts`."""
    try:
        return cached_call(store, provider, ids, build)
    except (OSError, ValueError) as exc:
        cause = exc.reason if isinstance(exc, URLError) else exc
        if timeouts is not None and isinstance(cause, TimeoutError):
            timeouts.append(provider)
        # HTTP exceptions can contain variant identifiers. Keep logs provider-level.
        log.warning("%s annotation request failed (%s)", provider.__name__, type(exc).__name__)
        return None


def _has_gene_and_consequence(values):
    return bool(values.get("gene") and values.get("consequence"))


class _Progress:
    """Job events about the annotate step: at most one per 10%, so about ten database writes."""

    def __init__(self, store, job_id, total):
        self.store, self.job_id, self.total, self.done = store, job_id, total, 0

    def event(self, message, level="info"):
        self.store.add_event(self.job_id, "annotate", message, level)

    def advance(self, count):
        before = self.done * 10 // self.total
        self.done += count
        # Not at 100%: the results are saved after that, and the step then writes its own event.
        if before < self.done * 10 // self.total and self.done < self.total:
            self.event(f"Annotating variants: {self.done:,} of {self.total:,}")


def _annotate_batch(store, rows, build, timeouts, skipped, progress):
    """Yield one annotation per row. VEP is not asked any more after MAX_VEP_TIMEOUTS timeouts;
    the variants that it was not asked about are added to `skipped`."""
    my_ids = {
        row["id"]: myvariant_id(row["chrom"], row["pos"], row["ref"], row["alt"]) for row in rows
    }
    answer = _fetch(store, myvariant, list(dict.fromkeys(my_ids.values())), build)
    primary = answer or {}
    parsed = {key: _myvariant(hit) for key, hit in primary.items()}
    fallback_ids = {}
    for row in rows:
        ident = row["id"]
        values = parsed.get(my_ids[ident], {})
        if not _has_gene_and_consequence(values) or (build == "GRCh38" and values.get("cadd") is None):
            fallback_ids[ident] = f"{row['chrom']} {row['pos']} . {row['ref']} {row['alt']} . . ."
    progress.advance(len(rows) - len(fallback_ids))
    fallback = {}
    for batch in batched(fallback_ids.values(), vep.BATCH_SIZE):
        if len(timeouts) < MAX_VEP_TIMEOUTS:
            fallback.update(_fetch(store, vep, list(batch), build, timeouts) or {})
        else:
            if not skipped:
                progress.event(
                    f"VEP did not answer {len(timeouts)} times, so it is skipped for the other "
                    "variants of this job", "warning",
                )
            skipped += batch
        progress.advance(len(batch))

    for row in rows:
        ident = row["id"]
        hit = primary.get(my_ids[ident], {})
        values = parsed[my_ids[ident]].copy() if my_ids[ident] in parsed else _myvariant({})
        source = "myvariant" if any(value is not None for value in values.values()) else None
        provenance = {}
        if vep_hit := fallback.get(fallback_ids.get(ident)):
            vep_values = _vep(vep_hit, row["alt"])
            if not _has_gene_and_consequence(values) and vep_values["consequence"]:
                for field in ("gene", "consequence", "hgvs"):
                    if vep_values[field] is not None:
                        values[field] = vep_values[field]
                values["hgvs_p"] = vep_values["hgvs_p"]
                source = "vep"
            for field in ("gnomad_af", "sift", "polyphen", "cadd"):
                if values[field] is None and vep_values[field] is not None:
                    values[field] = vep_values[field]
                    provenance[f"{field}_source"] = "vep"
        variation_id = row["variation_id"] or _field(hit, "clinvar", "variant_id")
        if not values["gene"]:
            values["gene"] = row["clinvar_gene"]
        if row["variation_id"]:
            provenance["clinvar_source"] = "local"
        indel = len(row["ref"]) != 1 or len(row["alt"]) != 1
        if answer is None and (not vep_hit or (indel and values["gnomad_af"] is None)):
            # No answer, so the score must not read this as "not in gnomAD". VEP alone does not
            # settle it for an indel: it can write the allele differently from the VCF.
            provenance["gnomad_checked"] = False
        if rsid := _rsid(row, hit, vep_hit or {}):
            provenance["rsid"] = rsid
        if protein := values.pop("hgvs_p"):
            provenance["hgvs_p"] = protein
        yield {
            "id": ident,
            **values,
            "source": source,
            "clinvar_id": f"VCV{int(variation_id):09d}" if str(variation_id).isdigit() else None,
            "clinvar_sig": row["clnsig"],
            "clinvar_review": row["review_status"],
            "raw": Jsonb(provenance),
        }


COVERAGE = """
SELECT count(*) AS total, count(*) FILTER (WHERE a.raw->>'clinvar_source' = 'local') AS clinvar,
       count(a.cadd) AS cadd, EXISTS (SELECT 1 FROM clinvar_local WHERE build = %s) AS has_table
FROM variants v LEFT JOIN annotations a ON a.variant_id = v.id
WHERE v.job_id = %s AND v.passed_qc
"""


def coverage(store, job_id: UUID, build: str) -> dict:
    """After annotate_job: of how many variants (total) ClinVar and CADD knew something, and
    whether clinvar_local holds this build at all."""
    with store.connect() as conn:
        return conn.execute(COVERAGE, (build, job_id)).fetchone()


def annotate_job(
    store, job_id: UUID, build: str, *, legacy_mitochondria: bool = False
) -> tuple[int, int, int, int]:
    """Returns how many variants: got a gene and consequence, there are, were looked up, and got
    no answer from any source."""
    with store.connect() as conn:
        rows = conn.execute(SELECT_VARIANTS, (build, job_id)).fetchall()
    # UCSC's legacy hg19 mitochondrial reference has different coordinates from rCRS.
    eligible = [row for row in rows if not legacy_mitochondria or row["chrom"] != "MT"]
    timeouts, skipped = [], []
    progress = _Progress(store, job_id, len(eligible))
    results = [
        result
        for batch in batched(eligible, myvariant.BATCH_SIZE)
        for result in _annotate_batch(store, batch, build, timeouts, skipped, progress)
    ]
    if skipped:
        progress.event(
            f"VEP did not answer in time ({len(timeouts)} timeouts), so {len(skipped)} variants "
            "were not looked up there. They keep the data from the other sources.", "warning",
        )
    if not_asked := [(row["id"],) for row in rows if legacy_mitochondria and row["chrom"] == "MT"]:
        with store.writing(job_id) as conn, conn.cursor() as cursor:
            cursor.executemany(MARK_NOT_CHECKED, not_asked)
    if results:
        with store.writing(job_id) as conn, conn.cursor() as cursor:
            cursor.executemany(UPSERT, results)
    complete = sum(_has_gene_and_consequence(result) for result in results)
    unanswered = sum(
        result["raw"].obj.get("gnomad_checked") is False and result["source"] is None
        for result in results
    )
    return complete, len(rows), len(eligible), unanswered

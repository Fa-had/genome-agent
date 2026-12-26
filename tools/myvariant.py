from urllib.parse import urlencode

from tools._annotation_http import post_rows

BATCH_SIZE = 1000
URL = "https://myvariant.info/v1/variant"
FIELDS = (
    "snpeff.ann,dbnsfp.genename,dbnsfp.sift.score,dbnsfp.polyphen2.hdiv.score,"
    "clinvar.variant_id,gnomad_genome.af.af,gnomad_exome.af.af,cadd.phred,dbnsfp.cadd.phred,dbsnp.rsid"
)


def annotate(ids: list[str], build: str) -> dict[str, dict]:
    assembly = {"GRCh37": "hg19", "GRCh38": "hg38"}[build]
    body = urlencode({"ids": ",".join(ids), "assembly": assembly, "fields": FIELDS}).encode()
    rows = post_rows(URL, body, "application/x-www-form-urlencoded")
    return {
        row["query"]: row
        for row in rows
        if isinstance(row.get("query"), str) and not row.get("notfound")
    }

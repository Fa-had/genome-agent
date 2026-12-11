import json

from tools._annotation_http import post_rows

BATCH_SIZE = 80
HOSTS = {"GRCh37": "grch37.rest.ensembl.org", "GRCh38": "rest.ensembl.org"}


def annotate(variants: list[str], build: str) -> dict[str, dict]:
    url = f"https://{HOSTS[build]}/vep/human/region?hgvs=1&pick=1"
    if build == "GRCh38":
        url += "&CADD=snv_indels"
    body = json.dumps({"variants": variants}).encode()
    rows = post_rows(url, body, "application/json")
    return {
        " ".join(row["input"].split()): row for row in rows if isinstance(row.get("input"), str)
    }

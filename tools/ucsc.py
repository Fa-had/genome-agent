"""Reference DNA by position from the free UCSC API (no key). Only the position is sent."""

import json
import re
from http.client import HTTPException
from urllib.request import urlopen

GENOMES = {"GRCh37": "hg19", "GRCh38": "hg38"}
TIMEOUT = 10  # seconds; someone is waiting for the drawer


def sequence(build: str, chrom: str, start: int, end: int) -> str:
    """Bases start..end (1-based, both included) of chromosome "1".."22", "X", "Y" or "MT"."""
    # hg19's chrM is an older sequence than the one GRCh37 files use; hg38's chrM is the right one.
    genome = "hg38" if chrom == "MT" else GENOMES[build]
    name = "chrM" if chrom == "MT" else f"chr{chrom}"
    url = (
        "https://api.genome.ucsc.edu/getData/sequence"
        f"?genome={genome};chrom={name};start={start - 1};end={end}"
    )
    try:
        with urlopen(url, timeout=TIMEOUT) as response:
            reply = json.load(response)
    except HTTPException as exc:  # for example cut off halfway; not an OSError by itself
        raise OSError("the answer from UCSC broke off") from exc
    dna = str(reply.get("dna", "")).upper() if isinstance(reply, dict) else ""
    if len(dna) != end - start + 1 or not re.fullmatch("[ACGTN]+", dna):
        raise ValueError("unexpected answer from UCSC")
    return dna

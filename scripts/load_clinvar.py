"""Download ClinVar and load it into clinvar_local (T-08). Run from the repo root.

  uv run python scripts/load_clinvar.py                    # GRCh38 + GRCh37 (downloads ~100 MB each)
  uv run python scripts/load_clinvar.py --build GRCh38
  uv run python scripts/load_clinvar.py --build GRCh38 --file path/to/clinvar.vcf.gz

Needs the database port: the compose file publishes postgres on 127.0.0.1:5432.
Refresh monthly: running it again replaces the rows of that build.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bio.clinvar import download, load_build  # noqa: E402

DEFAULT_URL = "postgresql://genome:genome@localhost:5433/genome"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", choices=["GRCh38", "GRCh37", "both"], default="both")
    ap.add_argument(
        "--file", help="use this local VCF(.gz) instead of downloading (one build only)"
    )
    ap.add_argument("--limit", type=int, help="load only the first N records (for quick tests)")
    ap.add_argument("--force", action="store_true", help="download again even if the file exists")
    ap.add_argument("--database-url", default=os.environ.get("LOCAL_DATABASE_URL", DEFAULT_URL))
    a = ap.parse_args()

    builds = ["GRCh38", "GRCh37"] if a.build == "both" else [a.build]
    if a.file and len(builds) > 1:
        sys.exit("--file needs --build GRCh38 or --build GRCh37")
    for build in builds:
        path = Path(a.file) if a.file else download(build, "data/clinvar", a.force)
        print(f"loading {build} from {path} ...", flush=True)
        n = load_build(a.database_url, path, build, a.limit)
        print(f"{build}: {n} variants in clinvar_local")


if __name__ == "__main__":
    main()

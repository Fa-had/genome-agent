"""Start the real api or worker with the fakes installed: python -m tests.e2e.serve api|worker.

Only docker-compose.e2e.yml uses this.
"""

import sys

import psycopg
import uvicorn

from app.core.config import settings
from tests.e2e import fake_ai, fake_sources
from worker import main as worker


def main(role: str) -> None:
    fake_ai.install()
    fake_sources.install()
    if role == "worker":
        worker.main()
        return
    with psycopg.connect(settings.database_url) as conn:
        fake_sources.load_clinvar(conn)
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main(sys.argv[1])

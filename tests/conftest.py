import os
from pathlib import Path

import pytest

from agents import pipeline
from app.core.config import settings
from tests.db_guard import app_databases, refusal
from tools import myvariant, vep

# Here, before any test is loaded, so that no test file can forget it.
if _url := os.environ.get("TEST_DATABASE_URL"):
    _env_file = Path(__file__).parents[1] / ".env"
    if _reason := refusal(_url, app_databases(_env_file, settings.database_url)):
        pytest.exit(f"Refusing to run: the tests empty tables. {_reason}", returncode=4)


@pytest.fixture
def offline_annotations(monkeypatch):
    monkeypatch.setattr(myvariant, "annotate", lambda ids, build: {})
    monkeypatch.setattr(vep, "annotate", lambda ids, build: {})
    monkeypatch.setattr(pipeline, "find_papers", lambda gene, rsid, hgvs: [])

    async def no_claims(*_args, **_kwargs):
        return []

    # Without this, a developer's .env would send these full pipeline runs to a live LLM.
    monkeypatch.setattr(pipeline, "explain_variant", no_claims)

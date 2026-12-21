import pytest

from agents import pipeline
from tools import myvariant, vep


@pytest.fixture
def offline_annotations(monkeypatch):
    monkeypatch.setattr(myvariant, "annotate", lambda ids, build: {})
    monkeypatch.setattr(vep, "annotate", lambda ids, build: {})
    monkeypatch.setattr(pipeline, "find_papers", lambda gene, rsid, hgvs: [])

    async def no_claims(*_args, **_kwargs):
        return []

    # Without this, a developer's .env would send these full pipeline runs to a live LLM.
    monkeypatch.setattr(pipeline, "explain_variant", no_claims)

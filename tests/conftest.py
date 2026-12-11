import pytest

from tools import myvariant, vep


@pytest.fixture
def offline_annotations(monkeypatch):
    monkeypatch.setattr(myvariant, "annotate", lambda ids, build: {})
    monkeypatch.setattr(vep, "annotate", lambda ids, build: {})

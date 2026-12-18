import pytest
from fastapi.testclient import TestClient

from app.api import health
from app.main import app

client = TestClient(app)


def test_health_ok(monkeypatch):
    monkeypatch.setattr(health, "check_db", lambda: True)
    monkeypatch.setattr(health, "check_uploads", lambda: True)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": True, "uploads": True}


def test_health_degraded_when_db_down(monkeypatch):
    monkeypatch.setattr(health, "check_db", lambda: False)
    monkeypatch.setattr(health, "check_uploads", lambda: True)
    r = client.get("/api/health")
    assert r.status_code == 503
    assert r.json()["status"] == "degraded"


def test_check_uploads_accepts_a_writable_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(health.settings, "upload_dir", str(tmp_path))
    assert health.check_uploads() is True


@pytest.mark.parametrize("problem", ["missing", "not_writable"])
def test_health_degraded_when_uploads_folder_is_unusable(problem, tmp_path, monkeypatch):
    folder = tmp_path / "uploads"
    if problem == "missing":
        # check_uploads creates a missing folder, so put a file where its parent should be.
        folder.write_text("not a folder")
        folder = folder / "jobs"
    else:
        # Faked because chmod does not stop root (Docker) or work on Windows folders.
        monkeypatch.setattr(health.os, "access", lambda *_: False)
    monkeypatch.setattr(health.settings, "upload_dir", str(folder))
    monkeypatch.setattr(health, "check_db", lambda: True)
    r = client.get("/api/health")
    assert r.status_code == 503
    assert r.json() == {"status": "degraded", "database": True, "uploads": False}

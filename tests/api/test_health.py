from fastapi.testclient import TestClient

import app.api.health as health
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

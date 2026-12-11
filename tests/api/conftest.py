"""API tests run against a real Postgres: set TEST_DATABASE_URL (see tests/integration)."""
import os

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from tests.helpers_vcf import COLS, HEADER_META, row

URL = os.environ.get("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
PASSWORD = "correct horse battery"
UPLOAD = {"no_patient_data": "true"}


@pytest.fixture()
def client(tmp_path, monkeypatch, offline_annotations):
    if not URL:
        pytest.skip("TEST_DATABASE_URL not set")
    monkeypatch.setattr(settings, "database_url", URL)
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "jwt_secret", "local-api-test-signing-key-32-bytes")
    os.environ["DATABASE_URL"] = URL
    command.upgrade(Config("alembic.ini"), "head")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("TRUNCATE users, jobs, job_events RESTART IDENTITY CASCADE")
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db():
    with psycopg.connect(URL, autocommit=True) as conn:
        yield conn


def make_client(email="a@example.com") -> TestClient:
    """A second, separate user (own cookie jar)."""
    c = TestClient(app)
    assert c.post("/api/auth/register", json={"email": email, "password": PASSWORD}).status_code == 201
    return c


@pytest.fixture()
def user(client):
    assert client.post("/api/auth/register", json={"email": "me@example.com", "password": PASSWORD}).status_code == 201
    return client


def vcf_bytes(n=3, extra_rows=()) -> bytes:
    rows = [row(pos=100 + i) for i in range(n)] + list(extra_rows)
    return ("\n".join([*HEADER_META, COLS, *rows]) + "\n").encode()


def upload(client, data: bytes, name="demo.vcf", **form):
    return client.post("/api/jobs", files={"file": (name, data, "text/plain")}, data={**UPLOAD, **form})

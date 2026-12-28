"""S-01: secrets only in .env. A failure names files or settings, never the text that was found."""

import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.main import app

ROOT = Path(__file__).parents[2]
SECRET_FILE = re.compile(r"(^|/)(\.env[^/]*|[^/]+\.(env|pem|key|p12|pfx)|id_(rsa|ecdsa|ed25519))$")
KEY = re.compile(
    rb"gsk_[A-Za-z0-9]{20}|sk-(or-|ant-|proj-)[A-Za-z0-9_-]{20}|AIza[A-Za-z0-9_-]{35}|AKIA[A-Z0-9]{16}"
    rb"|gh[pousr]_[A-Za-z0-9]{30}|github_pat_[A-Za-z0-9_]{30}|-----BEGIN [A-Z ]*PRIVATE KEY"
    rb"|(?i:bearer )[A-Za-z0-9._-]{20}|api_key\W{1,4}[0-9a-f]{36}"  # the last one is NCBI
    # A pasted .env line, for keys without a known start.
    rb"|(LLM_\d_API_KEY|NCBI_API_KEY|JWT_SECRET)[\"\x27]?[ \t]*[=:][ \t]*[\"\x27]?[A-Za-z0-9._-]{20}"
)
EXAMPLE = dict(
    line.split("=", 1) for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    if "=" in line and not line.startswith("#")
)
SECRETS = [name for name in EXAMPLE if re.search(r"(KEY|SECRET|PASSWORD|EMAIL|DATABASE_URL)$", name)]


def tracked() -> list[str]:
    # safe.directory: in a container the folder can belong to another user.
    command = ["git", "-c", "safe.directory=*", "ls-files", "-z"]
    names = subprocess.run(command, cwd=ROOT, capture_output=True, check=True).stdout.decode().split("\0")
    assert ".env.example" in names
    return [name for name in names if (ROOT / name).is_file()]


def secret_files(names) -> list[str]:
    return [name for name in names if SECRET_FILE.search(name) and name != ".env.example"]


def test_git_tracks_no_secret_files():
    assert secret_files(tracked()) == []
    bad = [".env", "frontend/.env.local", "prod.env", "certs/site.pem", "id_rsa"]
    assert secret_files([*bad, ".env.example", "app/env.py"]) == bad


def test_no_tracked_file_or_cassette_holds_a_key():
    names = tracked()
    skip = secret_files(names)  # the test above reports these; never open them
    assert [name for name in names if name not in skip and KEY.search((ROOT / name).read_bytes())] == []


@pytest.mark.parametrize("start, rest", [
    ("gsk_", "a1" * 26), ("sk-or-", "v1-" + "a1" * 32), ("AIza", "a1" * 18), ("AKIA", "A1" * 8),
    ("ghp_", "a1" * 18), ("-----BEGIN ", "RSA PRIVATE KEY"), ("Bearer ", "a1" * 20), ("api_key=", "a1" * 18),
    ("NCBI_API_KEY=", "a1" * 18), ("LLM_3_API_KEY: ", "aB3_" * 8), ("JWT_SECRET=", "aB3-" * 8),
])
def test_the_key_search_finds_each_kind(start, rest):  # in two parts, so this file is not a hit
    assert KEY.search((start + rest).encode())


def test_env_example_has_only_placeholders():
    assert {"JWT_SECRET", "NCBI_API_KEY", "LLM_1_API_KEY", "DATABASE_URL"} <= set(SECRETS)
    allowed = {"", "change-me", "genome", Settings.model_fields["database_url"].default}
    assert [name for name in SECRETS if EXAMPLE[name] not in allowed] == []
    assert EXAMPLE["JWT_SECRET"] == Settings.model_fields["jwt_secret"].default  # the refused value
    assert EXAMPLE["APP_ENV"] == Settings.model_fields["app_env"].default == ""


def test_frontend_code_names_no_secret():
    bad = re.compile("|".join([*SECRETS, r"NEXT_PUBLIC_\w*(KEY|SECRET|TOKEN|PASSWORD)"]).encode())
    names = [name for name in tracked() if name.startswith("frontend/")]
    skip = secret_files(names)
    assert names and [n for n in names if n not in skip and bad.search((ROOT / n).read_bytes())] == []


@pytest.mark.parametrize("secret, env, starts", [
    ("change-me", "", False), ("change-me", "production", False), (" ", "", False),
    ("change-me", "dev", True), ("a-long-random-value-for-this-test", "", True),
    ("x" * 31, "", False), ("x" * 31, "production", False), ("x" * 31 + " ", "", False),
    ("x" * 31, "dev", True), ("x" * 32, "", True),
])
def test_the_app_refuses_to_start_with_a_weak_jwt_secret(monkeypatch, secret, env, starts):
    monkeypatch.setattr(settings, "jwt_secret", secret)
    monkeypatch.setattr(settings, "app_env", env)
    if starts:
        with TestClient(app) as client:
            assert client.get("/api/openapi.json").status_code == 200
    else:
        with pytest.raises(RuntimeError, match="JWT_SECRET"), TestClient(app):
            pass


def test_a_short_jwt_secret_gets_a_clear_error_that_does_not_show_it():
    with pytest.raises(RuntimeError, match="too short.*at least 32 characters") as error:
        Settings(_env_file=None, app_env="", jwt_secret="short-value").check_jwt_secret()
    assert "short-value" not in str(error.value)

"""The guard that keeps tests from emptying a real database."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.db_guard import app_databases, refusal

SERVER = "postgresql://genome:hidden-pw@db.invalid:5432/"


@pytest.mark.parametrize("name", ["genome_test", "genome_e2e", "test", "e2e"])
def test_a_test_database_is_accepted(name):
    assert refusal(SERVER + name, {"genome"}) is None


@pytest.mark.parametrize("url", [
    SERVER + "genome", SERVER + "contest", SERVER + "test_genome", SERVER + "genome_test_old",
    SERVER, "host=db.invalid dbname=genome", "not a url",
])
def test_any_other_name_is_refused(url):
    reason = refusal(url, {"genome"})
    assert "does not end with _test or _e2e" in reason and "hidden-pw" not in reason


def test_the_apps_own_database_is_refused_even_with_a_test_name(tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"DATABASE_URL={SERVER}one_test\nPOSTGRES_DB=two_test\n")
    names = app_databases(env, SERVER + "three_test")
    assert names == {"one_test", "two_test", "three_test"}
    # Another address of the same server must not get around the check.
    for name in names:
        assert "app's own database" in refusal(f"postgresql://localhost/{name}", names)
    assert app_databases(tmp_path / "missing") == set()


def test_pytest_stops_before_any_test_runs():
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/unit/test_keys.py"],
        cwd=Path(__file__).parents[2], env={**os.environ, "TEST_DATABASE_URL": SERVER + "genome"},
        capture_output=True, text=True, timeout=120, check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 4 and "Refusing to run" in output
    assert "passed" not in output and "hidden-pw" not in output

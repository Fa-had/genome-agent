"""Keep the tests away from real data: many of them empty tables in TEST_DATABASE_URL."""

import re
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.conninfo import conninfo_to_dict

TEST_NAME = re.compile(r"(?:^|_)(?:test|e2e)$")


def _name(url: str) -> str:
    try:
        return str(conninfo_to_dict(url).get("dbname") or "")
    except psycopg.ProgrammingError:
        return ""


def app_databases(env_file: Path, *urls: str) -> set[str]:
    """The database names the app itself uses: from .env and from `urls`."""
    env = dotenv_values(env_file)
    names = {_name(url) for url in (env.get("DATABASE_URL"), *urls) if url}
    return (names | {env.get("POSTGRES_DB") or ""}) - {""}


def refusal(url: str, app_names: set[str]) -> str | None:
    """Why the tests must not use this database, or None. Never shows the URL: it has a password.

    Only names are compared, because one server has several addresses (postgres, localhost).
    """
    name = _name(url)
    if not TEST_NAME.search(name):
        return f"TEST_DATABASE_URL: the database name {name!r} does not end with _test or _e2e"
    if name in app_names:
        return f"TEST_DATABASE_URL: {name!r} is the app's own database (see .env)"
    return None

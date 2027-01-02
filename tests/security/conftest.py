"""The security tests that go through the API use the same fixtures as tests/api."""

from tests.api.conftest import client, db, user  # noqa: F401

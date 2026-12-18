import json
import socket
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def fixture_ai_answer():
    path = Path(__file__).parent / "fixtures" / "claim_answer.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    """Agent tests stub Python networking. Integration fixtures use local libpq."""
    def reject(*_args, **_kwargs):
        pytest.fail("Agent tests must use fixtures instead of network connections")

    monkeypatch.setattr(socket.socket, "connect", reject)
    monkeypatch.setattr(socket.socket, "connect_ex", reject)

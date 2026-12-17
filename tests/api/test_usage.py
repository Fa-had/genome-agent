from uuid import uuid4

from llm import client as llm
from tests.api.conftest import URL
from worker.store import JobStore


def test_usage_today_reads_the_llm_client_counter(user, monkeypatch):
    stamp = uuid4().hex
    used = llm.Provider(_env_file=None, name=f"{stamp}-a", daily_requests=10, daily_tokens=1000)
    unused = llm.Provider(_env_file=None, name=f"{stamp}-b")
    monkeypatch.setattr(llm, "_providers", lambda: iter([used, unused]))
    with JobStore(URL).connect() as conn:
        assert llm._reserve(conn, used, 300)
        assert llm._reserve(conn, used, 50)
    r = user.get("/api/usage/today")
    assert r.status_code == 200
    assert r.json() == {
        "providers": [
            {
                "provider": used.name,
                "requests": 2,
                "tokens": 350,
                "daily_requests": 10,
                "daily_tokens": 1000,
            },
            {
                "provider": unused.name,
                "requests": 0,
                "tokens": 0,
                "daily_requests": None,
                "daily_tokens": None,
            },
        ]
    }


def test_usage_today_with_no_providers_is_an_empty_list(user, monkeypatch):
    monkeypatch.setattr(llm, "_providers", lambda: iter([]))
    r = user.get("/api/usage/today")
    assert r.status_code == 200
    assert r.json() == {"providers": []}


def test_usage_today_is_503_when_llm_settings_are_invalid(user, monkeypatch):
    def bad_settings():
        raise llm.LLMError("LLM_1_BASE_URL must be an HTTPS API base URL")
        yield  # makes this a generator, like the real _providers

    monkeypatch.setattr(llm, "_providers", bad_settings)
    r = user.get("/api/usage/today")
    assert r.status_code == 503
    error = r.json()["error"]
    assert error["code"] == "LLM_CONFIG_INVALID"
    assert "LLM_1_BASE_URL" not in error["message"]


def test_usage_today_needs_login(client):
    r = client.get("/api/usage/today")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "NOT_AUTHENTICATED"

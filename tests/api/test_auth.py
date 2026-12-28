from concurrent.futures import ThreadPoolExecutor

import jwt

from app.core.config import settings
from tests.api.conftest import PASSWORD


def test_register_logs_in_and_me_returns_the_user(client):
    r = client.post("/api/auth/register", json={"email": "Me@Example.com", "password": PASSWORD})
    assert r.status_code == 201 and r.json()["email"] == "me@example.com"
    assert client.get("/api/auth/me").json() == r.json()


def test_login_sets_an_httponly_samesite_lax_cookie(client):
    client.post("/api/auth/register", json={"email": "a@b.co", "password": PASSWORD})
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": "A@B.co", "password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert (
        f"{settings.cookie_name}=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    )
    assert client.get("/api/auth/me").status_code == 200  # /api/auth/me returns the user


def test_password_is_stored_as_a_bcrypt_hash(client, db):
    client.post("/api/auth/register", json={"email": "a@b.co", "password": PASSWORD})
    stored = db.execute("SELECT password_hash FROM users").fetchone()[0]
    assert stored.startswith("$2") and PASSWORD not in stored


def test_wrong_password_and_unknown_email_give_the_same_error(client):
    client.post("/api/auth/register", json={"email": "a@b.co", "password": PASSWORD})
    client.cookies.clear()
    bad = client.post("/api/auth/login", json={"email": "a@b.co", "password": "wrong password!"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@b.co", "password": PASSWORD})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json() == unknown.json() and bad.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_me_without_a_cookie_is_401(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_logout_clears_the_cookie(user):
    assert user.post("/api/auth/logout").status_code == 204
    assert user.get("/api/auth/me").status_code == 401


def test_duplicate_email_is_409(client):
    body = {"email": "a@b.co", "password": PASSWORD}
    assert client.post("/api/auth/register", json=body).status_code == 201
    r = client.post("/api/auth/register", json={**body, "email": "A@B.CO"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "EMAIL_TAKEN"


def test_bad_email_or_password_is_rejected(client):
    for body in [
        {"email": "not-an-email", "password": PASSWORD},
        {"email": "a@b.co", "password": "short"},
        {"email": "a@b.co", "password": "x" * 73},
    ]:
        r = client.post("/api/auth/register", json=body)
        assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_forged_or_expired_tokens_are_refused(user):
    user.cookies.clear()
    forged = jwt.encode(
        {"sub": "00000000-0000-0000-0000-000000000000", "exp": 9999999999},
        "distinct-forged-token-test-signing-key",
        algorithm="HS256",
    )
    expired = jwt.encode(
        {"sub": "00000000-0000-0000-0000-000000000000", "exp": 1},
        settings.jwt_secret,
        algorithm="HS256",
    )
    for token in (forged, expired, "garbage"):
        user.cookies.set(settings.cookie_name, token)
        assert user.get("/api/auth/me").status_code == 401


def test_a_valid_token_for_a_deleted_user_is_refused(user, db):
    db.execute("DELETE FROM users")
    assert user.get("/api/auth/me").status_code == 401


def _login(client, email, password="wrong password!"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_wrong_passwords_are_limited_for_each_email(client, db):
    for email in ("limit@b.co", "free@b.co"):
        client.post("/api/auth/register", json={"email": email, "password": PASSWORD})
    assert [_login(client, "limit@b.co").status_code for _ in range(10)] == [401] * 10
    refused = _login(client, " LIMIT@b.co", PASSWORD)  # also the right one, or a guess would show
    error = refused.json()["error"]
    assert (refused.status_code, error["code"]) == (429, "RATE_LIMITED")
    assert error["message"] == "Too many wrong passwords. Try again in 15 minutes."
    assert _login(client, "free@b.co", PASSWORD).status_code == 200  # other accounts still work

    db.execute("UPDATE api_cache SET expires_at = now() - interval '1 second' WHERE key LIKE 'login:%'")
    assert _login(client, "limit@b.co", PASSWORD).status_code == 200
    assert db.execute("SELECT count(*) FROM api_cache WHERE key LIKE 'login:%'").fetchone()[0] == 0


def test_a_right_password_starts_the_count_again(client):
    client.post("/api/auth/register", json={"email": "again@b.co", "password": PASSWORD})
    for _ in range(3):
        assert [_login(client, "again@b.co").status_code for _ in range(9)] == [401] * 9
        assert _login(client, "again@b.co", PASSWORD).status_code == 200


def test_an_unknown_email_is_limited_too_and_not_by_parallel_tries(client):
    with ThreadPoolExecutor(8) as pool:
        codes = [r.status_code for r in pool.map(lambda _: _login(client, "nobody2@b.co"), range(14))]
    assert (codes.count(401), codes.count(429)) == (10, 4)

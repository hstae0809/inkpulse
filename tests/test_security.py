"""Defensive security test suite for InkPulse (SQLi, IDOR, CSRF token, auth, headers, rate limit)."""

from __future__ import annotations

import pytest

from app import create_app
from config import Config, TestConfig
from models import User, db
from routes.api import _ACCOUNT_LOGIN_FAILURES, _LOGIN_FAILURES, _REGISTER_ATTEMPTS


@pytest.fixture()
def app_instance():
    _LOGIN_FAILURES.clear()
    _ACCOUNT_LOGIN_FAILURES.clear()
    _REGISTER_ATTEMPTS.clear()
    return create_app(TestConfig)


def _register(client, username: str, password: str = "securepass123") -> tuple[dict, dict[str, str]]:
    res = client.post("/api/auth/register", json={"username": username, "password": password})
    assert res.status_code == 201
    data = res.get_json()
    headers = {"X-Workspace-Token": data["user"]["workspace_token"]}
    return data, headers


def test_sql_injection_payloads_safely_handled(app_instance) -> None:
    client = app_instance.test_client()
    _, _ = _register(client, "victim_user", "correct_pass1")

    # 1) SQLi attempt on login must fail with 401
    sqli_client = app_instance.test_client()
    for payload in ["' OR '1'='1", "victim_user'--", "' OR 1=1 --", '"; DROP TABLE users; --']:
        res = sqli_client.post(
            "/api/auth/login",
            json={"username": payload, "password": "wrong"},
        )
        assert res.status_code == 401

    # 2) Verify users table is intact after DROP TABLE payload
    ok_login = sqli_client.post(
        "/api/auth/login",
        json={"username": "victim_user", "password": "correct_pass1"},
    )
    assert ok_login.status_code == 200


def test_strict_confidentiality_and_idor_blocking(app_instance) -> None:
    client_a = app_instance.test_client()
    client_b = app_instance.test_client()

    a_data, a_hdrs = _register(client_a, "alice")
    b_data, b_hdrs = _register(client_b, "bob")

    # Alice creates a secret project and writes secret content
    p_res = client_a.post("/api/projects", json={"title": "Alice Secret Novel"}, headers=a_hdrs)
    assert p_res.status_code == 201
    a_proj_id = p_res.get_json()["id"]
    a_ep_id = p_res.get_json()["episodes"][0]["id"]
    client_a.put(
        f"/api/episodes/{a_ep_id}",
        json={"content": "TOP SECRET PLOT"},
        headers=a_hdrs,
    )

    # Bob tries to visit Alice's workspace URL directly -> redirected to Bob's own workspace!
    ws_hijack = client_b.get(a_data["workspace_url"], follow_redirects=False)
    assert ws_hijack.status_code == 302
    assert b_data["user"]["workspace_token"] in ws_hijack.headers["Location"]

    # Bob tries to read/edit/delete Alice's episode & project via API -> blocked (404)
    assert client_b.get(f"/api/episodes/{a_ep_id}", headers=b_hdrs).status_code == 404
    assert client_b.put(f"/api/episodes/{a_ep_id}", json={"content": "pwn"}, headers=b_hdrs).status_code == 404
    assert client_b.delete(f"/api/episodes/{a_ep_id}", headers=b_hdrs).status_code == 404
    assert client_b.put(f"/api/projects/{a_proj_id}", json={"title": "pwn"}, headers=b_hdrs).status_code == 404
    assert client_b.delete(f"/api/projects/{a_proj_id}", headers=b_hdrs).status_code == 404

    # Bob tries forging Alice's X-Workspace-Token header while logged in as Bob -> rejected (401)
    assert client_b.get("/api/projects", headers=a_hdrs).status_code == 401
    assert client_b.post("/api/projects", json={"title": "x"}, headers=a_hdrs).status_code == 401


def test_csrf_token_required_and_unauthenticated_blocked(app_instance) -> None:
    anon = app_instance.test_client()
    assert anon.get("/api/projects").status_code == 401
    assert anon.get("/api/schedules").status_code == 401
    assert anon.get("/api/feedbacks").status_code == 401
    assert anon.post("/api/feedbacks", json={"content": "spam"}).status_code == 401
    assert anon.post("/api/spellcheck", json={"text": "되요"}).status_code == 401

    # Logged-in mutation WITHOUT X-Workspace-Token header must fail (CSRF defense)
    client = app_instance.test_client()
    _, hdrs = _register(client, "csrf_user")
    assert client.post("/api/projects", json={"title": "no-token"}).status_code == 401
    assert client.post("/api/projects", json={"title": "with-token"}, headers=hdrs).status_code == 201


def test_security_headers_and_secret_key_strength(app_instance) -> None:
    client = app_instance.test_client()
    res = client.get("/")
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "no-referrer"

    # Production Config must NOT use a short/public hardcoded key
    assert len(Config.SECRET_KEY) >= 32
    assert Config.SECRET_KEY != "dev-inkpulse-secret-key"
    assert Config.SESSION_COOKIE_HTTPONLY is True
    assert Config.SESSION_COOKIE_SAMESITE == "Lax"


def test_login_brute_force_rate_limit(app_instance) -> None:
    client = app_instance.test_client()
    _register(client, "target_user", "realpass123")

    attacker = app_instance.test_client()
    # Even if attacker spoofs X-Forwarded-For on every request, per-account 5-attempt lockout blocks them
    for idx in range(5):
        r = attacker.post(
            "/api/auth/login",
            json={"username": "target_user", "password": "wrong"},
            headers={"X-Forwarded-For": f"203.0.113.{idx + 1}"},
        )
        assert r.status_code == 401

    blocked = attacker.post(
        "/api/auth/login",
        json={"username": "target_user", "password": "wrong"},
        headers={"X-Forwarded-For": "203.0.113.99"},
    )
    assert blocked.status_code == 429
    assert int(blocked.headers.get("Retry-After", "0")) > 0


def test_password_policy_and_legacy_login_compat(app_instance) -> None:
    client = app_instance.test_client()
    # Weak passwords rejected on new registration
    assert client.post("/api/auth/register", json={"username": "weak1", "password": "1234"}).status_code == 400
    assert client.post("/api/auth/register", json={"username": "weak2", "password": "abcdefgh"}).status_code == 400
    assert client.post("/api/auth/register", json={"username": "weak3", "password": "12345678"}).status_code == 400
    assert client.post("/api/auth/register", json={"username": "strong1", "password": "writer2026"}).status_code == 201

    # Existing legacy 4-char account can still log in seamlessly
    with app_instance.app_context():
        legacy = User(username="legacy_family")
        legacy.set_password("1234")
        db.session.add(legacy)
        db.session.commit()

    login_res = client.post("/api/auth/login", json={"username": "legacy_family", "password": "1234"})
    assert login_res.status_code == 200


def test_https_enforces_secure_cookie_hsts_and_csp(app_instance) -> None:
    client = app_instance.test_client()
    res = client.post(
        "/api/auth/register",
        json={"username": "https_writer", "password": "securepass123"},
        headers={"X-Forwarded-Proto": "https"},
    )
    assert res.status_code == 201
    cookies = res.headers.getlist("Set-Cookie")
    assert cookies and all("secure" in c.lower() and "httponly" in c.lower() for c in cookies)
    assert "max-age=31536000" in res.headers.get("Strict-Transport-Security", "")
    assert "frame-ancestors 'none'" in res.headers.get("Content-Security-Policy", "")

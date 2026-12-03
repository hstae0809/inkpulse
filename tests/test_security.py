"""Defensive security test suite for InkPulse (SQLi, IDOR, CSRF token, auth, headers, rate limit)."""

from __future__ import annotations

import pytest

from app import create_app
from config import Config, TestConfig
from routes.api import _LOGIN_FAILURES


@pytest.fixture()
def app_instance():
    _LOGIN_FAILURES.clear()
    return create_app(TestConfig)


def _register(client, username: str, password: str = "securepass123") -> tuple[dict, dict[str, str]]:
    res = client.post("/api/auth/register", json={"username": username, "password": password})
    assert res.status_code == 201
    data = res.get_json()
    headers = {"X-Workspace-Token": data["user"]["workspace_token"]}
    return data, headers


def test_sql_injection_payloads_safely_handled(app_instance) -> None:
    client = app_instance.test_client()
    _, _ = _register(client, "victim_user", "correct_password")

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
        json={"username": "victim_user", "password": "correct_password"},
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
    for _ in range(15):
        r = attacker.post("/api/auth/login", json={"username": "target_user", "password": "wrong"})
        assert r.status_code == 401

    blocked = attacker.post("/api/auth/login", json={"username": "target_user", "password": "wrong"})
    assert blocked.status_code == 429

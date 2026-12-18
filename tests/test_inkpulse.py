"""Unit and API integration tests for InkPulse (Auth, Token Isolation, Weekly Schedules, Spellcheck v2)."""

from __future__ import annotations

import pytest

from app import create_app
from config import TestConfig
from routes.api import (
    _ACCOUNT_LOGIN_FAILURES,
    _LOGIN_FAILURES,
    _REGISTER_ATTEMPTS,
    _SPELLCHECK_CALLS,
)
from services.spellcheck_service import RuleBasedKoreanSpellChecker, SpellCheckService


@pytest.fixture()
def app_instance():
    _LOGIN_FAILURES.clear()
    _ACCOUNT_LOGIN_FAILURES.clear()
    _REGISTER_ATTEMPTS.clear()
    _SPELLCHECK_CALLS.clear()
    return create_app(TestConfig)


@pytest.fixture()
def client(app_instance):
    with app_instance.test_client() as test_client:
        yield test_client


def _register_and_login(test_client, username: str, password: str = "pass1234") -> tuple[dict, dict[str, str]]:
    res = test_client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
    )
    assert res.status_code == 201
    data = res.get_json()
    return data, {"X-Workspace-Token": data["user"]["workspace_token"]}


def test_landing_auth_page_and_token_isolation(app_instance) -> None:
    client_a = app_instance.test_client()
    client_b = app_instance.test_client()

    # Unauthenticated "/" renders Login landing page
    landing = client_a.get("/")
    assert landing.status_code == 200
    assert "로그인" in landing.get_data(as_text=True)

    # Register two distinct users with unique workspace tokens
    a_data, a_hdrs = _register_and_login(client_a, "writer_a")
    b_data, b_hdrs = _register_and_login(client_b, "writer_b")
    assert a_data["user"]["workspace_token"] != b_data["user"]["workspace_token"]

    # User A creates a private project (no title -> auto-named)
    p_res = client_a.post("/api/projects", json={}, headers=a_hdrs)
    assert p_res.status_code == 201
    a_proj = p_res.get_json()
    assert a_proj["title"].startswith("새 작품")
    a_ep_id = a_proj["episodes"][0]["id"]

    # User B cannot see or access User A's project or episode
    b_projects = client_b.get("/api/projects", headers=b_hdrs).get_json()
    assert all(p["id"] != a_proj["id"] for p in b_projects)
    assert client_b.get(f"/api/episodes/{a_ep_id}", headers=b_hdrs).status_code == 404
    assert client_b.put(f"/api/projects/{a_proj['id']}", json={"title": "hacked"}, headers=b_hdrs).status_code == 404

    # Personal workspace page loads for owning user
    ws_res = client_a.get(a_data["workspace_url"])
    assert ws_res.status_code == 200
    assert "writer_a" in ws_res.get_data(as_text=True)


def test_default_presets_and_crud(client) -> None:
    _, hdrs = _register_and_login(client, "preset_tester")

    res = client.get("/api/presets")
    assert res.status_code == 200
    names = {p["name"] for p in res.get_json()}
    assert {"문피아", "네이버 시리즈", "카카오페이지", "노벨피아", "조아라"}.issubset(names)

    create_res = client.post(
        "/api/presets",
        json={"name": "리디북스", "min_chars": 4500, "recommended_chars": 5200},
        headers=hdrs,
    )
    assert create_res.status_code == 201
    created = create_res.get_json()

    upd_res = client.put(
        f"/api/presets/{created['id']}",
        json={"min_chars": 4800, "recommended_chars": 5400},
        headers=hdrs,
    )
    assert upd_res.status_code == 200
    assert upd_res.get_json()["min_chars"] == 4800

    assert client.delete(f"/api/presets/{created['id']}", headers=hdrs).status_code == 200


def test_weekly_schedule_and_episode_crud(client) -> None:
    _, hdrs = _register_and_login(client, "sched_tester")

    p_res = client.post("/api/projects", json={"title": "주간 연재작"}, headers=hdrs)
    assert p_res.status_code == 201
    proj = p_res.get_json()
    ep1_id = proj["episodes"][0]["id"]

    # Set weekly schedule: Mon/Wed/Fri at 21:00
    upd_proj = client.put(
        f"/api/projects/{proj['id']}",
        json={"schedule_days": [0, 2, 4], "schedule_time": "21:00"},
        headers=hdrs,
    )
    assert upd_proj.status_code == 200
    assert upd_proj.get_json()["schedule_days"] == [0, 2, 4]
    assert upd_proj.get_json()["schedule_time"] == "21:00"

    sched_res = client.get("/api/schedules", headers=hdrs).get_json()
    assert any(
        w["project_id"] == proj["id"] and w["schedule_time"] == "21:00"
        for w in sched_res["weekly"]
    )

    # Update episode content & delete project
    upd_ep = client.put(
        f"/api/episodes/{ep1_id}",
        json={"title": "1화. 시작", "content": "테스트 본문입니다."},
        headers=hdrs,
    )
    assert upd_ep.status_code == 200
    assert upd_ep.get_json()["char_count"] == len("테스트 본문입니다.")
    assert client.delete(f"/api/projects/{proj['id']}", headers=hdrs).status_code == 200


def test_spellcheck_v2_rules_and_api(client) -> None:
    _, hdrs = _register_and_login(client, "spell_tester")
    sample = (
        "말이 안되요? 웬지  햇다. 할수있어! 것같아. 하던지 말던지 않 먹겠다.... "
        "몇일 뒤에 할께. 가르키다."
    )
    service = SpellCheckService(RuleBasedKoreanSpellChecker())
    result = service.inspect(sample)
    suggestions = {i["original"]: i["suggestion"] for i in result["issues"]}

    assert suggestions["안되요"] == "안 돼요"
    assert suggestions["웬지"] == "왠지"
    assert suggestions["  "] == " "
    assert suggestions["햇다"] == "했다"
    assert suggestions["할수있"] == "할 수 있"
    assert suggestions["것같"] == "것 같"
    assert suggestions["하던지 말던지"] == "하든지 말든지"
    assert suggestions["않 먹"] == "안 먹"
    assert suggestions["...."] == "..."
    assert suggestions["몇일"] == "며칠"
    assert suggestions["할께"] == "할게"
    assert suggestions["가르키다"] == "가리키다"

    api_res = client.post("/api/spellcheck", json={"text": sample}, headers=hdrs)
    assert api_res.status_code == 200
    body = api_res.get_json()
    assert body["provider"] == "rule-based-ko-v2"
    assert body["issue_count"] >= 12


def test_feedback_crud(client) -> None:
    _, hdrs = _register_and_login(client, "당고")
    create_res = client.post(
        "/api/feedbacks",
        json={"category": "기능 제안", "content": "요일 체크 예약 좋아요!"},
        headers=hdrs,
    )
    assert create_res.status_code == 201
    fb = create_res.get_json()
    assert fb["author"] == "당고"

    upd_res = client.put(f"/api/feedbacks/{fb['id']}", json={"status": "done"}, headers=hdrs)
    assert upd_res.status_code == 200
    assert upd_res.get_json()["status"] == "done"

    assert client.delete(f"/api/feedbacks/{fb['id']}", headers=hdrs).status_code == 200

"""Unit and API integration tests for InkPulse."""

from __future__ import annotations

import pytest

from app import create_app
from config import TestConfig
from services.spellcheck_service import RuleBasedKoreanSpellChecker, SpellCheckService


@pytest.fixture()
def client():
    app = create_app(TestConfig)
    with app.test_client() as test_client:
        yield test_client


def test_default_presets_seeded_and_crud(client) -> None:
    res = client.get("/api/presets")
    assert res.status_code == 200
    presets = res.get_json()
    names = {p["name"] for p in presets}
    assert {"문피아", "네이버 시리즈", "카카오페이지", "노벨피아", "조아라"}.issubset(names)

    # Create custom preset
    create_res = client.post(
        "/api/presets",
        json={"name": "리디북스", "min_chars": 4500, "recommended_chars": 5200},
    )
    assert create_res.status_code == 201
    created = create_res.get_json()
    assert created["name"] == "리디북스"

    # Update preset
    upd_res = client.put(
        f"/api/presets/{created['id']}",
        json={"min_chars": 4800, "recommended_chars": 5400},
    )
    assert upd_res.status_code == 200
    assert upd_res.get_json()["min_chars"] == 4800

    # Delete preset
    del_res = client.delete(f"/api/presets/{created['id']}")
    assert del_res.status_code == 200


def test_project_episode_crud_and_schedules(client) -> None:
    # Create project (automatically creates Episode 1)
    p_res = client.post("/api/projects", json={"title": "테스트 판타지"})
    assert p_res.status_code == 201
    proj = p_res.get_json()
    assert proj["title"] == "테스트 판타지"
    assert len(proj["episodes"]) == 1
    ep1_id = proj["episodes"][0]["id"]

    # Update episode content & scheduled_at
    upd_res = client.put(
        f"/api/episodes/{ep1_id}",
        json={
            "title": "1화. 시작",
            "content": "첫 번째 문장입니다.\n두 번째 문장입니다.",
            "scheduled_at": "2026-12-31T21:00",
        },
    )
    assert upd_res.status_code == 200
    ep1 = upd_res.get_json()
    assert ep1["scheduled_at"] == "2026-12-31T21:00"
    assert ep1["char_count"] == len("첫 번째 문장입니다.\n두 번째 문장입니다.")

    # Schedules endpoint returns upcoming scheduled episode
    sched_res = client.get("/api/schedules")
    assert sched_res.status_code == 200
    schedules = sched_res.get_json()
    assert any(s["episode_id"] == ep1_id for s in schedules)

    # Create second episode & delete project (cascade)
    ep2_res = client.post(f"/api/projects/{proj['id']}/episodes", json={"title": "2화. 전개"})
    assert ep2_res.status_code == 201
    assert ep2_res.get_json()["episode_number"] == 2

    del_res = client.delete(f"/api/projects/{proj['id']}")
    assert del_res.status_code == 200
    assert client.get(f"/api/episodes/{ep1_id}").status_code == 404


def test_spellcheck_service_and_api(client) -> None:
    sample = "말이 되요? 웬지  안되. 하던지 말던지 않 먹겠다.... 몇일 뒤에 할께."
    service = SpellCheckService(RuleBasedKoreanSpellChecker())
    result = service.inspect(sample)
    suggestions = {i["original"]: i["suggestion"] for i in result["issues"]}

    assert suggestions["되요"] == "돼요"
    assert suggestions["웬지"] == "왠지"
    assert suggestions["  "] == " "
    assert suggestions["안되"] == "안 돼"
    assert suggestions["하던지 말던지"] == "하든지 말든지"
    assert suggestions["않 먹"] == "안 먹"
    assert suggestions["...."] == "..."
    assert suggestions["몇일"] == "며칠"
    assert suggestions["할께"] == "할게"

    api_res = client.post("/api/spellcheck", json={"text": sample})
    assert api_res.status_code == 200
    body = api_res.get_json()
    assert body["provider"] == "rule-based-ko-v1"
    assert body["issue_count"] >= 9


def test_index_page_renders(client) -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "InkPulse" in res.get_data(as_text=True)


def test_feedback_crud(client) -> None:
    create_res = client.post(
        "/api/feedbacks",
        json={
            "author": "여동생",
            "category": "기능 제안",
            "content": "글꼴 크기 조절 버튼이 있으면 좋겠어요!",
            "episode_context": "1화. 시작",
        },
    )
    assert create_res.status_code == 201
    fb = create_res.get_json()
    assert fb["author"] == "여동생"
    assert fb["status"] == "open"

    list_res = client.get("/api/feedbacks")
    assert list_res.status_code == 200
    assert any(item["id"] == fb["id"] for item in list_res.get_json())

    upd_res = client.put(f"/api/feedbacks/{fb['id']}", json={"status": "done"})
    assert upd_res.status_code == 200
    assert upd_res.get_json()["status"] == "done"

    del_res = client.delete(f"/api/feedbacks/{fb['id']}")
    assert del_res.status_code == 200

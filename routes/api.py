"""REST API blueprint for projects, episodes, platform presets, spellcheck, and schedules."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from models import Episode, Feedback, PlatformPreset, Project, db
from services.spellcheck_service import SpellCheckService

api_bp = Blueprint("api", __name__, url_prefix="/api")
spellcheck_service = SpellCheckService()


# --- Projects CRUD ---


@api_bp.route("/projects", methods=["GET"])
def list_projects():
    projects = Project.query.order_by(Project.updated_at.desc(), Project.id.asc()).all()
    return jsonify([p.to_dict(include_episodes=True) for p in projects])


@api_bp.route("/projects", methods=["POST"])
def create_project():
    data = request.get_json(silent=True) or {}
    title = str(data.get("title", "")).strip()
    if not title:
        return jsonify({"error": "작품 제목을 입력해 주세요."}), 400

    default_platform_id = data.get("default_platform_id")
    if default_platform_id is None:
        first_preset = PlatformPreset.query.order_by(PlatformPreset.id.asc()).first()
        default_platform_id = first_preset.id if first_preset else None

    project = Project(
        title=title,
        description=str(data.get("description", "")).strip(),
        default_platform_id=default_platform_id,
    )
    db.session.add(project)
    db.session.flush()

    # Create an initial Episode 1 so the author can start writing right away
    first_ep = Episode(
        project_id=project.id,
        episode_number=1,
        title="1화. 제목 없음",
        content="",
    )
    db.session.add(first_ep)
    db.session.commit()

    return jsonify(project.to_dict(include_episodes=True)), 201


@api_bp.route("/projects/<int:project_id>", methods=["PUT"])
def update_project(project_id: int):
    project = db.session.get(Project, project_id)
    if project is None:
        return jsonify({"error": "작품을 찾을 수 없습니다."}), 404

    data = request.get_json(silent=True) or {}
    if "title" in data:
        title = str(data["title"]).strip()
        if not title:
            return jsonify({"error": "작품 제목은 비워둘 수 없습니다."}), 400
        project.title = title
    if "description" in data:
        project.description = str(data["description"]).strip()
    if "default_platform_id" in data:
        project.default_platform_id = data["default_platform_id"]

    db.session.commit()
    return jsonify(project.to_dict(include_episodes=True))


@api_bp.route("/projects/<int:project_id>", methods=["DELETE"])
def delete_project(project_id: int):
    project = db.session.get(Project, project_id)
    if project is None:
        return jsonify({"error": "작품을 찾을 수 없습니다."}), 404

    db.session.delete(project)
    db.session.commit()
    return jsonify({"deleted": True, "id": project_id})


# --- Episodes CRUD ---


@api_bp.route("/projects/<int:project_id>/episodes", methods=["POST"])
def create_episode(project_id: int):
    project = db.session.get(Project, project_id)
    if project is None:
        return jsonify({"error": "작품을 찾을 수 없습니다."}), 404

    data = request.get_json(silent=True) or {}
    next_num = (
        max((ep.episode_number for ep in project.episodes), default=0) + 1
    )
    episode_number = int(data.get("episode_number") or next_num)
    title = str(data.get("title", "")).strip() or f"{episode_number}화. 제목 없음"

    episode = Episode(
        project_id=project_id,
        episode_number=episode_number,
        title=title,
        content=str(data.get("content", "")),
        scheduled_at=data.get("scheduled_at") or None,
    )
    db.session.add(episode)
    db.session.commit()
    return jsonify(episode.to_dict()), 201


@api_bp.route("/episodes/<int:episode_id>", methods=["GET"])
def get_episode(episode_id: int):
    episode = db.session.get(Episode, episode_id)
    if episode is None:
        return jsonify({"error": "회차를 찾을 수 없습니다."}), 404
    return jsonify(episode.to_dict())


@api_bp.route("/episodes/<int:episode_id>", methods=["PUT"])
def update_episode(episode_id: int):
    episode = db.session.get(Episode, episode_id)
    if episode is None:
        return jsonify({"error": "회차를 찾을 수 없습니다."}), 404

    data = request.get_json(silent=True) or {}
    if "title" in data:
        title = str(data["title"]).strip()
        if title:
            episode.title = title
    if "episode_number" in data and data["episode_number"] is not None:
        episode.episode_number = int(data["episode_number"])
    if "content" in data:
        episode.content = str(data["content"])
    if "scheduled_at" in data:
        raw_sched = data["scheduled_at"]
        episode.scheduled_at = str(raw_sched).strip() if raw_sched else None

    db.session.commit()
    return jsonify(episode.to_dict())


@api_bp.route("/episodes/<int:episode_id>", methods=["DELETE"])
def delete_episode(episode_id: int):
    episode = db.session.get(Episode, episode_id)
    if episode is None:
        return jsonify({"error": "회차를 찾을 수 없습니다."}), 404

    db.session.delete(episode)
    db.session.commit()
    return jsonify({"deleted": True, "id": episode_id})


# --- Platform Presets CRUD ---


@api_bp.route("/presets", methods=["GET"])
def list_presets():
    presets = PlatformPreset.query.order_by(PlatformPreset.id.asc()).all()
    return jsonify([p.to_dict() for p in presets])


@api_bp.route("/presets", methods=["POST"])
def create_preset():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    if not name:
        return jsonify({"error": "플랫폼 이름을 입력해 주세요."}), 400
    if PlatformPreset.query.filter_by(name=name).first():
        return jsonify({"error": "이미 동일한 이름의 플랫폼 프리셋이 존재합니다."}), 409

    try:
        min_chars = int(data.get("min_chars", 5000))
        rec_chars = int(data.get("recommended_chars", 5500))
    except (TypeError, ValueError):
        return jsonify({"error": "최소/권장 글자수는 숫자로 입력해 주세요."}), 400

    if min_chars <= 0 or rec_chars < min_chars:
        return jsonify({"error": "권장 글자수는 최소 글자수 이상이어야 합니다."}), 400

    preset = PlatformPreset(
        name=name,
        min_chars=min_chars,
        recommended_chars=rec_chars,
        is_default=False,
    )
    db.session.add(preset)
    db.session.commit()
    return jsonify(preset.to_dict()), 201


@api_bp.route("/presets/<int:preset_id>", methods=["PUT"])
def update_preset(preset_id: int):
    preset = db.session.get(PlatformPreset, preset_id)
    if preset is None:
        return jsonify({"error": "프리셋을 찾을 수 없습니다."}), 404

    data = request.get_json(silent=True) or {}
    if "name" in data:
        name = str(data["name"]).strip()
        if not name:
            return jsonify({"error": "플랫폼 이름은 비워둘 수 없습니다."}), 400
        dup = PlatformPreset.query.filter(
            PlatformPreset.name == name, PlatformPreset.id != preset_id
        ).first()
        if dup:
            return jsonify({"error": "이미 동일한 이름의 플랫폼 프리셋이 존재합니다."}), 409
        preset.name = name

    min_chars = int(data.get("min_chars", preset.min_chars))
    rec_chars = int(data.get("recommended_chars", preset.recommended_chars))
    if min_chars <= 0 or rec_chars < min_chars:
        return jsonify({"error": "권장 글자수는 최소 글자수 이상이어야 합니다."}), 400

    preset.min_chars = min_chars
    preset.recommended_chars = rec_chars
    db.session.commit()
    return jsonify(preset.to_dict())


@api_bp.route("/presets/<int:preset_id>", methods=["DELETE"])
def delete_preset(preset_id: int):
    preset = db.session.get(PlatformPreset, preset_id)
    if preset is None:
        return jsonify({"error": "프리셋을 찾을 수 없습니다."}), 404
    if PlatformPreset.query.count() <= 1:
        return jsonify({"error": "최소 1개의 플랫폼 프리셋은 유지해야 합니다."}), 400

    db.session.delete(preset)
    db.session.commit()
    return jsonify({"deleted": True, "id": preset_id})


# --- Spellcheck & Style Check ---


@api_bp.route("/spellcheck", methods=["POST"])
def run_spellcheck():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text", ""))
    result = spellcheck_service.inspect(text)
    return jsonify(result)


# --- Upcoming Upload Schedules ---


@api_bp.route("/schedules", methods=["GET"])
def list_schedules():
    episodes = (
        Episode.query.filter(Episode.scheduled_at.isnot(None), Episode.scheduled_at != "")
        .order_by(Episode.scheduled_at.asc())
        .all()
    )
    payload = []
    for ep in episodes:
        payload.append(
            {
                "episode_id": ep.id,
                "project_id": ep.project_id,
                "project_title": ep.project.title if ep.project else "",
                "episode_title": ep.title,
                "scheduled_at": ep.scheduled_at,
            }
        )
    return jsonify(payload)


# --- User Feedback Collection CRUD ---


@api_bp.route("/feedbacks", methods=["GET"])
def list_feedbacks():
    items = Feedback.query.order_by(Feedback.created_at.desc(), Feedback.id.desc()).all()
    return jsonify([f.to_dict() for f in items])


@api_bp.route("/feedbacks", methods=["POST"])
def create_feedback():
    data = request.get_json(silent=True) or {}
    content = str(data.get("content", "")).strip()
    if not content:
        return jsonify({"error": "피드백 내용을 입력해 주세요."}), 400

    author = str(data.get("author", "")).strip() or "익명"
    category = str(data.get("category", "")).strip() or "기능 제안"
    episode_context = str(data.get("episode_context", "")).strip()[:150]

    fb = Feedback(
        author=author[:60],
        category=category[:40],
        content=content,
        status="open",
        episode_context=episode_context,
    )
    db.session.add(fb)
    db.session.commit()
    return jsonify(fb.to_dict()), 201


@api_bp.route("/feedbacks/<int:feedback_id>", methods=["PUT"])
def update_feedback(feedback_id: int):
    fb = db.session.get(Feedback, feedback_id)
    if fb is None:
        return jsonify({"error": "피드백을 찾을 수 없습니다."}), 404

    data = request.get_json(silent=True) or {}
    if "status" in data and data["status"] in ("open", "done"):
        fb.status = data["status"]
    db.session.commit()
    return jsonify(fb.to_dict())


@api_bp.route("/feedbacks/<int:feedback_id>", methods=["DELETE"])
def delete_feedback(feedback_id: int):
    fb = db.session.get(Feedback, feedback_id)
    if fb is None:
        return jsonify({"error": "피드백을 찾을 수 없습니다."}), 404

    db.session.delete(fb)
    db.session.commit()
    return jsonify({"deleted": True, "id": feedback_id})

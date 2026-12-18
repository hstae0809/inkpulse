"""REST API blueprint with token-based user isolation, weekly schedules, spellcheck, and feedback."""

from __future__ import annotations

import hmac
import re
import secrets
import time
from collections import defaultdict

from flask import Blueprint, jsonify, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from models import (
    Episode,
    Feedback,
    PlatformPreset,
    Project,
    User,
    db,
    seed_user_welcome_project,
)
from services.spellcheck_service import AISecurityGuard, SpellCheckService

api_bp = Blueprint("api", __name__, url_prefix="/api")
spellcheck_service = SpellCheckService()
_DUMMY_PASSWORD_HASH = generate_password_hash("inkpulse-dummy-timing-guard")

# In-memory brute-force protection:
# - Per-account: max 5 failed login attempts per 5 minutes (prevents X-Forwarded-For spoofing bypass)
# - Per-IP: max 10 failed login attempts per 5 minutes
# - Per-IP register: max 10 registrations per 10 minutes
_LOGIN_FAILURES: dict[str, list[float]] = defaultdict(list)
_ACCOUNT_LOGIN_FAILURES: dict[str, list[float]] = defaultdict(list)
_REGISTER_ATTEMPTS: dict[str, list[float]] = defaultdict(list)
_SPELLCHECK_CALLS: dict[str, list[float]] = defaultdict(list)
_LOGIN_WINDOW_SEC = 300.0
_LOGIN_MAX_IP_FAILURES = 10
_LOGIN_MAX_ACCOUNT_FAILURES = 5
_REGISTER_WINDOW_SEC = 600.0
_REGISTER_MAX_ATTEMPTS = 10
_SPELLCHECK_WINDOW_SEC = 60.0
_SPELLCHECK_MAX_CALLS = 30


def _client_ip() -> str:
    # Prefer direct remote_addr (proxy-safe; avoids spoofed leading X-Forwarded-For values)
    remote = (request.remote_addr or "").strip()
    if remote and remote not in ("127.0.0.1", "::1"):
        return remote
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        # Use the right-most proxy-appended IP rather than client-spoofable left-most IP
        return forwarded.split(",")[-1].strip()
    return remote or "unknown"


def _prune_window(bucket: dict[str, list[float]], key: str, window_sec: float) -> list[float]:
    now = time.monotonic()
    recent = [ts for ts in bucket.get(key, []) if now - ts < window_sec]
    bucket[key] = recent
    return recent


def _login_retry_after(ip: str, username: str) -> int:
    now = time.monotonic()
    ip_recent = _prune_window(_LOGIN_FAILURES, ip, _LOGIN_WINDOW_SEC)
    user_key = username.lower()
    acct_recent = _prune_window(_ACCOUNT_LOGIN_FAILURES, user_key, _LOGIN_WINDOW_SEC) if user_key else []
    wait_sec = 0.0
    if len(ip_recent) >= _LOGIN_MAX_IP_FAILURES:
        wait_sec = max(wait_sec, _LOGIN_WINDOW_SEC - (now - ip_recent[0]))
    if user_key and len(acct_recent) >= _LOGIN_MAX_ACCOUNT_FAILURES:
        wait_sec = max(wait_sec, _LOGIN_WINDOW_SEC - (now - acct_recent[0]))
    return int(wait_sec) + 1 if wait_sec > 0 else 0


def _record_login_failure(ip: str, username: str) -> None:
    now = time.monotonic()
    _LOGIN_FAILURES[ip].append(now)
    if username:
        _ACCOUNT_LOGIN_FAILURES[username.lower()].append(now)


def _clear_login_failures(ip: str, username: str) -> None:
    _LOGIN_FAILURES.pop(ip, None)
    if username:
        _ACCOUNT_LOGIN_FAILURES.pop(username.lower(), None)


def _is_strong_new_password(password: str) -> bool:
    return (
        len(password) >= 8
        and bool(re.search(r"[A-Za-z]", password))
        and bool(re.search(r"\d", password))
    )


def _current_user(require_csrf_token: bool = False) -> User | None:
    uid = session.get("user_id")
    sess_token = session.get("workspace_token")
    if not uid or not sess_token:
        return None
    user = db.session.get(User, uid)
    if user is None or not hmac.compare_digest(user.workspace_token, str(sess_token)):
        return None

    header_token = request.headers.get("X-Workspace-Token", "")
    if require_csrf_token:
        if not header_token or not hmac.compare_digest(header_token, user.workspace_token):
            return None
    elif header_token and not hmac.compare_digest(header_token, user.workspace_token):
        return None
    return user


def _require_user():
    is_mutation = request.method in ("POST", "PUT", "DELETE", "PATCH")
    user = _current_user(require_csrf_token=is_mutation)
    if user is None:
        return None, (jsonify({"error": "인증이 필요하거나 보안 토큰이 일치하지 않습니다."}), 401)
    return user, None


# --- Authentication & Personal Workspace Token ---


@api_bp.route("/auth/register", methods=["POST"])
def auth_register():
    ip = _client_ip()
    reg_recent = _prune_window(_REGISTER_ATTEMPTS, ip, _REGISTER_WINDOW_SEC)
    if len(reg_recent) >= _REGISTER_MAX_ATTEMPTS:
        res = jsonify({"error": "회원가입 요청이 너무 많습니다. 잠시 후 다시 시도해 주세요."})
        res.status_code = 429
        res.headers["Retry-After"] = str(int(_REGISTER_WINDOW_SEC))
        return res

    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    if len(username) < 2 or len(username) > 40:
        return jsonify({"error": "아이디는 2자 이상 40자 이하로 입력해 주세요."}), 400
    if not _is_strong_new_password(password):
        return jsonify({"error": "비밀번호는 8자 이상이며 영문과 숫자를 모두 포함해야 합니다."}), 400
    if User.query.filter_by(username=username).first():
        return jsonify({"error": "이미 사용 중인 아이디입니다."}), 409

    _REGISTER_ATTEMPTS[ip].append(time.monotonic())
    user = User(username=username)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    seed_user_welcome_project(user)

    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    session["workspace_token"] = user.workspace_token
    return (
        jsonify(
            {
                "user": user.to_dict(),
                "workspace_url": url_for("web.workspace", token=user.workspace_token),
            }
        ),
        201,
    )


@api_bp.route("/auth/login", methods=["POST"])
def auth_login():
    ip = _client_ip()
    data = request.get_json(silent=True) or {}
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    retry_after = _login_retry_after(ip, username)
    if retry_after > 0:
        res = jsonify(
            {
                "error": f"로그인 시도가 너무 많습니다. {retry_after}초 후 다시 시도해 주세요.",
                "retry_after": retry_after,
            }
        )
        res.status_code = 429
        res.headers["Retry-After"] = str(retry_after)
        return res

    user = User.query.filter_by(username=username).first()
    if user is None:
        # Constant-time dummy hash check to prevent username enumeration via timing
        check_password_hash(_DUMMY_PASSWORD_HASH, password)
        _record_login_failure(ip, username)
        return jsonify({"error": "아이디 또는 비밀번호가 올바르지 않습니다."}), 401
    if not user.check_password(password):
        _record_login_failure(ip, username)
        return jsonify({"error": "아이디 또는 비밀번호가 올바르지 않습니다."}), 401

    _clear_login_failures(ip, username)
    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    session["workspace_token"] = user.workspace_token
    return jsonify(
        {
            "user": user.to_dict(),
            "workspace_url": url_for("web.workspace", token=user.workspace_token),
        }
    )


@api_bp.route("/auth/logout", methods=["POST"])
def auth_logout():
    _, err = _require_user()
    if err:
        return err
    session.clear()
    return jsonify({"logged_out": True})


@api_bp.route("/auth/change-password", methods=["POST"])
def auth_change_password():
    user, err = _require_user()
    if err:
        return err

    ip = _client_ip()
    retry_after = _login_retry_after(ip, user.username)
    if retry_after > 0:
        res = jsonify(
            {
                "error": f"비밀번호 확인 실패가 너무 많습니다. {retry_after}초 후 다시 시도해 주세요.",
                "retry_after": retry_after,
            }
        )
        res.status_code = 429
        res.headers["Retry-After"] = str(retry_after)
        return res

    data = request.get_json(silent=True) or {}
    current_password = str(data.get("current_password", ""))
    new_password = str(data.get("new_password", ""))

    if not user.check_password(current_password):
        _record_login_failure(ip, user.username)
        return jsonify({"error": "현재 비밀번호가 올바르지 않습니다."}), 401
    if not _is_strong_new_password(new_password):
        return jsonify({"error": "새 비밀번호는 8자 이상이며 영문과 숫자를 모두 포함해야 합니다."}), 400
    if current_password == new_password:
        return jsonify({"error": "새 비밀번호는 현재 비밀번호와 다르게 설정해 주세요."}), 400

    _clear_login_failures(ip, user.username)
    user.set_password(new_password)
    # Rotate workspace token on password change to invalidate any leaked old session/URL
    user.workspace_token = secrets.token_urlsafe(18)
    db.session.commit()

    session.clear()
    session.permanent = True
    session["user_id"] = user.id
    session["workspace_token"] = user.workspace_token
    return jsonify(
        {
            "changed": True,
            "workspace_token": user.workspace_token,
            "workspace_url": url_for("web.workspace", token=user.workspace_token),
        }
    )


@api_bp.route("/auth/me", methods=["GET"])
def auth_me():
    user, err = _require_user()
    if err:
        return err
    return jsonify(user.to_dict())


# --- Projects CRUD (Isolated per logged-in user) ---


@api_bp.route("/projects", methods=["GET"])
def list_projects():
    user, err = _require_user()
    if err:
        return err
    projects = (
        Project.query.filter_by(user_id=user.id)
        .order_by(Project.updated_at.desc(), Project.id.asc())
        .all()
    )
    return jsonify([p.to_dict(include_episodes=True) for p in projects])


@api_bp.route("/projects", methods=["POST"])
def create_project():
    user, err = _require_user()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    existing_count = Project.query.filter_by(user_id=user.id).count()
    title = str(data.get("title", "")).strip() or f"새 작품 {existing_count + 1}"

    default_platform_id = data.get("default_platform_id")
    if default_platform_id is None:
        first_preset = PlatformPreset.query.order_by(PlatformPreset.id.asc()).first()
        default_platform_id = first_preset.id if first_preset else None

    project = Project(
        user_id=user.id,
        title=title,
        description=str(data.get("description", "")).strip(),
        default_platform_id=default_platform_id,
        schedule_days="",
        schedule_time="",
    )
    db.session.add(project)
    db.session.flush()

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
    user, err = _require_user()
    if err:
        return err

    project = Project.query.filter_by(id=project_id, user_id=user.id).first()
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
    if "schedule_days" in data:
        raw_days = data["schedule_days"]
        if isinstance(raw_days, list):
            clean_days = sorted({int(d) for d in raw_days if str(d).isdigit() and 0 <= int(d) <= 6})
            project.schedule_days = ",".join(str(d) for d in clean_days)
        else:
            project.schedule_days = str(raw_days or "").strip()
    if "schedule_time" in data:
        project.schedule_time = str(data["schedule_time"] or "").strip()[:5]

    db.session.commit()
    return jsonify(project.to_dict(include_episodes=True))


@api_bp.route("/projects/<int:project_id>", methods=["DELETE"])
def delete_project(project_id: int):
    user, err = _require_user()
    if err:
        return err

    project = Project.query.filter_by(id=project_id, user_id=user.id).first()
    if project is None:
        return jsonify({"error": "작품을 찾을 수 없습니다."}), 404

    db.session.delete(project)
    db.session.commit()
    return jsonify({"deleted": True, "id": project_id})


# --- Episodes CRUD (Isolated via parent Project.user_id) ---


@api_bp.route("/projects/<int:project_id>/episodes", methods=["POST"])
def create_episode(project_id: int):
    user, err = _require_user()
    if err:
        return err

    project = Project.query.filter_by(id=project_id, user_id=user.id).first()
    if project is None:
        return jsonify({"error": "작품을 찾을 수 없습니다."}), 404

    data = request.get_json(silent=True) or {}
    next_num = max((ep.episode_number for ep in project.episodes), default=0) + 1
    try:
        episode_number = int(data.get("episode_number") or next_num)
    except (TypeError, ValueError):
        return jsonify({"error": "회차 번호는 숫자로 입력해 주세요."}), 400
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


def _get_owned_episode(episode_id: int, user_id: int) -> Episode | None:
    return (
        Episode.query.join(Project, Episode.project_id == Project.id)
        .filter(Episode.id == episode_id, Project.user_id == user_id)
        .first()
    )


@api_bp.route("/episodes/<int:episode_id>", methods=["GET"])
def get_episode(episode_id: int):
    user, err = _require_user()
    if err:
        return err

    episode = _get_owned_episode(episode_id, user.id)
    if episode is None:
        return jsonify({"error": "회차를 찾을 수 없습니다."}), 404
    return jsonify(episode.to_dict())


@api_bp.route("/episodes/<int:episode_id>", methods=["PUT"])
def update_episode(episode_id: int):
    user, err = _require_user()
    if err:
        return err

    episode = _get_owned_episode(episode_id, user.id)
    if episode is None:
        return jsonify({"error": "회차를 찾을 수 없습니다."}), 404

    data = request.get_json(silent=True) or {}
    if "title" in data:
        title = str(data["title"]).strip()
        if title:
            episode.title = title
    if "episode_number" in data and data["episode_number"] is not None:
        try:
            episode.episode_number = int(data["episode_number"])
        except (TypeError, ValueError):
            return jsonify({"error": "회차 번호는 숫자로 입력해 주세요."}), 400
    if "content" in data:
        episode.content = str(data["content"])
    if "scheduled_at" in data:
        raw_sched = data["scheduled_at"]
        episode.scheduled_at = str(raw_sched).strip() if raw_sched else None

    db.session.commit()
    return jsonify(episode.to_dict())


@api_bp.route("/episodes/<int:episode_id>", methods=["DELETE"])
def delete_episode(episode_id: int):
    user, err = _require_user()
    if err:
        return err

    episode = _get_owned_episode(episode_id, user.id)
    if episode is None:
        return jsonify({"error": "회차를 찾을 수 없습니다."}), 404

    db.session.delete(episode)
    db.session.commit()
    return jsonify({"deleted": True, "id": episode_id})


# --- Platform Presets CRUD ---


@api_bp.route("/presets", methods=["GET"])
def list_presets():
    _, err = _require_user()
    if err:
        return err
    presets = PlatformPreset.query.order_by(PlatformPreset.id.asc()).all()
    return jsonify([p.to_dict() for p in presets])


@api_bp.route("/presets", methods=["POST"])
def create_preset():
    _, err = _require_user()
    if err:
        return err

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
    _, err = _require_user()
    if err:
        return err

    preset = db.session.get(PlatformPreset, preset_id)
    if preset is None:
        return jsonify({"error": "프리셋을 찾을 수 없습니다."}), 404
    if preset.is_default:
        return jsonify({"error": "기본 플랫폼 프리셋은 수정할 수 없습니다."}), 403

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

    try:
        min_chars = int(data.get("min_chars", preset.min_chars))
        rec_chars = int(data.get("recommended_chars", preset.recommended_chars))
    except (TypeError, ValueError):
        return jsonify({"error": "최소/권장 글자수는 숫자로 입력해 주세요."}), 400
    if min_chars <= 0 or rec_chars < min_chars:
        return jsonify({"error": "권장 글자수는 최소 글자수 이상이어야 합니다."}), 400

    preset.min_chars = min_chars
    preset.recommended_chars = rec_chars
    db.session.commit()
    return jsonify(preset.to_dict())


@api_bp.route("/presets/<int:preset_id>", methods=["DELETE"])
def delete_preset(preset_id: int):
    _, err = _require_user()
    if err:
        return err

    preset = db.session.get(PlatformPreset, preset_id)
    if preset is None:
        return jsonify({"error": "프리셋을 찾을 수 없습니다."}), 404
    if preset.is_default:
        return jsonify({"error": "기본 플랫폼 프리셋은 삭제할 수 없습니다."}), 403
    if PlatformPreset.query.count() <= 1:
        return jsonify({"error": "최소 1개의 플랫폼 프리셋은 유지해야 합니다."}), 400

    db.session.delete(preset)
    db.session.commit()
    return jsonify({"deleted": True, "id": preset_id})


# --- Spellcheck & Style Check ---


@api_bp.route("/spellcheck", methods=["POST"])
def run_spellcheck():
    user, err = _require_user()
    if err:
        return err

    key = f"u:{user.id}:{_client_ip()}"
    recent = _prune_window(_SPELLCHECK_CALLS, key, _SPELLCHECK_WINDOW_SEC)
    if len(recent) >= _SPELLCHECK_MAX_CALLS:
        res = jsonify({"error": "맞춤법 검사 요청이 너무 많습니다. 잠시 후 다시 시도해 주세요."})
        res.status_code = 429
        res.headers["Retry-After"] = str(int(_SPELLCHECK_WINDOW_SEC))
        return res
    _SPELLCHECK_CALLS[key].append(time.monotonic())

    data = request.get_json(silent=True) or {}
    text_body = str(data.get("text", ""))
    if len(text_body) > AISecurityGuard.MAX_TEXT_CHARS:
        return jsonify(
            {"error": f"검사 가능한 최대 글자수({AISecurityGuard.MAX_TEXT_CHARS:,}자)를 초과했습니다."}
        ), 400
    try:
        result = spellcheck_service.inspect(text_body)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(result)


# --- User Weekly & Episode Upload Schedules ---


@api_bp.route("/schedules", methods=["GET"])
def list_schedules():
    user, err = _require_user()
    if err:
        return err

    projects = Project.query.filter_by(user_id=user.id).all()
    weekly = []
    for p in projects:
        days = [int(d) for d in (p.schedule_days or "").split(",") if d.strip().isdigit()]
        if days and p.schedule_time:
            weekly.append(
                {
                    "type": "weekly",
                    "project_id": p.id,
                    "project_title": p.title,
                    "schedule_days": days,
                    "schedule_time": p.schedule_time,
                }
            )

    episodes = (
        Episode.query.join(Project, Episode.project_id == Project.id)
        .filter(
            Project.user_id == user.id,
            Episode.scheduled_at.isnot(None),
            Episode.scheduled_at != "",
        )
        .order_by(Episode.scheduled_at.asc())
        .all()
    )
    one_time = [
        {
            "type": "once",
            "episode_id": ep.id,
            "project_id": ep.project_id,
            "project_title": ep.project.title if ep.project else "",
            "episode_title": ep.title,
            "scheduled_at": ep.scheduled_at,
        }
        for ep in episodes
    ]
    return jsonify({"weekly": weekly, "once": one_time})


# --- User Feedback Collection CRUD (Authenticated) ---


@api_bp.route("/feedbacks", methods=["GET"])
def list_feedbacks():
    _, err = _require_user()
    if err:
        return err
    items = Feedback.query.order_by(Feedback.created_at.desc(), Feedback.id.desc()).all()
    return jsonify([f.to_dict() for f in items])


@api_bp.route("/feedbacks", methods=["POST"])
def create_feedback():
    user, err = _require_user()
    if err:
        return err

    data = request.get_json(silent=True) or {}
    content = str(data.get("content", "")).strip()
    if not content:
        return jsonify({"error": "피드백 내용을 입력해 주세요."}), 400

    author = str(data.get("author", "")).strip() or user.username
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
    user, err = _require_user()
    if err:
        return err

    fb = db.session.get(Feedback, feedback_id)
    if fb is None:
        return jsonify({"error": "피드백을 찾을 수 없습니다."}), 404
    if fb.author != user.username:
        return jsonify({"error": "본인이 작성한 피드백만 수정할 수 있습니다."}), 403

    data = request.get_json(silent=True) or {}
    if "status" in data and data["status"] in ("open", "done"):
        fb.status = data["status"]
    db.session.commit()
    return jsonify(fb.to_dict())


@api_bp.route("/feedbacks/<int:feedback_id>", methods=["DELETE"])
def delete_feedback(feedback_id: int):
    user, err = _require_user()
    if err:
        return err

    fb = db.session.get(Feedback, feedback_id)
    if fb is None:
        return jsonify({"error": "피드백을 찾을 수 없습니다."}), 404
    if fb.author != user.username:
        return jsonify({"error": "본인이 작성한 피드백만 삭제할 수 있습니다."}), 403

    db.session.delete(fb)
    db.session.commit()
    return jsonify({"deleted": True, "id": feedback_id})

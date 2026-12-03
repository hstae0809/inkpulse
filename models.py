"""SQLAlchemy models, safe SQLite migration, and initial seed data for InkPulse."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_workspace_token() -> str:
    return secrets.token_urlsafe(18)


DEFAULT_PLATFORM_PRESETS: list[dict[str, Any]] = [
    {"name": "문피아", "min_chars": 5000, "recommended_chars": 5500, "is_default": True},
    {"name": "네이버 시리즈", "min_chars": 5000, "recommended_chars": 5500, "is_default": True},
    {"name": "카카오페이지", "min_chars": 5000, "recommended_chars": 5500, "is_default": True},
    {"name": "노벨피아", "min_chars": 3000, "recommended_chars": 5000, "is_default": True},
    {"name": "조아라", "min_chars": 5000, "recommended_chars": 5500, "is_default": True},
]


class User(db.Model):
    """Registered writer account with a unique personal workspace token."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(60), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    workspace_token = db.Column(
        db.String(64),
        unique=True,
        nullable=False,
        default=_new_workspace_token,
        index=True,
    )
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)

    projects = db.relationship(
        "Project",
        backref="owner",
        lazy="select",
        cascade="all, delete-orphan",
    )

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "workspace_token": self.workspace_token,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PlatformPreset(db.Model):
    """Serial platform length guidelines (character count including spaces)."""

    __tablename__ = "platform_presets"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)
    min_chars = db.Column(db.Integer, nullable=False, default=5000)
    recommended_chars = db.Column(db.Integer, nullable=False, default=5500)
    is_default = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "min_chars": self.min_chars,
            "recommended_chars": self.recommended_chars,
            "is_default": self.is_default,
        }


class Project(db.Model):
    """A novel / serial work owned by a specific User."""

    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.String(300), default="", nullable=False)
    default_platform_id = db.Column(
        db.Integer,
        db.ForeignKey("platform_presets.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Weekly serial schedule (Feedback #3): comma-separated weekday ints "0,2,4" (0=Mon..6=Sun) + "HH:MM"
    schedule_days = db.Column(db.String(32), nullable=False, default="")
    schedule_time = db.Column(db.String(8), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    episodes = db.relationship(
        "Episode",
        backref="project",
        lazy="select",
        cascade="all, delete-orphan",
        order_by="Episode.episode_number.asc(), Episode.id.asc()",
    )

    def to_dict(self, include_episodes: bool = True) -> dict[str, Any]:
        days_list = [
            int(d) for d in (self.schedule_days or "").split(",") if d.strip().isdigit()
        ]
        data: dict[str, Any] = {
            "id": self.id,
            "user_id": self.user_id,
            "title": self.title,
            "description": self.description,
            "default_platform_id": self.default_platform_id,
            "schedule_days": days_list,
            "schedule_time": self.schedule_time or "",
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_episodes:
            data["episodes"] = [ep.to_summary_dict() for ep in self.episodes]
        return data


class Episode(db.Model):
    """A single episode/chapter belonging to a Project."""

    __tablename__ = "episodes"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(
        db.Integer,
        db.ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    episode_number = db.Column(db.Integer, nullable=False, default=1)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False, default="")
    scheduled_at = db.Column(db.String(32), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    def to_summary_dict(self) -> dict[str, Any]:
        text_body = self.content or ""
        return {
            "id": self.id,
            "project_id": self.project_id,
            "episode_number": self.episode_number,
            "title": self.title,
            "char_count": len(text_body),
            "scheduled_at": self.scheduled_at,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def to_dict(self) -> dict[str, Any]:
        data = self.to_summary_dict()
        data["content"] = self.content or ""
        data["created_at"] = self.created_at.isoformat() if self.created_at else None
        return data


class Feedback(db.Model):
    """User feedback entries collected during real-world writing tests."""

    __tablename__ = "feedbacks"

    id = db.Column(db.Integer, primary_key=True)
    author = db.Column(db.String(60), nullable=False, default="익명")
    category = db.Column(db.String(40), nullable=False, default="기능 제안")
    content = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="open")
    episode_context = db.Column(db.String(150), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow, nullable=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "author": self.author,
            "category": self.category,
            "content": self.content,
            "status": self.status,
            "episode_context": self.episode_context,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def run_sqlite_migrations() -> None:
    """Safely add newly introduced columns to an existing SQLite database without data loss."""
    with db.engine.begin() as conn:
        cols = {
            row[1] for row in conn.execute(text("PRAGMA table_info(projects)")).fetchall()
        }
        if cols:
            if "user_id" not in cols:
                conn.execute(text("ALTER TABLE projects ADD COLUMN user_id INTEGER"))
            if "schedule_days" not in cols:
                conn.execute(
                    text("ALTER TABLE projects ADD COLUMN schedule_days VARCHAR(32) NOT NULL DEFAULT ''")
                )
            if "schedule_time" not in cols:
                conn.execute(
                    text("ALTER TABLE projects ADD COLUMN schedule_time VARCHAR(8) NOT NULL DEFAULT ''")
                )


def seed_user_welcome_project(user: User) -> Project:
    """Create a starter project and episode for a newly registered user."""
    default_preset = PlatformPreset.query.filter_by(name="문피아").first()
    sample_project = Project(
        user_id=user.id,
        title="첫 번째 작품",
        description="자유롭게 제목을 클릭해 수정하거나 새 회차를 추가하세요.",
        default_platform_id=default_preset.id if default_preset else None,
        schedule_days="0,2,4",
        schedule_time="21:00",
    )
    db.session.add(sample_project)
    db.session.flush()

    sample_content = (
        "어두운 방 안, 모니터 불빛만이 책상 위를 비추고 있었다.\n"
        "\"이게 정말 말이 되요?\" 민수가 중얼거렸다.\n"
        "웬지 모르게 오늘따라  공기가 차갑게 느껴졌다.... 하지만 멈출수 없었다.\n"
        "그는 결심햇다. 이번 생에서는 절대 후회하지 않 먹겠다고 다짐했다."
    )
    sample_ep = Episode(
        project_id=sample_project.id,
        episode_number=1,
        title="1화. 첫 번째 문장",
        content=sample_content,
    )
    db.session.add(sample_ep)
    db.session.commit()
    return sample_project


def seed_initial_data() -> None:
    """Seed default platform presets on startup."""
    existing_presets = {p.name for p in PlatformPreset.query.all()}
    for item in DEFAULT_PLATFORM_PRESETS:
        if item["name"] not in existing_presets:
            db.session.add(PlatformPreset(**item))
    db.session.commit()

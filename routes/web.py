"""Web page blueprint for login landing page and token-isolated personal workspaces."""

from __future__ import annotations

import hmac

from flask import Blueprint, redirect, render_template, session, url_for

from models import User, db

web_bp = Blueprint("web", __name__)


def _get_session_user() -> User | None:
    uid = session.get("user_id")
    token = session.get("workspace_token")
    if not uid or not token:
        return None
    user = db.session.get(User, uid)
    if user is None or not hmac.compare_digest(user.workspace_token, str(token)):
        session.clear()
        return None
    return user


@web_bp.route("/")
def index():
    user = _get_session_user()
    if user is not None:
        return redirect(url_for("web.workspace", token=user.workspace_token))
    return render_template("auth.html")


@web_bp.route("/w/<string:token>")
def workspace(token: str):
    user = _get_session_user()
    if user is None:
        return redirect(url_for("web.index"))
    if not hmac.compare_digest(user.workspace_token, str(token)):
        return redirect(url_for("web.workspace", token=user.workspace_token))
    return render_template("index.html", current_user=user)

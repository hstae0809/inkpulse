"""Flask application factory and entry point for InkPulse."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, request
from flask.sessions import SecureCookieSessionInterface

from config import Config
from models import db, run_sqlite_migrations, seed_initial_data
from routes.api import api_bp
from routes.web import web_bp

load_dotenv()


class HttpsAwareSessionInterface(SecureCookieSessionInterface):
    """Automatically set the Secure cookie flag whenever the request arrives via HTTPS."""

    def get_cookie_secure(self, app: Flask) -> bool:
        if super().get_cookie_secure(app):
            return True
        return (
            request.is_secure
            or request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https"
        )


def create_app(config_class: type[Config] = Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    app.session_interface = HttpsAwareSessionInterface()

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    app.register_blueprint(web_bp)
    app.register_blueprint(api_bp)

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'self'",
        )

        # Prevent private manuscripts & API payloads from being cached on shared browsers/proxies
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response.headers["Pragma"] = "no-cache"

        # Enforce HSTS whenever served over HTTPS
        is_https = (
            request.is_secure
            or request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https"
        )
        if is_https:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )

        return response

    with app.app_context():
        db.create_all()
        run_sqlite_migrations()
        seed_initial_data()

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=os.getenv("FLASK_DEBUG", "0") == "1")

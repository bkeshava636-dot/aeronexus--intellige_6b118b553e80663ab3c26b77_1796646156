"""AeroNexus Flask application factory (Task 3.1.1 — M4)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from app.config import load_config
from app.extensions import init_database_extension
from app.routes import api_bp, auth_bp, pages_bp
from app.services.auth import AuthStore, get_csrf_token
from app.services.disruption import load_disruption_thresholds
from app.services.providers import create_aviation_client, create_weather_client
from app.services.telemetry import OpenSkyTelemetryAdapter

PACKAGE_DIR = Path(__file__).resolve().parent


def _parse_bool_flag(raw: Any, default: bool = False) -> bool:
    if isinstance(raw, bool):
        return raw
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def create_app(
    test_config: Mapping[str, Any] | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> Flask:
    """Create and configure the AeroNexus Flask application.

    Parameters
    ----------
    test_config:
        Optional mapping of Flask config overrides (e.g., ``DATABASE_URL``,
        ``AUTH_REQUIRED``, ``TESTING``, ``SECRET_KEY``).
    env:
        Optional environment mapping (defaults to ``os.environ``).
    """
    app_cfg = load_config(env=env, load_dotenv_file=env is None)
    source_env = env if env is not None else os.environ
    thresholds = load_disruption_thresholds(env=source_env)

    app = Flask(
        __name__,
        template_folder=str(PACKAGE_DIR / "templates"),
        static_folder=str(PACKAGE_DIR / "static"),
        static_url_path="/static",
    )

    flask_env = (source_env.get("FLASK_ENV") or "development").strip().lower()
    default_auth_required = flask_env == "production"

    app.config.update(
        SECRET_KEY=app_cfg.flask_secret_key,
        DATABASE_URL=app_cfg.database_url,
        DATA_MODE=(source_env.get("AERONEXUS_DATA_MODE") or "mock").strip().lower(),
        AUTH_REQUIRED=_parse_bool_flag(source_env.get("AUTH_REQUIRED"), default=default_auth_required),
        WTF_CSRF_ENABLED=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=flask_env == "production",
        AERONEXUS_CONFIG=app_cfg,
        DISRUPTION_THRESHOLDS=thresholds,
        AUTO_INIT_DB=True,
    )
    if test_config:
        app.config.update(test_config)

    # Initialise SQLAlchemy extension using M3's models and helpers.
    init_database_extension(
        app,
        str(app.config["DATABASE_URL"]),
        auto_init=bool(app.config.get("AUTO_INIT_DB", True)),
    )

    # Initialise authentication store (Werkzeug hashed credentials only).
    auth_store = AuthStore()
    auth_store.configure_from_env(source_env)
    app.extensions["auth_store"] = auth_store

    # Wire M3's OpenSky telemetry adapter (reusing M1's OpenSkyConfig).
    app.extensions["telemetry_adapter"] = OpenSkyTelemetryAdapter(app_cfg.opensky)

    # Wire M1's shared weather and aviation schedule provider adapters.
    app.extensions["weather_client"] = create_weather_client(app_cfg.weather)
    app.extensions["aviation_client"] = create_aviation_client(app_cfg.aviation)

    # Expose CSRF token helper expected by M2 base.html.
    app.jinja_env.globals["csrf_token"] = get_csrf_token

    # Register blueprints.
    app.register_blueprint(auth_bp)
    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)

    @app.after_request
    def _security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.errorhandler(HTTPException)
    def _handle_http_error(exc: HTTPException):
        if request.path.startswith("/api/"):
            code_map = {
                400: "BAD_REQUEST",
                401: "UNAUTHORIZED",
                403: "FORBIDDEN",
                404: "RESOURCE_NOT_FOUND",
                405: "METHOD_NOT_ALLOWED",
                429: "RATE_LIMITED",
                503: "SERVICE_UNAVAILABLE",
            }
            return (
                jsonify(
                    {
                        "error": {
                            "code": code_map.get(exc.code or 500, "HTTP_ERROR"),
                            "message": exc.description,
                        }
                    }
                ),
                exc.code or 500,
            )
        return exc

    @app.errorhandler(Exception)
    def _handle_unexpected_error(exc: Exception):
        app.logger.exception("Unhandled exception: %s", exc)
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "error": {
                            "code": "INTERNAL_ERROR",
                            "message": "An unexpected server error occurred.",
                        }
                    }
                ),
                500,
            )
        return ("Internal Server Error", 500)

    return app

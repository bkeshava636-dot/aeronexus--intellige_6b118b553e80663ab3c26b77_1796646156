"""Secure password hashing, operator auth store, and route guards (Task 3.1.2)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from functools import wraps
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

from flask import current_app, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


@dataclass(frozen=True)
class OperatorUser:
    """Authenticated operator representation (never stores plaintext password)."""

    username: str
    password_hash: str
    role: str = "operator"
    display_name: str = "Operations User"

    def to_public_dict(self) -> dict[str, str]:
        return {
            "username": self.username,
            "role": self.role,
            "display_name": self.display_name,
        }


class AuthStore:
    """In-memory operator credential store using Werkzeug password hashes."""

    def __init__(self) -> None:
        self._users: dict[str, OperatorUser] = {}

    def register_user(
        self,
        username: str,
        password: str,
        *,
        role: str = "operator",
        display_name: str | None = None,
    ) -> OperatorUser:
        clean_user = username.strip().lower()
        if not clean_user:
            raise ValueError("Username cannot be empty.")
        if not password or len(password) < 8:
            raise ValueError("Password must be at least 8 characters long.")
        user = OperatorUser(
            username=clean_user,
            password_hash=generate_password_hash(password),
            role=role,
            display_name=display_name or username.strip(),
        )
        self._users[clean_user] = user
        return user

    def register_hashed_user(
        self,
        username: str,
        password_hash: str,
        *,
        role: str = "operator",
        display_name: str | None = None,
    ) -> OperatorUser:
        clean_user = username.strip().lower()
        if not clean_user:
            raise ValueError("Username cannot be empty.")
        if not password_hash or "$" not in password_hash:
            raise ValueError("A valid Werkzeug password hash is required.")
        user = OperatorUser(
            username=clean_user,
            password_hash=password_hash,
            role=role,
            display_name=display_name or username.strip(),
        )
        self._users[clean_user] = user
        return user

    def get_user(self, username: str | None) -> OperatorUser | None:
        if not username:
            return None
        return self._users.get(username.strip().lower())

    def authenticate(self, username: str | None, password: str | None) -> OperatorUser | None:
        if not username or not password:
            return None
        user = self.get_user(username)
        if user is None:
            return None
        if check_password_hash(user.password_hash, password):
            return user
        return None

    def configure_from_env(self, env: Mapping[str, str]) -> None:
        """Optionally load a bootstrap operator from environment variables.

        Prefers ``AERONEXUS_ADMIN_PASSWORD_HASH`` so no plaintext password is kept
        in the environment; falls back to hashing ``AERONEXUS_ADMIN_PASSWORD`` in
        memory on startup if supplied.
        """
        username = (env.get("AERONEXUS_ADMIN_USERNAME") or "").strip()
        if not username:
            return
        password_hash = (env.get("AERONEXUS_ADMIN_PASSWORD_HASH") or "").strip()
        plain_password = env.get("AERONEXUS_ADMIN_PASSWORD") or ""
        if password_hash:
            self.register_hashed_user(
                username,
                password_hash,
                role="admin",
                display_name="AeroNexus Admin",
            )
        elif plain_password:
            self.register_user(
                username,
                plain_password,
                role="admin",
                display_name="AeroNexus Admin",
            )

    @property
    def user_count(self) -> int:
        return len(self._users)


def get_csrf_token() -> str:
    """Return or mint a session-scoped CSRF token for Flask templates."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return str(token)


def validate_csrf_token(candidate: str | None) -> bool:
    """Constant-time validation of a submitted CSRF token."""
    expected = session.get("csrf_token")
    if not expected or not candidate:
        return False
    return secrets.compare_digest(str(expected), str(candidate))


def is_safe_next_url(target: str | None) -> bool:
    """Allow only relative single-origin redirect targets after login."""
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/") and not target.startswith("//")


def get_current_user() -> OperatorUser | None:
    """Load the authenticated OperatorUser for the current request session."""
    if hasattr(g, "current_user"):
        return g.current_user
    username = session.get("auth_username")
    store: AuthStore | None = current_app.extensions.get("auth_store")
    user = store.get_user(username) if (store and username) else None
    g.current_user = user
    return user


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    """Protect a route when ``AUTH_REQUIRED`` is enabled on the Flask app."""

    @wraps(view)
    def _wrapped(*args: Any, **kwargs: Any) -> Any:
        if not current_app.config.get("AUTH_REQUIRED", False):
            return view(*args, **kwargs)

        user = get_current_user()
        if user is not None:
            return view(*args, **kwargs)

        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "error": {
                            "code": "UNAUTHORIZED",
                            "message": "Authentication is required to access this endpoint.",
                        }
                    }
                ),
                401,
            )
        return redirect(url_for("auth.login_page", next=request.full_path.rstrip("?")))

    return _wrapped

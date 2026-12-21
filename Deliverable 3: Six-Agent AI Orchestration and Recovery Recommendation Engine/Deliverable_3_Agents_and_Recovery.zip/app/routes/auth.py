"""Authentication HTML and JSON routes (Task 3.1.2 — M4)."""

from __future__ import annotations

from flask import (
    Blueprint,
    current_app,
    jsonify,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)

from app.services.auth import (
    AuthStore,
    get_csrf_token,
    get_current_user,
    is_safe_next_url,
    validate_csrf_token,
)

auth_bp = Blueprint("auth", __name__)

_LOGIN_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Sign In · AeroNexus Operations Command Centre</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0;
           min-height: 100vh; display: flex; align-items: center; justify-content: center; margin: 0; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 2rem;
            width: 100%; max-width: 380px; box-shadow: 0 20px 40px rgba(0,0,0,0.35); }
    h1 { margin: 0 0 0.25rem; font-size: 1.4rem; }
    p.sub { margin: 0 0 1.5rem; color: #94a3b8; font-size: 0.9rem; }
    label { display: block; font-size: 0.85rem; margin-bottom: 0.35rem; color: #cbd5e1; }
    input { width: 100%; box-sizing: border-box; padding: 0.6rem 0.75rem; margin-bottom: 1rem;
            border-radius: 8px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; }
    button { width: 100%; padding: 0.65rem; border: none; border-radius: 8px; background: #2563eb;
             color: #fff; font-weight: 600; cursor: pointer; }
    button:hover { background: #1d4ed8; }
    .error { background: rgba(220,38,38,0.18); border: 1px solid #dc2626; color: #fecaca;
             padding: 0.6rem 0.75rem; border-radius: 8px; margin-bottom: 1rem; font-size: 0.85rem; }
    .note { margin-top: 1rem; font-size: 0.78rem; color: #94a3b8; text-align: center; }
  </style>
</head>
<body>
  <main class="card">
    <h1>AeroNexus</h1>
    <p class="sub">Airport Operations Sign In · HYD · BOM · VTZ</p>
    {% if error %}<div class="error" role="alert">{{ error }}</div>{% endif %}
    <form method="post" action="{{ url_for('auth.login_submit') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
      <input type="hidden" name="next" value="{{ next_url }}">
      <label for="username">Username</label>
      <input id="username" name="username" type="text" autocomplete="username" required autofocus>
      <label for="password">Password</label>
      <input id="password" name="password" type="password" autocomplete="current-password" required>
      <button type="submit">Sign In</button>
    </form>
    <p class="note">Protected session · Passwords verified via Werkzeug hash</p>
  </main>
</body>
</html>
"""


def _auth_store() -> AuthStore:
    return current_app.extensions["auth_store"]


@auth_bp.get("/login")
def login_page():
    next_url = request.args.get("next", "/")
    if not is_safe_next_url(next_url):
        next_url = "/"
    if get_current_user() is not None:
        return redirect(next_url)
    get_csrf_token()
    return render_template_string(_LOGIN_TEMPLATE, error=None, next_url=next_url)


@auth_bp.post("/login")
def login_submit():
    next_url = request.form.get("next", "/")
    if not is_safe_next_url(next_url):
        next_url = "/"

    if current_app.config.get("WTF_CSRF_ENABLED", True) and not validate_csrf_token(
        request.form.get("csrf_token")
    ):
        return (
            render_template_string(
                _LOGIN_TEMPLATE,
                error="Invalid or expired form session. Please try again.",
                next_url=next_url,
            ),
            400,
        )

    username = request.form.get("username", "")
    password = request.form.get("password", "")
    user = _auth_store().authenticate(username, password)
    if user is None:
        return (
            render_template_string(
                _LOGIN_TEMPLATE,
                error="Invalid username or password.",
                next_url=next_url,
            ),
            401,
        )

    session.clear()
    session["auth_username"] = user.username
    session.permanent = False
    get_csrf_token()
    return redirect(next_url)


@auth_bp.post("/logout")
def logout_submit():
    session.clear()
    return redirect(url_for("auth.login_page"))


@auth_bp.post("/api/v1/auth/login")
def api_login():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return (
            jsonify(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Request body must be a JSON object with username and password.",
                    }
                }
            ),
            400,
        )

    username = str(payload.get("username") or "")
    password = str(payload.get("password") or "")
    user = _auth_store().authenticate(username, password)
    if user is None:
        return (
            jsonify(
                {
                    "error": {
                        "code": "INVALID_CREDENTIALS",
                        "message": "Invalid username or password.",
                    }
                }
            ),
            401,
        )

    session.clear()
    session["auth_username"] = user.username
    token = get_csrf_token()
    return jsonify(
        {
            "authenticated": True,
            "user": user.to_public_dict(),
            "csrf_token": token,
        }
    )


@auth_bp.post("/api/v1/auth/logout")
def api_logout():
    session.clear()
    return jsonify({"authenticated": False})


@auth_bp.get("/api/v1/auth/me")
def api_me():
    user = get_current_user()
    if user is None:
        return (
            jsonify(
                {
                    "authenticated": False,
                    "auth_required": bool(current_app.config.get("AUTH_REQUIRED", False)),
                    "user": None,
                }
            ),
            200,
        )
    return jsonify(
        {
            "authenticated": True,
            "auth_required": bool(current_app.config.get("AUTH_REQUIRED", False)),
            "user": user.to_public_dict(),
        }
    )

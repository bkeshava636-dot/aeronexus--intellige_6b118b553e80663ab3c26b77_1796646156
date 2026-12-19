"""Temporary M2 Local UI Preview Harness (NOT M4 Backend Routes).

Serves M2-owned Flask Jinja2 templates (`app/templates/`) and static assets
(`app/static/`) for local visual inspection and template smoke testing.

IMPORTANT:
- This script is strictly a frontend preview tool for Member 2 (M2).
- It does NOT implement M4 backend routes, authentication, SQLAlchemy models,
  disruption detection engine, LangGraph agents, Groq clients, or Twilio.
- All `/api/v1/*` routes intentionally return `503` or are omitted so the
  frontend's contract adapter (`api-client.js`) exercises its explicit
  `MOCK` fallback mode honestly.
- Do NOT use this script in production or public Ngrok demonstrations.
"""

from __future__ import annotations

from pathlib import Path
from flask import Flask, jsonify, render_template

ROOT_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = ROOT_DIR / "app" / "templates"
STATIC_DIR = ROOT_DIR / "app" / "static"

PAGE_ROUTES = {
    "/": ("dashboard.html", "dashboard"),
    "/flights": ("flights.html", "flights"),
    "/passengers": ("passengers.html", "passengers"),
    "/gates": ("gates.html", "gates"),
    "/baggage": ("baggage.html", "baggage"),
    "/crew": ("crew.html", "crew"),
    "/simulation": ("simulation.html", "simulation"),
    "/pipeline": ("pipeline.html", "pipeline"),
    "/recovery": ("recovery.html", "recovery"),
    "/reports": ("reports.html", "reports"),
}


def create_preview_app() -> Flask:
    """Create a minimal Flask app exclusively for previewing M2 templates."""
    app = Flask(
        __name__,
        template_folder=str(TEMPLATES_DIR),
        static_folder=str(STATIC_DIR),
        static_url_path="/static",
    )

    for route_path, (template_name, active_page) in PAGE_ROUTES.items():
        endpoint = f"preview_{active_page}"

        def _make_view(tpl: str, page: str):
            def _view():
                return render_template(
                    tpl,
                    active_page=page,
                    selected_airport="ALL",
                    data_mode="mock",
                    airports=["HYD", "BOM", "VTZ"],
                )

            _view.__name__ = f"view_{page}"
            return _view

        app.add_url_rule(route_path, endpoint=endpoint, view_func=_make_view(template_name, active_page))

    @app.get("/api/v1/health")
    def preview_health():
        return jsonify(
            {
                "status": "preview_only",
                "service": "aeronexus-m2-preview",
                "data_mode": "mock",
                "note": "Temporary M2 UI preview harness; M4 backend API not yet mounted.",
            }
        )

    @app.route("/api/v1/<path:_subpath>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def preview_api_unavailable(_subpath: str):
        return (
            jsonify(
                {
                    "error": {
                        "code": "SERVICE_UNAVAILABLE",
                        "message": "M2 preview mode: M4 backend API endpoint is not yet connected. Frontend will display labelled mock fixtures.",
                    }
                }
            ),
            503,
        )

    return app


if __name__ == "__main__":
    preview_app = create_preview_app()
    print("AeroNexus M2 UI Preview (MOCK MODE ONLY) -> http://127.0.0.1:5000")
    preview_app.run(host="127.0.0.1", port=5000, debug=True)

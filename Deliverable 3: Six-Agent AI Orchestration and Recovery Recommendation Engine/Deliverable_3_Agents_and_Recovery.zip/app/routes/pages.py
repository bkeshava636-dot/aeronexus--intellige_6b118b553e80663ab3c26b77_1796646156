"""HTML page routes rendering M2 Jinja2 templates (Task 3.1.1 & 3.1.3 — M4)."""

from __future__ import annotations

from flask import Blueprint, current_app, render_template, request

from app.config import SUPPORTED_AIRPORTS
from app.services.auth import get_current_user, login_required

pages_bp = Blueprint("pages", __name__)

PAGE_ROUTES: dict[str, tuple[str, str]] = {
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


def _resolve_selected_airport() -> str:
    candidate = (request.args.get("airport") or "ALL").strip().upper()
    if candidate in SUPPORTED_AIRPORTS:
        return candidate
    return "ALL"


def _make_page_view(template_name: str, active_page: str):
    @login_required
    def _view():
        user = get_current_user()
        return render_template(
            template_name,
            active_page=active_page,
            selected_airport=_resolve_selected_airport(),
            data_mode=current_app.config.get("DATA_MODE", "mock"),
            airports=list(SUPPORTED_AIRPORTS.keys()),
            current_user=user.to_public_dict() if user is not None else None,
        )

    _view.__name__ = f"page_{active_page}"
    return _view


for _route_path, (_template_name, _active_page) in PAGE_ROUTES.items():
    pages_bp.add_url_rule(
        _route_path,
        endpoint=f"page_{_active_page}",
        view_func=_make_page_view(_template_name, _active_page),
    )

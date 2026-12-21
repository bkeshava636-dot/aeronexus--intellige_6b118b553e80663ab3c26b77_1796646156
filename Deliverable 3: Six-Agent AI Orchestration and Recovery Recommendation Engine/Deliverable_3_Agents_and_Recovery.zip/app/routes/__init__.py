"""AeroNexus Flask route blueprints (M4 — D3.1)."""

from app.routes.api import api_bp
from app.routes.auth import auth_bp
from app.routes.pages import pages_bp

__all__ = ["api_bp", "auth_bp", "pages_bp"]

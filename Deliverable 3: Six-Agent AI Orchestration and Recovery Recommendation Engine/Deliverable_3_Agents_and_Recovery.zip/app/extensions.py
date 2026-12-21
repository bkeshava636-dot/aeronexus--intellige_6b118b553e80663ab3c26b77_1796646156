"""Flask extensions and SQLAlchemy session lifecycle helpers (M4 — D3.1).

Reuses M3's SQLAlchemy engine/session helpers in ``app.models.base`` without
creating duplicate ORM models or metadata.
"""

from __future__ import annotations

from flask import Flask, current_app, g
from sqlalchemy.orm import Session

from app.models.base import create_db_engine, create_session_factory, init_db


def init_database_extension(app: Flask, database_url: str, *, auto_init: bool = True) -> None:
    """Attach SQLAlchemy engine and session factory to the Flask app."""
    engine = create_db_engine(database_url)
    if auto_init:
        init_db(engine)
    session_factory = create_session_factory(engine)

    app.extensions["db_engine"] = engine
    app.extensions["db_session_factory"] = session_factory

    @app.teardown_appcontext
    def _close_db_session(_exception: BaseException | None = None) -> None:
        session: Session | None = g.pop("db_session", None)
        if session is not None:
            session.close()


def get_db_session() -> Session:
    """Return a request-scoped SQLAlchemy session for the current app context."""
    if "db_session" not in g:
        session_factory = current_app.extensions["db_session_factory"]
        g.db_session = session_factory()
    return g.db_session

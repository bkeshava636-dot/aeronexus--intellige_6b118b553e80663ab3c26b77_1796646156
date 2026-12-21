"""End-to-end integration tests for Deliverable 5 (Tasks 5.2.1 – 5.2.5 & 5.3.4)."""

from __future__ import annotations

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.models import Disruption
from scripts.init_db import seed_database


@pytest.fixture()
def e2e_client(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("TWILIO_ACCOUNT_SID", raising=False)
    monkeypatch.delenv("TWILIO_AUTH_TOKEN", raising=False)

    db_file = tmp_path / "e2e_aeronexus.db"
    pw_hash = generate_password_hash("StrongTestPass!99")
    app = create_app(
        {
            "TESTING": True,
            "DATABASE_URL": f"sqlite:///{db_file.as_posix()}",
            "SECRET_KEY": "e2e-test-secret",
            "AUTH_REQUIRED": True,
        },
        env={
            "FLASK_ENV": "testing",
            "AERONEXUS_DATA_MODE": "mock",
            "AERONEXUS_ADMIN_USERNAME": "ops_admin",
            "AERONEXUS_ADMIN_PASSWORD_HASH": pw_hash,
        },
    )
    with app.app_context():
        session_factory = app.extensions["db_session_factory"]
        with session_factory() as session:
            seed_database(session)

    client = app.test_client()
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "ops_admin", "password": "StrongTestPass!99"},
    )
    assert login_resp.status_code == 200
    yield app, client
    app.extensions["db_engine"].dispose()


def test_5_2_1_auth_and_airport_selection(e2e_client):
    _, client = e2e_client
    for code in ("HYD", "BOM", "VTZ"):
        resp = client.get(f"/api/v1/dashboard/summary?airport={code}")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["airport_code"] == code
        assert body["kpis"] is not None


def test_5_2_2_disruption_detection_and_simulation_isolation(e2e_client):
    app, client = e2e_client
    session = app.extensions["db_session_factory"]()
    try:
        live_before = session.query(Disruption).filter_by(is_simulation=False).count()
    finally:
        session.close()

    sim_resp = client.post(
        "/api/v1/simulations",
        json={
            "airport_code": "HYD",
            "flight_id": "AI202",
            "disruption_type": "delay",
            "delay_minutes": 95,
            "reason": "E2E thunderstorm simulation",
            "is_simulation": True,
        },
    )
    assert sim_resp.status_code == 201
    sim_body = sim_resp.get_json()
    assert sim_body["is_simulation"] is True
    assert sim_body["persisted_to_live_db"] is False

    session = app.extensions["db_session_factory"]()
    try:
        live_after = session.query(Disruption).filter_by(is_simulation=False).count()
        assert live_after == live_before
    finally:
        session.close()


def test_5_2_3_and_5_2_4_six_agent_pipeline_and_recovery(e2e_client):
    _, client = e2e_client
    run_resp = client.post(
        "/api/v1/pipeline/run",
        json={"airport_code": "HYD", "flight_id": "AI202", "is_simulation": False},
    )
    assert run_resp.status_code == 200
    state = run_resp.get_json()
    assert state["execution_status"] == "completed"
    assert state["recovery_plan"] is not None
    assert len(state["recovery_plan"]["actions"]) >= 1

    req_id = state["request_id"]
    latest_resp = client.get("/api/v1/pipeline/latest?airport=HYD")
    assert latest_resp.status_code == 200
    assert latest_resp.get_json()["request_id"] == req_id

    by_id_resp = client.get(f"/api/v1/pipeline/{req_id}")
    assert by_id_resp.status_code == 200
    assert by_id_resp.get_json()["flight"]["flight_id"] == "AI202"


def test_5_2_5_whatsapp_and_qr_routes_resolve(e2e_client):
    _, client = e2e_client
    notify_resp = client.post(
        "/api/v1/notifications/whatsapp",
        json={
            "to_number": "+919999999999",
            "pnr": "PNR101",
            "flight_id": "AI202",
            "airport_code": "HYD",
            "passenger_name": "Aarav Sharma",
        },
    )
    assert notify_resp.status_code == 200
    body = notify_resp.get_json()
    assert body["notification"]["channel"] == "whatsapp"
    assert body["links"]["booking_status"] == "pending_confirmation"

    from urllib.parse import urlsplit

    parsed = urlsplit(body["links"]["qr_checkin_url"])
    checkin_path = f"{parsed.path}?{parsed.query}" if parsed.query else parsed.path
    page_resp = client.get(checkin_path)
    assert page_resp.status_code == 200


def test_5_3_4_operational_reports_and_exports(e2e_client):
    _, client = e2e_client
    json_resp = client.get("/api/v1/reports/export?format=json&airport=ALL")
    assert json_resp.status_code == 200
    assert json_resp.get_json()["record_count"] >= 1

    csv_resp = client.get("/api/v1/reports/export?format=csv&airport=ALL")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.content_type

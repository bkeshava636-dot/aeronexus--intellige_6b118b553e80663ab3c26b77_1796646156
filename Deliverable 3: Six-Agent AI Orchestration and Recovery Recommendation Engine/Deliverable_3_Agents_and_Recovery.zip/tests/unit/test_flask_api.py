"""Unit and route tests for AeroNexus Flask app factory, auth, and APIs (D3.1 — M4)."""

from __future__ import annotations

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from app.models import Disruption, Flight, OperationalHistory
from app.services.auth import AuthStore, is_safe_next_url
from scripts.init_db import seed_database


@pytest.fixture()
def app():
    """Create a seeded test Flask app using an isolated in-memory SQLite DB."""
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-only",
            "DATABASE_URL": "sqlite:///:memory:",
            "AUTH_REQUIRED": False,
        },
        env={
            "FLASK_ENV": "testing",
            "AERONEXUS_DATA_MODE": "mock",
        },
    )
    with application.app_context():
        session_factory = application.extensions["db_session_factory"]
        with session_factory() as session:
            seed_database(session)
    yield application
    application.extensions["db_engine"].dispose()


@pytest.fixture()
def auth_app():
    """Create a seeded test Flask app with authentication enforced."""
    pw_hash = generate_password_hash("StrongTestPass!99")
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-auth-secret-key",
            "DATABASE_URL": "sqlite:///:memory:",
            "AUTH_REQUIRED": True,
        },
        env={
            "FLASK_ENV": "testing",
            "AERONEXUS_DATA_MODE": "mock",
            "AERONEXUS_ADMIN_USERNAME": "ops_admin",
            "AERONEXUS_ADMIN_PASSWORD_HASH": pw_hash,
        },
    )
    with application.app_context():
        session_factory = application.extensions["db_session_factory"]
        with session_factory() as session:
            seed_database(session)
    yield application
    application.extensions["db_engine"].dispose()


@pytest.fixture()
def client(app):
    return app.test_client()


# ---------------------------------------------------------------------------
# Task 3.1.1 — App factory & HTML page routes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/flights",
        "/passengers",
        "/gates",
        "/baggage",
        "/crew",
        "/simulation",
        "/pipeline",
        "/recovery",
        "/reports",
    ],
)
def test_all_html_pages_render_and_include_security_headers(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert b'name="csrf-token"' in response.data


def test_unknown_api_route_returns_standard_error_envelope(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.get_json()
    assert "error" in body
    assert body["error"]["code"] == "RESOURCE_NOT_FOUND"


# ---------------------------------------------------------------------------
# Task 3.1.2 — Authentication & Password Hashing
# ---------------------------------------------------------------------------


def test_auth_store_hashes_passwords_and_never_stores_plaintext():
    store = AuthStore()
    user = store.register_user("Operator1", "S3cur3Pass!")
    assert user.username == "operator1"
    assert user.password_hash != "S3cur3Pass!"
    assert "S3cur3Pass!" not in user.password_hash
    assert store.authenticate("operator1", "S3cur3Pass!") is not None
    assert store.authenticate("operator1", "WrongPass!") is None
    assert "password_hash" not in user.to_public_dict()


def test_is_safe_next_url_blocks_open_redirects():
    assert is_safe_next_url("/flights?airport=HYD") is True
    assert is_safe_next_url("https://evil.example/steal") is False
    assert is_safe_next_url("//evil.example/steal") is False


def test_protected_routes_enforce_auth_and_login_flow(auth_app):
    c = auth_app.test_client()

    # Health stays public.
    health_res = c.get("/api/v1/health")
    assert health_res.status_code == 200
    assert health_res.get_json()["auth_required"] is True

    # Unauthenticated API request -> 401 JSON envelope.
    unauth_api = c.get("/api/v1/flights")
    assert unauth_api.status_code == 401
    assert unauth_api.get_json()["error"]["code"] == "UNAUTHORIZED"

    # Unauthenticated page request -> redirect to /login.
    unauth_page = c.get("/flights")
    assert unauth_page.status_code == 302
    assert "/login" in unauth_page.headers["Location"]

    # Bad JSON credentials -> 401.
    bad_login = c.post(
        "/api/v1/auth/login",
        json={"username": "ops_admin", "password": "wrong"},
    )
    assert bad_login.status_code == 401
    assert bad_login.get_json()["error"]["code"] == "INVALID_CREDENTIALS"

    # Valid JSON login -> session authenticated.
    good_login = c.post(
        "/api/v1/auth/login",
        json={"username": "ops_admin", "password": "StrongTestPass!99"},
    )
    assert good_login.status_code == 200
    assert good_login.get_json()["authenticated"] is True

    me_res = c.get("/api/v1/auth/me")
    assert me_res.get_json()["authenticated"] is True
    assert me_res.get_json()["user"]["username"] == "ops_admin"

    # Protected routes now succeed.
    assert c.get("/api/v1/flights").status_code == 200
    assert c.get("/flights").status_code == 200

    # Logout clears session.
    assert c.post("/api/v1/auth/logout").status_code == 200
    assert c.get("/api/v1/flights").status_code == 401


def test_html_form_login_validates_csrf_and_redirects(auth_app):
    c = auth_app.test_client()
    page = c.get("/login?next=/dashboard")
    assert page.status_code == 200

    # Missing CSRF token is rejected.
    bad_csrf = c.post("/login", data={"username": "ops_admin", "password": "StrongTestPass!99"})
    assert bad_csrf.status_code == 400

    # Extract session CSRF token and sign in safely (even with unsafe next URL).
    with c.session_transaction() as sess:
        token = sess["csrf_token"]

    ok = c.post(
        "/login",
        data={
            "csrf_token": token,
            "username": "ops_admin",
            "password": "StrongTestPass!99",
            "next": "https://evil.example/phish",
        },
    )
    assert ok.status_code == 302
    assert ok.headers["Location"].endswith("/")


# ---------------------------------------------------------------------------
# Task 3.1.3 — REST API Endpoints & D2.2 Integration
# ---------------------------------------------------------------------------


def test_health_and_dashboard_summary_endpoints(client):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    hdata = health.get_json()
    assert hdata["status"] == "ok"
    assert hdata["components"]["database"] == "ready"
    assert hdata["components"]["disruption_engine"] == "ready"

    summary = client.get("/api/v1/dashboard/summary?airport=ALL")
    assert summary.status_code == 200
    sdata = summary.get_json()
    assert sdata["airport_code"] == "ALL"
    assert sdata["data_source"] == "mock"
    assert sdata["kpis"]["total_flights"] == 3
    assert sdata["kpis"]["active_disruptions"] == 2
    assert sdata["kpis"]["critical_disruptions"] == 1
    assert len(sdata["alerts"]) == 2

    hyd = client.get("/api/v1/dashboard/summary?airport=HYD")
    assert hyd.status_code == 200
    assert hyd.get_json()["kpis"]["total_flights"] == 1

    bad = client.get("/api/v1/dashboard/summary?airport=DEL")
    assert bad.status_code == 400
    assert bad.get_json()["error"]["code"] == "VALIDATION_ERROR"


def test_operational_resource_endpoints_and_filters(client):
    flights = client.get("/api/v1/flights?airport=HYD&status=delayed")
    assert flights.status_code == 200
    fdata = flights.get_json()
    assert [f["flight_id"] for f in fdata["items"]] == ["AI202"]
    assert fdata["data_source"] == "mock"

    pax = client.get("/api/v1/passengers?airport=HYD&flight_id=AI202")
    assert pax.status_code == 200
    assert [p["pnr"] for p in pax.get_json()["items"]] == ["ANX101"]

    gates = client.get("/api/v1/gates?airport=HYD&status=conflict")
    assert gates.status_code == 200
    assert [g["gate_id"] for g in gates.get_json()["items"]] == ["A12"]

    bags = client.get("/api/v1/baggage?airport=HYD&status=at_risk")
    assert bags.status_code == 200
    assert [b["bag_tag"] for b in bags.get_json()["items"]] == ["HYD-BAG-9001"]

    crew = client.get("/api/v1/crew?airport=HYD&role=captain")
    assert crew.status_code == 200
    assert [m["crew_id"] for m in crew.get_json()["items"]] == ["CRW-001"]


def test_disruption_detection_endpoints_integrate_d22(client):
    listed = client.get("/api/v1/disruptions?airport=ALL")
    assert listed.status_code == 200
    assert len(listed.get_json()["items"]) == 1

    detect = client.post("/api/v1/disruptions/detect", json={"airport_code": "ALL"})
    assert detect.status_code == 200
    ddata = detect.get_json()
    assert ddata["detected_count"] == 2
    assert [i["flight_id"] for i in ddata["items"]] == ["AI202", "UK512"]
    assert len(ddata["agent_disruption_contexts"]) == 2
    assert ddata["agent_disruption_contexts"][0]["severity"] == "critical"


def test_simulation_endpoints_are_non_destructive(app, client):
    # Validation error -> 400.
    bad_req = client.post(
        "/api/v1/simulations",
        json={"airport_code": "HYD", "flight_id": "AI202", "is_simulation": False, "delay_minutes": 60},
    )
    assert bad_req.status_code == 400
    assert bad_req.get_json()["error"]["code"] == "VALIDATION_ERROR"

    # Unknown flight -> 404.
    missing = client.post(
        "/api/v1/simulations",
        json={"airport_code": "HYD", "flight_id": "XX999", "delay_minutes": 60},
    )
    assert missing.status_code == 404
    assert missing.get_json()["error"]["code"] == "FLIGHT_NOT_FOUND"

    # Read-only simulation -> 201 and live DB unchanged.
    sim_res = client.post(
        "/api/v1/simulations",
        json={
            "airport_code": "BOM",
            "flight_id": "6E418",
            "disruption_type": "delay",
            "delay_minutes": 65,
            "reason": "Simulated ATC slot delay",
            "include_agent_pipeline": True,
            "is_simulation": True,
        },
    )
    assert sim_res.status_code == 201
    sim_data = sim_res.get_json()
    assert sim_data["is_simulation"] is True
    assert sim_data["persisted_to_live_db"] is False
    assert sim_data["persisted_to_simulation_store"] is False
    assert sim_data["data_source"] == "simulated"
    assert sim_data["classified_severity"] == "high"

    # Persist isolated simulation and then reset it without harming live rows.
    persisted = client.post(
        "/api/v1/simulations",
        json={
            "airport_code": "BOM",
            "flight_id": "6E418",
            "disruption_type": "delay",
            "delay_minutes": 95,
            "reason": "Persisted what-if test",
            "persist_simulation": True,
        },
    )
    assert persisted.status_code == 201
    sim_id = persisted.get_json()["simulation_id"]
    assert persisted.get_json()["persisted_to_simulation_store"] is True

    with app.app_context():
        session = app.extensions["db_session_factory"]()
        try:
            assert session.query(Disruption).filter_by(is_simulation=True).count() == 1
            assert session.query(Disruption).filter_by(is_simulation=False).count() == 1
            assert session.query(Flight).filter_by(flight_id="6E418").one().status == "on_time"
        finally:
            session.close()

    reset_res = client.post("/api/v1/simulations/reset", json={"simulation_id": sim_id})
    assert reset_res.status_code == 200
    assert reset_res.get_json()["deleted_simulations"] == 1
    assert reset_res.get_json()["live_records_modified"] is False

    with app.app_context():
        session = app.extensions["db_session_factory"]()
        try:
            assert session.query(Disruption).filter_by(is_simulation=True).count() == 0
            assert session.query(Disruption).filter_by(is_simulation=False).count() == 1
            assert session.query(OperationalHistory).filter_by(is_simulation=False).count() == 1
        finally:
            session.close()


def test_pipeline_recovery_and_reports_endpoints(client):
    pipe = client.get("/api/v1/pipeline/latest?airport=HYD")
    assert pipe.status_code == 200
    assert pipe.get_json()["execution_status"] in {"completed", "partial"}
    assert pipe.get_json()["recovery_plan"] is not None

    rec = client.get("/api/v1/recovery/latest?airport=HYD")
    assert rec.status_code == 200
    assert rec.get_json()["recovery_plan"]["plan_id"] == "REC-HYD-20261220-001"

    summary = client.get("/api/v1/reports/summary?airport=ALL&range=24h")
    assert summary.status_code == 200
    assert summary.get_json()["kpis"]["total_disruptions"] == 2
    assert len(summary.get_json()["audit_rows"]) == 1

    exp_json = client.get("/api/v1/reports/export?format=json&airport=HYD")
    assert exp_json.status_code == 200
    assert exp_json.get_json()["record_count"] == 1

    exp_csv = client.get("/api/v1/reports/export?format=csv&airport=ALL")
    assert exp_csv.status_code == 200
    assert "text/csv" in exp_csv.content_type
    assert "EVT-MOCK-001" in exp_csv.get_data(as_text=True)

    exp_bad = client.get("/api/v1/reports/export?format=xml")
    assert exp_bad.status_code == 400


def test_telemetry_endpoints_integrate_m3_adapter(app, client):
    from datetime import datetime, timezone
    from app.services.telemetry import AircraftState, TelemetryResult

    # Unconfigured OpenSky delegates to M1 OpenSkyClient mock vectors truthfully.
    all_res = client.get("/api/v1/telemetry?airport=ALL")
    assert all_res.status_code == 200
    all_data = all_res.get_json()
    assert all_data["data_source"] == "mock"
    assert all_data["count"] == 3
    assert all_data["auth_status"]["configured"] is False

    hyd_res = client.get("/api/v1/telemetry?airport=HYD")
    assert hyd_res.status_code == 200
    hyd_data = hyd_res.get_json()
    assert hyd_data["airport_code"] == "HYD"
    assert hyd_data["items"][0]["icao24"] == "80045a"
    assert hyd_data["items"][0]["callsign"] == "AIC202"

    bad_res = client.get("/api/v1/telemetry?airport=DEL")
    assert bad_res.status_code == 400
    assert bad_res.get_json()["error"]["code"] == "VALIDATION_ERROR"

    bad_body = client.post("/api/v1/telemetry/sync", json=["not", "an", "object"])
    assert bad_body.status_code == 400
    assert bad_body.get_json()["error"]["code"] == "VALIDATION_ERROR"

    bad_sync_apt = client.post("/api/v1/telemetry/sync", json={"airport_code": "DEL"})
    assert bad_sync_apt.status_code == 400
    assert bad_sync_apt.get_json()["error"]["code"] == "VALIDATION_ERROR"

    # Default M1 mock vectors do not match seeded AI202 (800abc), so no duplicate
    # or unintended flight row is created or altered.
    unmatched_sync = client.post("/api/v1/telemetry/sync", json={"airport_code": "HYD"})
    assert unmatched_sync.status_code == 200
    unmatched_data = unmatched_sync.get_json()
    assert unmatched_data["data_source"] == "mock"
    assert unmatched_data["updated_flights"] == 0
    assert unmatched_data["airports"]["HYD"]["aircraft_seen"] == 1

    # When telemetry matches a seeded flight (by icao24), sync updates its position.
    class _MatchingStubAdapter:
        auth_status = {"configured": False, "mode": "stub"}

        def fetch_airport_telemetry(self, airport_code: str) -> TelemetryResult:
            return TelemetryResult(
                airport_code=airport_code,
                aircraft=(
                    AircraftState(
                        icao24="800abc",
                        callsign="AI202",
                        origin_country="India",
                        airport_code=airport_code,
                        latitude=17.62,
                        longitude=77.25,
                        baro_altitude_m=8534.4,
                        altitude_ft=28000.0,
                        velocity_mps=215.0,
                        speed_knots=417.9,
                        heading=292.0,
                        on_ground=False,
                        captured_at_utc=datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc),
                        data_source="live",
                    ),
                ),
                data_source="live",
                captured_at_utc=datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc),
            )

        def fetch_all_airports(self):
            return {"HYD": self.fetch_airport_telemetry("HYD")}

    original_adapter = app.extensions["telemetry_adapter"]
    app.extensions["telemetry_adapter"] = _MatchingStubAdapter()
    try:
        sync_res = client.post("/api/v1/telemetry/sync", json={"airport_code": "HYD"})
    finally:
        app.extensions["telemetry_adapter"] = original_adapter

    assert sync_res.status_code == 200
    sync_data = sync_res.get_json()
    assert sync_data["data_source"] == "live"
    assert sync_data["updated_flights"] == 1
    assert sync_data["airports"]["HYD"]["aircraft_seen"] == 1

    with app.app_context():
        session = app.extensions["db_session_factory"]()
        try:
            flight = session.query(Flight).filter_by(flight_id="AI202").one()
            assert flight.latitude == 17.62
            assert flight.longitude == 77.25
            assert flight.altitude_ft == 28000.0
            assert flight.heading == 292.0
            assert flight.data_source == "live"
        finally:
            session.close()

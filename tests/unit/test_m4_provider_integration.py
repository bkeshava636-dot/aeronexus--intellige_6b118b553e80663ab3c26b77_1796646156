"""Integration tests for M1 provider adapters + M4 Flask API / disruption engine (Stage C)."""

from __future__ import annotations

import pytest

from app import create_app
from app.models import Flight
from app.services.disruption import derive_weather_severity
from app.services.providers import ProviderError, ProviderResult
from scripts.init_db import seed_database


@pytest.fixture()
def app():
    """Create a seeded test Flask app in deterministic mock mode."""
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
def client(app):
    return app.test_client()


@pytest.mark.parametrize(
    ("weather", "expected"),
    [
        (None, None),
        ({}, None),
        ({"condition": "Clear", "wind_kph": 12.0, "visibility_km": 10.0}, None),
        ({"condition": "Scattered Clouds", "wind_kph": 18.0, "visibility_km": 8.0}, None),
        ({"condition": "Light Rain", "wind_kph": 15.0, "visibility_km": 6.0}, "low"),
        ({"condition": "Haze", "wind_kph": 14.0, "visibility_km": 2.5}, "medium"),
        ({"condition": "Clear", "wind_kph": 35.0, "visibility_km": 10.0}, "medium"),
        ({"condition": "Heavy Rain", "wind_kph": 28.0, "visibility_km": 3.0}, "high"),
        ({"condition": "Clear", "wind_kph": 48.0, "visibility_km": 10.0}, "high"),
        ({"condition": "Clear", "wind_kph": 10.0, "visibility_km": 1.1}, "high"),
        ({"condition": "Thunderstorm", "wind_kph": 25.0, "visibility_km": 5.0}, "critical"),
        ({"condition": "Dense Fog", "wind_kph": 5.0, "visibility_km": 0.4}, "critical"),
        ({"condition": "Windy", "wind_kph": 70.0, "visibility_km": 8.0}, "critical"),
    ],
)
def test_derive_weather_severity_matrix(weather, expected):
    assert derive_weather_severity(weather) == expected


def test_health_and_providers_status_report_config_without_leaking_secrets():
    fake_groq_key = "gsk_TESTVALUE_DO_NOT_LEAK_1234"
    fake_weather_key = "weather_secret_value_999"
    fake_aviation_key = "aviation_secret_value_888"
    fake_twilio_sid = "AC_FAKE_SID_DO_NOT_LEAK_7777"

    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-only",
            "DATABASE_URL": "sqlite:///:memory:",
            "AUTH_REQUIRED": False,
        },
        env={
            "FLASK_ENV": "testing",
            "AERONEXUS_DATA_MODE": "mock",
            "GROQ_API_KEY": fake_groq_key,
            "WEATHER_PROVIDER": "openweathermap",
            "WEATHER_API_KEY": fake_weather_key,
            "AVIATION_PROVIDER": "aviationstack",
            "AVIATION_API_KEY": fake_aviation_key,
            "TWILIO_ACCOUNT_SID": fake_twilio_sid,
            "TWILIO_AUTH_TOKEN": "fake_twilio_token",
            "TWILIO_APPROVED_RECIPIENTS": "whatsapp:+910000000001",
        },
    )
    try:
        c = application.test_client()
        health_res = c.get("/api/v1/health")
        assert health_res.status_code == 200
        comps = health_res.get_json()["components"]
        assert comps["weather"] == "configured"
        assert comps["aviation"] == "configured"
        assert comps["llm_provider"] == "configured"
        assert comps["messaging"] == "configured"
        assert comps["telemetry"] == "mock"

        status_res = c.get("/api/v1/providers/status")
        assert status_res.status_code == 200
        raw_text = status_res.get_data(as_text=True)
        for secret in (fake_groq_key, fake_weather_key, fake_aviation_key, fake_twilio_sid, "fake_twilio_token"):
            assert secret not in raw_text

        providers = status_res.get_json()["providers"]
        assert providers["groq"]["configured"] is True
        assert providers["weather"]["provider"] == "openweathermap"
        assert providers["aviation"]["provider"] == "aviationstack"
        assert providers["twilio"]["approved_recipient_count"] == 1
        assert providers["opensky"]["configured"] is False
    finally:
        application.extensions["db_engine"].dispose()


def test_health_recognizes_keyless_openmeteo_weather_provider():
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-only",
            "DATABASE_URL": "sqlite:///:memory:",
            "AUTH_REQUIRED": False,
        },
        env={
            "FLASK_ENV": "testing",
            "WEATHER_PROVIDER": "openmeteo",
        },
    )
    try:
        comps = application.test_client().get("/api/v1/health").get_json()["components"]
        assert comps["weather"] == "configured"
        assert comps["aviation"] == "mock"
    finally:
        application.extensions["db_engine"].dispose()


def test_weather_and_schedules_endpoints_mock_and_error_handling(app, client):
    w_all = client.get("/api/v1/weather?airport=ALL")
    assert w_all.status_code == 200
    w_data = w_all.get_json()
    assert w_data["data_source"] == "mock"
    assert w_data["count"] == 3
    assert {item["airport_code"] for item in w_data["items"]} == {"HYD", "BOM", "VTZ"}
    assert all(item["weather_severity"] is None for item in w_data["items"])

    w_hyd = client.get("/api/v1/weather?airport=HYD")
    assert w_hyd.status_code == 200
    assert w_hyd.get_json()["items"][0]["provider"] == "weather_mock"

    assert client.get("/api/v1/weather?airport=DEL").status_code == 400

    s_all = client.get("/api/v1/schedules?airport=ALL")
    assert s_all.status_code == 200
    s_data = s_all.get_json()
    assert s_data["data_source"] == "mock"
    assert s_data["count"] == 4
    assert s_data["providers"] == ["aviation_mock"]

    s_bom = client.get("/api/v1/schedules?airport=BOM")
    assert s_bom.status_code == 200
    assert s_bom.get_json()["items"][0]["flight_id"] == "UK945"

    assert client.get("/api/v1/schedules?airport=DEL").status_code == 400

    class _FailingWeather:
        def get_airport_weather(self, _code: str) -> ProviderResult:
            raise ProviderError("WEATHER_UNAVAILABLE", "Upstream weather timeout", retryable=True)

    class _FailingAviation:
        def get_airport_schedules(self, _code: str) -> ProviderResult:
            raise ProviderError("AVIATION_UNAVAILABLE", "Upstream aviation timeout", retryable=True)

    orig_w = app.extensions["weather_client"]
    orig_a = app.extensions["aviation_client"]
    app.extensions["weather_client"] = _FailingWeather()
    app.extensions["aviation_client"] = _FailingAviation()
    try:
        w_err = client.get("/api/v1/weather?airport=HYD")
        assert w_err.status_code == 503
        assert w_err.get_json()["error"]["code"] == "SERVICE_UNAVAILABLE"

        a_err = client.get("/api/v1/schedules?airport=HYD")
        assert a_err.status_code == 503
        assert a_err.get_json()["error"]["code"] == "SERVICE_UNAVAILABLE"

        # Dashboard degrades gracefully without crashing when weather fails.
        dash_err = client.get("/api/v1/dashboard/summary?airport=HYD")
        assert dash_err.status_code == 200
        ops = dash_err.get_json()["operational_status"]
        assert ops["weather_data_source"] == "unavailable"
        assert "WEATHER_UNAVAILABLE" in ops["weather"]
    finally:
        app.extensions["weather_client"] = orig_w
        app.extensions["aviation_client"] = orig_a


def test_dashboard_and_detection_integrate_weather_context_without_db_mutation(app, client):
    class _PartialWeather:
        def get_airport_weather(self, code: str) -> ProviderResult:
            if code == "VTZ":
                return ProviderResult(
                    data={
                        "airport_code": "VTZ",
                        "condition": "Thunderstorm",
                        "temp_c": 26.0,
                        "wind_kph": 52.0,
                        "visibility_km": 2.0,
                    },
                    data_source="live",
                    provider="stub_weather",
                )
            raise ProviderError("WEATHER_TIMEOUT", f"Timed out for {code}", retryable=True)

    orig_w = app.extensions["weather_client"]
    app.extensions["weather_client"] = _PartialWeather()
    try:
        dash = client.get("/api/v1/dashboard/summary?airport=VTZ")
        assert dash.status_code == 200
        ops = dash.get_json()["operational_status"]
        assert ops["weather_data_source"] == "live"
        assert "Thunderstorm" in ops["weather"]

        detect = client.post("/api/v1/disruptions/detect", json={"airport_code": "ALL"})
        assert detect.status_code == 200
        body = detect.get_json()
        assert body["weather_data_source"] == "live"
        assert len(body["weather_errors"]) == 2
        vtz_dis = next(item for item in body["items"] if item["flight_id"] == "UK512")
        assert vtz_dis["context_flags"]["weather_severity"] == "critical"

        # DB row remains unchanged (read-only detection).
        with app.app_context():
            session = app.extensions["db_session_factory"]()
            try:
                uk = session.query(Flight).filter_by(flight_id="UK512").one()
                assert uk.severity == "low"
                assert uk.data_source == "mock"
            finally:
                session.close()
    finally:
        app.extensions["weather_client"] = orig_w


def test_recovery_by_id_endpoint_matches_contract(client):
    ok = client.get("/api/v1/recovery/REC-HYD-20261220-001")
    assert ok.status_code == 200
    data = ok.get_json()
    plan = data["recovery_plan"]
    assert plan["plan_id"] == "REC-HYD-20261220-001"
    # Verify M2 recovery.js / AgentState compatibility fields are present.
    assert plan["severity"] == "critical"
    assert plan["approval_status"] == "pending_review"
    assert plan["is_mock"] is True
    assert plan["fallback_triggered"] is False
    assert plan["generated_at_utc"].endswith("Z")
    assert len(plan["actions"]) == 2
    assert plan["actions"][0]["priority"] == "P1"
    assert "owner_team" in plan["actions"][0]
    assert "passenger_impact_summary" in plan
    assert "crew_impact_summary" in plan
    assert "baggage_impact_summary" in plan
    assert data["disruption"]["disruption_id"] == "DIS-HYD-20261220-001"
    assert data["flight"]["flight_id"] == "AI202"
    assert data["data_source"] == "mock"

    missing = client.get("/api/v1/recovery/REC-UNKNOWN-999")
    assert missing.status_code == 404
    assert missing.get_json()["error"]["code"] == "RESOURCE_NOT_FOUND"

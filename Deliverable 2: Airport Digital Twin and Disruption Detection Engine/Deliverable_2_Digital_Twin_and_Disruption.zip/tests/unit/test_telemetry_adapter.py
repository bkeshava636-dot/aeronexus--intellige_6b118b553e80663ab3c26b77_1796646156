"""Unit tests for M3 OpenSky telemetry adapter (D2.3: 2.3.1–2.3.3)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.config import load_config
from app.models import Airport, Flight, create_db_engine, create_session_factory, init_db
from app.services.telemetry import (
    OpenSkyTelemetryAdapter,
    normalize_state_vector,
    sync_flight_telemetry,
)

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "opensky_sample.json"


def _load_fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def _live_config():
    return load_config(
        {
            "OPENSKY_CLIENT_ID": "test_client_id",
            "OPENSKY_CLIENT_SECRET": "test_client_secret",
        },
        load_dotenv_file=False,
    ).opensky


def test_auth_status_masks_credentials():
    mock_adapter = OpenSkyTelemetryAdapter(load_config({}, load_dotenv_file=False).opensky)
    assert mock_adapter.auth_status["configured"] is False
    assert mock_adapter.auth_status["mode"] == "mock"
    assert mock_adapter.auth_status["client_id"] == "<not-set>"

    live_adapter = OpenSkyTelemetryAdapter(_live_config())
    assert live_adapter.auth_status["configured"] is True
    assert live_adapter.auth_status["mode"] == "oauth2_client_credentials"
    assert "test_client_id" not in live_adapter.auth_status["client_id"]


def test_unconfigured_opensky_returns_mock_mode_for_all_airports():
    adapter = OpenSkyTelemetryAdapter(load_config({}, load_dotenv_file=False).opensky)
    results = adapter.fetch_all_airports()
    assert set(results.keys()) == {"HYD", "BOM", "VTZ"}
    for code, res in results.items():
        assert res.airport_code == code
        assert res.data_source == "mock"
        assert res.fallback_used is False
        assert len(res.aircraft) >= 1
        assert res.to_dict()["data_source"] == "mock"


def test_unsupported_airport_raises_value_error():
    adapter = OpenSkyTelemetryAdapter(load_config({}, load_dotenv_file=False).opensky)
    with pytest.raises(ValueError, match="Unsupported airport code"):
        adapter.fetch_airport_telemetry("DEL")


def test_live_oauth2_flow_normalises_vectors_and_reuses_cached_token():
    fixture = _load_fixture()
    token_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal token_calls
        if "openid-connect/token" in str(request.url):
            token_calls += 1
            return httpx.Response(
                200, json={"access_token": "tok_live_123", "expires_in": 300}
            )
        assert request.headers.get("Authorization") == "Bearer tok_live_123"
        return httpx.Response(200, json=fixture)

    adapter = OpenSkyTelemetryAdapter(
        _live_config(),
        transport=httpx.MockTransport(handler),
    )

    first = adapter.fetch_airport_telemetry("HYD")
    second = adapter.fetch_airport_telemetry("BOM")

    assert token_calls == 1
    assert first.data_source == "live"
    assert second.data_source == "live"
    assert len(first.aircraft) == 2
    assert first.skipped_count == 0  # short malformed row already filtered by M1 OpenSkyClient
    ai202 = first.aircraft[0]
    assert ai202.icao24 == "800abc"
    assert ai202.callsign == "AI202"
    assert ai202.altitude_ft == pytest.approx(4921.3, rel=1e-3)
    assert ai202.speed_knots == pytest.approx(233.3, rel=1e-3)
    # Out-of-range coordinates in row 2 are safely cleared to None.
    assert first.aircraft[1].latitude is None
    assert first.aircraft[1].longitude is None


def test_normalize_raw_list_and_malformed_inputs():
    fixture = _load_fixture()
    vec = normalize_state_vector(
        fixture["states"][0],
        airport_code="HYD",
        data_source="live",
    )
    assert vec is not None
    assert vec.callsign == "AI202"
    assert vec.heading == 292.5
    assert vec.captured_at_utc.tzinfo == timezone.utc
    assert normalize_state_vector(fixture["states"][2], airport_code="HYD", data_source="live") is None
    assert normalize_state_vector("not-a-vector", airport_code="HYD", data_source="live") is None


@pytest.mark.parametrize(
    ("exc_or_response", "expected_code"),
    [
        (httpx.ReadTimeout("timeout"), "OPENSKY_TIMEOUT"),
        (httpx.ConnectError("offline"), "OPENSKY_UNAVAILABLE"),
        (httpx.Response(429, text="rate limited"), "OPENSKY_RATE_LIMIT"),
        (httpx.Response(503, text="down"), "OPENSKY_HTTP_ERROR"),
        (httpx.Response(200, text="not-json"), "OPENSKY_MALFORMED"),
    ],
)
def test_failure_modes_fall_back_to_mock(exc_or_response, expected_code):
    def handler(request: httpx.Request) -> httpx.Response:
        if "openid-connect/token" in str(request.url):
            return httpx.Response(200, json={"access_token": "tok_ok", "expires_in": 300})
        if isinstance(exc_or_response, Exception):
            raise exc_or_response
        return exc_or_response

    adapter = OpenSkyTelemetryAdapter(
        _live_config(),
        transport=httpx.MockTransport(handler),
        fallback_to_mock=True,
    )
    res = adapter.fetch_airport_telemetry("HYD")
    assert res.data_source == "mock"
    assert res.fallback_used is True
    assert res.error_code == expected_code
    assert len(res.aircraft) >= 1


def test_auth_failure_returns_unavailable_when_mock_fallback_disabled():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid_client"})

    adapter = OpenSkyTelemetryAdapter(
        _live_config(),
        transport=httpx.MockTransport(handler),
        fallback_to_mock=False,
    )
    res = adapter.fetch_airport_telemetry("BOM")
    assert res.data_source == "unavailable"
    assert res.fallback_used is True
    assert res.error_code == "OPENSKY_AUTH_ERROR"
    assert res.aircraft == ()


def test_failure_prefers_recent_live_cache_before_mock():
    should_fail = False
    fixture = _load_fixture()

    def handler(request: httpx.Request) -> httpx.Response:
        if "openid-connect/token" in str(request.url):
            return httpx.Response(200, json={"access_token": "tok_ok", "expires_in": 300})
        if should_fail:
            return httpx.Response(429, text="rate limited")
        return httpx.Response(200, json=fixture)

    adapter = OpenSkyTelemetryAdapter(
        _live_config(),
        transport=httpx.MockTransport(handler),
        cache_ttl_seconds=60.0,
    )
    live_res = adapter.fetch_airport_telemetry("HYD")
    assert live_res.data_source == "live"

    should_fail = True
    cached_res = adapter.fetch_airport_telemetry("HYD")
    assert cached_res.data_source == "cached"
    assert cached_res.fallback_used is True
    assert cached_res.error_code == "OPENSKY_RATE_LIMIT"
    assert cached_res.aircraft[0].data_source == "cached"


def test_sync_flight_telemetry_updates_matching_db_flight():
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    factory = create_session_factory(engine)
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)

    with factory() as session:
        session.add_all(
            [
                Airport(
                    code="HYD",
                    icao_code="VOHS",
                    name="RGIA",
                    city="Hyderabad",
                    latitude=17.2403,
                    longitude=78.4294,
                ),
                Airport(
                    code="BOM",
                    icao_code="VABB",
                    name="CSMIA",
                    city="Mumbai",
                    latitude=19.0896,
                    longitude=72.8656,
                ),
            ]
        )
        session.flush()
        flight = Flight(
            flight_id="AI202",
            flight_number="AI202",
            airline="Air India",
            airport_code="HYD",
            origin_code="HYD",
            destination_code="BOM",
            icao24="800abc",
            scheduled_departure_utc=now,
            scheduled_arrival_utc=now + timedelta(minutes=90),
            data_source="mock",
        )
        session.add(flight)
        session.commit()

        fixture = _load_fixture()

        def handler(request: httpx.Request) -> httpx.Response:
            if "openid-connect/token" in str(request.url):
                return httpx.Response(
                    200, json={"access_token": "tok_ok", "expires_in": 300}
                )
            return httpx.Response(200, json=fixture)

        adapter = OpenSkyTelemetryAdapter(
            _live_config(),
            transport=httpx.MockTransport(handler),
        )
        telemetry = adapter.fetch_airport_telemetry("HYD")
        updated = sync_flight_telemetry(session, telemetry)
        session.commit()

        assert updated == 1
        assert flight.data_source == "live"
        assert flight.latitude == pytest.approx(17.2403)
        assert flight.longitude == pytest.approx(78.4294)
        assert flight.altitude_ft == pytest.approx(4921.3, rel=1e-3)
    engine.dispose()

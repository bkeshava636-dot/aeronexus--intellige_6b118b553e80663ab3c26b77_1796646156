"""Unit tests for aviation, weather, OpenSky, and Twilio provider adapters."""

from __future__ import annotations

import httpx
import pytest

from app.config import load_config
from app.services.providers import (
    OpenSkyClient,
    ProviderError,
    TwilioWhatsAppClient,
    create_aviation_client,
    create_weather_client,
    mask_secret,
)


def test_mask_secret_redacts_values():
    assert mask_secret(None) == "<not-set>"
    assert mask_secret("short") == "***"
    assert mask_secret("gsk_1234567890abcd") == "gsk***cd"


@pytest.mark.parametrize("airport", ["HYD", "BOM", "VTZ"])
def test_aviation_and_weather_mock_adapters(airport: str):
    cfg = load_config({}, load_dotenv_file=False)
    aviation = create_aviation_client(cfg.aviation)
    weather = create_weather_client(cfg.weather)

    av_res = aviation.get_airport_schedules(airport)
    wx_res = weather.get_airport_weather(airport)

    assert av_res.data_source == "mock"
    assert len(av_res.data) >= 1
    assert wx_res.data_source == "mock"
    assert wx_res.data["airport_code"] == airport


def test_aviation_live_adapter_normalization():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "flight_status": "active",
                        "airline": {"name": "Air India"},
                        "flight": {"iata": "AI202"},
                        "departure": {"iata": "HYD", "delay": 15},
                        "arrival": {"iata": "BOM"},
                    }
                ]
            },
        )

    cfg = load_config(
        {"AVIATION_PROVIDER": "aviationstack", "AVIATION_API_KEY": "av_test_key"},
        load_dotenv_file=False,
    )
    client = create_aviation_client(cfg.aviation, transport=httpx.MockTransport(handler))
    res = client.get_airport_schedules("HYD")

    assert res.data_source == "live"
    assert res.data[0]["flight_id"] == "AI202"
    assert res.data[0]["delay_minutes"] == 15


def test_opensky_mock_and_oauth2_live_paths():
    mock_cfg = load_config({}, load_dotenv_file=False).opensky
    mock_client = OpenSkyClient(mock_cfg)
    mock_res = mock_client.get_states_for_airport("HYD")
    assert mock_res.data_source == "mock"
    assert len(mock_res.data) == 1

    def handler(request: httpx.Request) -> httpx.Response:
        if "openid-connect/token" in str(request.url):
            return httpx.Response(200, json={"access_token": "tok_123", "expires_in": 300})
        return httpx.Response(
            200,
            json={
                "states": [
                    ["80045a", "AIC202 ", "India", 0, 0, 78.43, 17.24, 1500.0, False, 120.0]
                ]
            },
        )

    live_cfg = load_config(
        {"OPENSKY_CLIENT_ID": "cid", "OPENSKY_CLIENT_SECRET": "csec"},
        load_dotenv_file=False,
    ).opensky
    live_client = OpenSkyClient(live_cfg, transport=httpx.MockTransport(handler))
    live_res = live_client.get_states_for_airport("HYD")

    assert live_res.data_source == "live"
    assert live_res.data[0]["callsign"] == "AIC202"


def test_twilio_sandbox_requires_approved_recipient_and_supports_mock():
    cfg = load_config(
        {
            "TWILIO_SANDBOX_MODE": "true",
            "TWILIO_APPROVED_RECIPIENTS": "whatsapp:+919999999999",
        },
        load_dotenv_file=False,
    ).twilio
    client = TwilioWhatsAppClient(cfg)

    with pytest.raises(ProviderError) as exc_info:
        client.send_whatsapp_message("+918888888888", "Test message")
    assert exc_info.value.code == "TWILIO_RECIPIENT_NOT_APPROVED"

    res = client.send_whatsapp_message("+919999999999", "Flight AI202 delayed 30m")
    assert res.data_source == "mock"
    assert res.data["status"] == "simulated_mock"

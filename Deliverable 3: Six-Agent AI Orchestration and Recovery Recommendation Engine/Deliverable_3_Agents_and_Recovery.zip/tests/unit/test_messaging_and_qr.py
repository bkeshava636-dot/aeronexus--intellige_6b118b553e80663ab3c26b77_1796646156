"""Unit tests for M5 Twilio WhatsApp notifications and QR/rebooking links (3.3.2 & 3.3.3)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx

from app.config import TwilioConfig
from app.services.messaging import (
    WhatsAppNotificationService,
    format_disruption_message,
    generate_passenger_links,
    generate_signed_token,
    mask_phone_number,
    verify_signed_token,
)
from app.services.providers.twilio_client import TwilioWhatsAppClient


def _twilio_config(*, configured: bool = False, sandbox: bool = True, approved: tuple[str, ...] = ("+919900001234",)):
    return TwilioConfig(
        account_sid="AC123456" if configured else None,
        auth_token="secret-token" if configured else None,
        whatsapp_from="whatsapp:+14155238886",
        sandbox_mode=sandbox,
        approved_recipients=approved,
        timeout_seconds=5.0,
    )


def test_mask_phone_number_hides_pii():
    masked = mask_phone_number("whatsapp:+919900001234")
    assert masked.endswith("1234")
    assert "990000" not in masked


def test_format_disruption_message_does_not_claim_unconfirmed_booking():
    msg = format_disruption_message(
        passenger_name="Asha",
        flight_id="AI202",
        airport_code="HYD",
        disruption_summary="Delayed by 60 minutes.",
        revised_departure="18:30 IST",
        recommended_gate="B04",
        rebooking_url="http://127.0.0.1:5000/passengers?mode=rebook",
        qr_checkin_url="http://127.0.0.1:5000/passengers?mode=checkin",
        booking_confirmed=False,
    )
    assert "pending confirmation" in msg.lower()
    assert "Gate: B04" in msg
    assert "Revised Departure: 18:30 IST" in msg


def test_whatsapp_service_simulated_in_sandbox_unconfigured():
    client = TwilioWhatsAppClient(_twilio_config(configured=False, sandbox=True))
    service = WhatsAppNotificationService(twilio_client=client)
    record = service.send_disruption_update(
        to_number="+919900001234",
        passenger_name="Asha",
        flight_id="AI202",
        airport_code="HYD",
        disruption_summary="Delayed 45 min due to weather.",
    )
    assert record["status"] == "simulated"
    assert record["channel"] == "whatsapp"
    assert record["recipient_masked"].endswith("1234")


def test_whatsapp_service_rejects_unapproved_sandbox_recipient():
    client = TwilioWhatsAppClient(_twilio_config(configured=True, sandbox=True, approved=("+919900009999",)))
    service = WhatsAppNotificationService(twilio_client=client)
    record = service.send_disruption_update(
        to_number="+919900001234",
        passenger_name="Asha",
        flight_id="AI202",
        airport_code="HYD",
        disruption_summary="Delayed 45 min.",
    )
    assert record["status"] == "failed"


def test_whatsapp_service_sends_live_when_configured():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"sid": "SM999", "status": "queued"})

    client = TwilioWhatsAppClient(
        _twilio_config(configured=True, sandbox=True, approved=("+919900001234",)),
        transport=httpx.MockTransport(handler),
    )
    service = WhatsAppNotificationService(twilio_client=client)
    record = service.send_disruption_update(
        to_number="+919900001234",
        passenger_name="Asha",
        flight_id="AI202",
        airport_code="HYD",
        disruption_summary="Revised departure 19:00 IST.",
    )
    assert record["status"] == "sent"


def test_signed_token_roundtrip_and_tamper_detection():
    token = generate_signed_token(
        pnr="AB12CD",
        flight_id="AI202",
        action="rebook",
        secret_key="unit-test-secret",
        ttl_seconds=600,
    )
    payload = verify_signed_token(token, secret_key="unit-test-secret")
    assert payload is not None
    assert payload["pnr"] == "AB12CD"
    assert payload["flight_id"] == "AI202"
    assert payload["action"] == "rebook"

    assert verify_signed_token(token + "x", secret_key="unit-test-secret") is None
    assert verify_signed_token(token, secret_key="wrong-secret") is None


def test_generate_passenger_links_and_qr_svg():
    links = generate_passenger_links(
        pnr="VTZ777",
        flight_id="6E102",
        airport_code="VTZ",
        base_url="https://demo.aeronexus.local",
        secret_key="unit-test-secret",
        booking_confirmed=False,
    )
    parsed_checkin = urlparse(links.qr_checkin_url)
    parsed_rebook = urlparse(links.rebooking_url)
    assert parsed_checkin.path == "/passengers"
    assert parsed_rebook.path == "/passengers"
    assert parse_qs(parsed_checkin.query)["mode"] == ["checkin"]
    assert parse_qs(parsed_rebook.query)["mode"] == ["rebook"]
    assert links.booking_status == "pending_confirmation"
    assert "<svg" in links.qr_svg
    assert links.qr_data_uri.startswith("data:image/svg+xml;base64,")

"""Twilio WhatsApp notification service reusing M1's wrapper (Subtask 3.3.2).

Enforces sandbox/approved-recipient rules via ``TwilioWhatsAppClient``, masks
phone numbers in returned ``NotificationRecord`` entries, and reports truthful
delivery status (``sent``, ``simulated``, ``not_configured``, or ``failed``).
"""

from __future__ import annotations

from typing import Optional
from uuid import uuid4

from app.config import load_config
from app.services.agents.state import NotificationRecord, utc_now_iso
from app.services.providers.base import ProviderError
from app.services.providers.twilio_client import TwilioWhatsAppClient


def mask_phone_number(number: str) -> str:
    """Mask a phone number so raw PII is never stored in logs or NotificationRecords."""
    clean = (number or "").replace("whatsapp:", "").strip()
    if len(clean) <= 4:
        return "****"
    return f"{'*' * max(2, len(clean) - 4)}{clean[-4:]}"


def format_disruption_message(
    *,
    passenger_name: str,
    flight_id: str,
    airport_code: str,
    disruption_summary: str,
    revised_departure: Optional[str] = None,
    recommended_gate: Optional[str] = None,
    rebooking_url: Optional[str] = None,
    qr_checkin_url: Optional[str] = None,
    booking_confirmed: bool = False,
) -> str:
    """Format a concise WhatsApp disruption update with optional links."""
    lines = [
        f"AeroNexus Update — Flight {flight_id} ({airport_code})",
        f"Hello {passenger_name or 'Passenger'},",
        disruption_summary.strip(),
    ]
    if revised_departure:
        lines.append(f"Revised Departure: {revised_departure}")
    if recommended_gate:
        lines.append(f"Assigned Gate: {recommended_gate}")
    if rebooking_url:
        status_note = (
            "Confirmed booking details:"
            if booking_confirmed
            else "Review rebooking options (pending confirmation):"
        )
        lines.append(f"{status_note} {rebooking_url}")
    if qr_checkin_url:
        lines.append(f"QR Check-In: {qr_checkin_url}")
    return "\n".join(lines)


class WhatsAppNotificationService:
    """High-level passenger disruption notification service backed by M1's Twilio client."""

    def __init__(self, twilio_client: Optional[TwilioWhatsAppClient] = None) -> None:
        self._client = twilio_client or TwilioWhatsAppClient(load_config().twilio)

    def send_disruption_update(
        self,
        *,
        to_number: str,
        passenger_name: str,
        flight_id: str,
        airport_code: str,
        disruption_summary: str,
        revised_departure: Optional[str] = None,
        recommended_gate: Optional[str] = None,
        rebooking_url: Optional[str] = None,
        qr_checkin_url: Optional[str] = None,
        template_type: str = "delay_alert",
        booking_confirmed: bool = False,
    ) -> NotificationRecord:
        """Send a WhatsApp update and return a canonical ``NotificationRecord``."""
        body = format_disruption_message(
            passenger_name=passenger_name,
            flight_id=flight_id,
            airport_code=airport_code,
            disruption_summary=disruption_summary,
            revised_departure=revised_departure,
            recommended_gate=recommended_gate,
            rebooking_url=rebooking_url,
            qr_checkin_url=qr_checkin_url,
            booking_confirmed=booking_confirmed,
        )
        notification_id = f"NTF-{uuid4().hex[:8].upper()}"
        masked = mask_phone_number(to_number)
        timestamp = utc_now_iso()

        try:
            result = self._client.send_whatsapp_message(to=to_number, body=body)
            if result.data_source == "live":
                status = "sent"
            else:
                status = "simulated" if self._client.config.sandbox_mode else "not_configured"
        except ProviderError:
            status = "failed"

        return {
            "notification_id": notification_id,
            "channel": "whatsapp",
            "recipient_masked": masked,
            "template_type": template_type,
            "status": status,  # type: ignore[typeddict-item]
            "rebooking_url": rebooking_url,
            "qr_checkin_url": qr_checkin_url,
            "timestamp_utc": timestamp,
        }

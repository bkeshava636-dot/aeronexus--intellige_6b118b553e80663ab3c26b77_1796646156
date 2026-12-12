"""Twilio WhatsApp service client wrapper with sandbox and approved-recipient safety."""

from __future__ import annotations

import httpx

from app.config import TwilioConfig
from app.services.providers.base import ProviderError, ProviderResult


class TwilioWhatsAppClient:
    """Shared Twilio WhatsApp wrapper for sandbox/test and live messaging."""

    def __init__(
        self,
        config: TwilioConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._transport = transport

    @staticmethod
    def _normalize_whatsapp_number(number: str) -> str:
        stripped = number.strip()
        if not stripped.startswith("whatsapp:"):
            return f"whatsapp:{stripped}"
        return stripped

    def _is_recipient_approved(self, recipient: str) -> bool:
        normalized = self._normalize_whatsapp_number(recipient)
        approved = {self._normalize_whatsapp_number(r) for r in self.config.approved_recipients}
        return normalized in approved

    def send_whatsapp_message(self, to: str, body: str) -> ProviderResult:
        """Send a WhatsApp message, enforcing sandbox/approved recipient rules."""
        if not to or not to.strip():
            raise ProviderError("TWILIO_INVALID_RECIPIENT", "Recipient number is required.")
        if not body or not body.strip():
            raise ProviderError("TWILIO_EMPTY_MESSAGE", "Message body cannot be empty.")

        normalized_to = self._normalize_whatsapp_number(to)
        if self.config.sandbox_mode and not self._is_recipient_approved(normalized_to):
            raise ProviderError(
                "TWILIO_RECIPIENT_NOT_APPROVED",
                "Recipient is not in TWILIO_APPROVED_RECIPIENTS while sandbox mode is enabled.",
            )

        if not self.config.is_configured:
            return ProviderResult(
                data={
                    "sid": "MOCK_SID_0000",
                    "to": normalized_to,
                    "from": self._normalize_whatsapp_number(self.config.whatsapp_from),
                    "status": "simulated_mock",
                    "sandbox_mode": self.config.sandbox_mode,
                },
                data_source="mock",
                provider="twilio_whatsapp",
            )

        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.config.account_sid}/Messages.json"
        try:
            with httpx.Client(
                timeout=self.config.timeout_seconds,
                transport=self._transport,
            ) as client:
                response = client.post(
                    url,
                    auth=(self.config.account_sid or "", self.config.auth_token or ""),
                    data={
                        "From": self._normalize_whatsapp_number(self.config.whatsapp_from),
                        "To": normalized_to,
                        "Body": body,
                    },
                )
        except httpx.RequestError as exc:
            raise ProviderError("TWILIO_UNAVAILABLE", f"Twilio request failed: {exc}", retryable=True) from exc

        if response.status_code not in (200, 201):
            raise ProviderError(
                "TWILIO_HTTP_ERROR",
                f"Twilio API returned HTTP {response.status_code}",
                status_code=response.status_code,
                retryable=response.status_code >= 500 or response.status_code == 429,
            )

        payload = response.json()
        return ProviderResult(
            data={
                "sid": payload.get("sid"),
                "to": payload.get("to", normalized_to),
                "from": payload.get("from", self.config.whatsapp_from),
                "status": payload.get("status", "queued"),
                "sandbox_mode": self.config.sandbox_mode,
            },
            data_source="live",
            provider="twilio_whatsapp",
        )

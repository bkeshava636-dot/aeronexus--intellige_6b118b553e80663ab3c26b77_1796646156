"""Aviation schedule provider adapter interface, mock adapter, and HTTP client."""

from __future__ import annotations

from typing import Any, Protocol

import httpx

from app.config import SUPPORTED_AIRPORTS, AviationConfig
from app.services.providers.base import ProviderError, ProviderResult

_MOCK_SCHEDULES: dict[str, list[dict[str, Any]]] = {
    "HYD": [
        {
            "flight_id": "AI202",
            "airline": "Air India",
            "origin": "HYD",
            "destination": "BOM",
            "status": "scheduled",
            "delay_minutes": 0,
        },
        {
            "flight_id": "6E415",
            "airline": "IndiGo",
            "origin": "HYD",
            "destination": "VTZ",
            "status": "delayed",
            "delay_minutes": 25,
        },
    ],
    "BOM": [
        {
            "flight_id": "UK945",
            "airline": "Vistara",
            "origin": "BOM",
            "destination": "HYD",
            "status": "scheduled",
            "delay_minutes": 0,
        },
    ],
    "VTZ": [
        {
            "flight_id": "6E712",
            "airline": "IndiGo",
            "origin": "VTZ",
            "destination": "HYD",
            "status": "scheduled",
            "delay_minutes": 0,
        },
    ],
}


class AviationProvider(Protocol):
    """Protocol for aviation schedule adapters."""

    def get_airport_schedules(self, airport_code: str) -> ProviderResult:
        ...


def _validate_airport(airport_code: str) -> str:
    code = airport_code.strip().upper()
    if code not in SUPPORTED_AIRPORTS:
        raise ProviderError(
            "UNSUPPORTED_AIRPORT",
            f"Airport '{airport_code}' is not in supported airports: {', '.join(SUPPORTED_AIRPORTS)}",
        )
    return code


class MockAviationClient:
    """Deterministic mock aviation schedule adapter for HYD, BOM, and VTZ."""

    def get_airport_schedules(self, airport_code: str) -> ProviderResult:
        code = _validate_airport(airport_code)
        return ProviderResult(
            data=list(_MOCK_SCHEDULES[code]),
            data_source="mock",
            provider="aviation_mock",
        )


class AviationStackClient:
    """AviationStack HTTP adapter behind the shared AviationProvider interface."""

    def __init__(
        self,
        config: AviationConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._transport = transport
        self._mock = MockAviationClient()

    def get_airport_schedules(self, airport_code: str) -> ProviderResult:
        code = _validate_airport(airport_code)
        if not self.config.is_configured:
            return self._mock.get_airport_schedules(code)

        try:
            with httpx.Client(
                base_url=self.config.base_url,
                timeout=self.config.timeout_seconds,
                transport=self._transport,
            ) as client:
                response = client.get(
                    "/flights",
                    params={"access_key": self.config.api_key, "dep_iata": code, "limit": 20},
                )
            if response.status_code != 200:
                raise ProviderError(
                    "AVIATION_HTTP_ERROR",
                    f"Aviation provider returned HTTP {response.status_code}",
                    status_code=response.status_code,
                    retryable=response.status_code >= 500 or response.status_code == 429,
                )
            payload = response.json()
            raw_flights = payload.get("data", [])
            normalized = [
                {
                    "flight_id": (item.get("flight") or {}).get("iata") or "UNKNOWN",
                    "airline": (item.get("airline") or {}).get("name") or "Unknown",
                    "origin": (item.get("departure") or {}).get("iata") or code,
                    "destination": (item.get("arrival") or {}).get("iata") or "UNKNOWN",
                    "status": item.get("flight_status") or "unknown",
                    "delay_minutes": (item.get("departure") or {}).get("delay") or 0,
                }
                for item in raw_flights
            ]
            return ProviderResult(
                data=normalized,
                data_source="live",
                provider="aviationstack",
            )
        except httpx.RequestError as exc:
            raise ProviderError(
                "AVIATION_UNAVAILABLE",
                f"Aviation provider request failed: {exc}",
                retryable=True,
            ) from exc


def create_aviation_client(
    config: AviationConfig,
    *,
    transport: httpx.BaseTransport | None = None,
) -> AviationProvider:
    """Return the configured aviation adapter, defaulting to mock when pending."""
    if config.provider == "aviationstack" and config.is_configured:
        return AviationStackClient(config, transport=transport)
    return MockAviationClient()

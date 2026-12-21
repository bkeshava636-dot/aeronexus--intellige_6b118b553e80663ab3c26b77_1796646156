"""OpenSky Network OAuth2 and state vector client wrapper (M1 configuration boundary)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.config import SUPPORTED_AIRPORTS, OpenSkyConfig
from app.services.providers.base import ProviderError, ProviderResult

_MOCK_VECTORS: dict[str, list[dict[str, Any]]] = {
    "HYD": [
        {
            "icao24": "80045a",
            "callsign": "AIC202",
            "origin_country": "India",
            "latitude": 17.245,
            "longitude": 78.431,
            "baro_altitude_m": 1200.0,
            "velocity_mps": 115.0,
            "on_ground": False,
        }
    ],
    "BOM": [
        {
            "icao24": "80091b",
            "callsign": "VTI945",
            "origin_country": "India",
            "latitude": 19.092,
            "longitude": 72.868,
            "baro_altitude_m": 950.0,
            "velocity_mps": 108.0,
            "on_ground": False,
        }
    ],
    "VTZ": [
        {
            "icao24": "80077c",
            "callsign": "IGO712",
            "origin_country": "India",
            "latitude": 17.724,
            "longitude": 83.226,
            "baro_altitude_m": 0.0,
            "velocity_mps": 0.0,
            "on_ground": True,
        }
    ],
}


class OpenSkyClient:
    """Isolated OpenSky Network client supporting OAuth2 client credentials and mock mode."""

    def __init__(
        self,
        config: OpenSkyConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._transport = transport
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0

    def _fetch_token(self, client: httpx.Client) -> str:
        now = time.monotonic()
        if self._access_token and now < self._token_expires_at:
            return self._access_token

        response = client.post(
            self.config.token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
            },
        )
        if response.status_code != 200:
            raise ProviderError(
                "OPENSKY_AUTH_ERROR",
                f"OpenSky OAuth2 token request failed with HTTP {response.status_code}.",
                status_code=response.status_code,
                retryable=response.status_code >= 500,
            )
        body = response.json()
        token = body.get("access_token")
        if not token:
            raise ProviderError("OPENSKY_AUTH_ERROR", "OpenSky token response missing access_token.")
        expires_in = float(body.get("expires_in", 300))
        self._access_token = token
        self._token_expires_at = now + max(expires_in - 30.0, 10.0)
        return token

    def get_states_for_airport(self, airport_code: str, *, radius_deg: float = 0.5) -> ProviderResult:
        """Retrieve state vectors near a supported airport (HYD, BOM, VTZ)."""
        code = airport_code.strip().upper()
        if code not in SUPPORTED_AIRPORTS:
            raise ProviderError(
                "UNSUPPORTED_AIRPORT",
                f"Airport '{airport_code}' is not supported.",
            )

        if not self.config.is_configured:
            return ProviderResult(
                data=list(_MOCK_VECTORS[code]),
                data_source="mock",
                provider="opensky",
            )

        meta = SUPPORTED_AIRPORTS[code]
        lat = float(meta["lat"])
        lon = float(meta["lon"])
        params = {
            "lamin": lat - radius_deg,
            "lamax": lat + radius_deg,
            "lomin": lon - radius_deg,
            "lomax": lon + radius_deg,
        }

        try:
            with httpx.Client(
                timeout=self.config.timeout_seconds,
                transport=self._transport,
            ) as client:
                token = self._fetch_token(client)
                response = client.get(
                    f"{self.config.base_url}/states/all",
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                )
        except httpx.TimeoutException as exc:
            raise ProviderError("OPENSKY_TIMEOUT", f"OpenSky request timed out: {exc}", retryable=True) from exc
        except httpx.RequestError as exc:
            raise ProviderError("OPENSKY_UNAVAILABLE", f"OpenSky request failed: {exc}", retryable=True) from exc

        if response.status_code == 429:
            raise ProviderError("OPENSKY_RATE_LIMIT", "OpenSky rate limit exceeded.", status_code=429, retryable=True)
        if response.status_code != 200:
            raise ProviderError(
                "OPENSKY_HTTP_ERROR",
                f"OpenSky returned HTTP {response.status_code}.",
                status_code=response.status_code,
                retryable=response.status_code >= 500,
            )

        try:
            raw_states = (response.json() or {}).get("states") or []
        except ValueError as exc:
            raise ProviderError("OPENSKY_MALFORMED", f"Invalid JSON from OpenSky: {exc}") from exc

        vectors = [
            {
                "icao24": row[0],
                "callsign": (row[1] or "").strip(),
                "origin_country": row[2],
                "longitude": row[5],
                "latitude": row[6],
                "baro_altitude_m": row[7],
                "on_ground": bool(row[8]),
                "velocity_mps": row[9],
            }
            for row in raw_states
            if isinstance(row, list) and len(row) >= 10
        ]
        return ProviderResult(data=vectors, data_source="live", provider="opensky")

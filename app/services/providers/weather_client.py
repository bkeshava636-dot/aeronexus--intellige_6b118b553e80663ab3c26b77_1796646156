"""Weather provider adapter interface, mock adapter, and live HTTP clients."""

from __future__ import annotations

from typing import Any, Protocol

import httpx

from app.config import SUPPORTED_AIRPORTS, WeatherConfig
from app.services.providers.base import ProviderError, ProviderResult

_MOCK_WEATHER: dict[str, dict[str, Any]] = {
    "HYD": {"airport_code": "HYD", "condition": "Clear", "temp_c": 29.0, "wind_kph": 12.0, "visibility_km": 10.0},
    "BOM": {"airport_code": "BOM", "condition": "Scattered Clouds", "temp_c": 31.0, "wind_kph": 18.0, "visibility_km": 8.0},
    "VTZ": {"airport_code": "VTZ", "condition": "Coastal Breeze", "temp_c": 30.0, "wind_kph": 20.0, "visibility_km": 9.0},
}


class WeatherProvider(Protocol):
    """Protocol for airport weather adapters."""

    def get_airport_weather(self, airport_code: str) -> ProviderResult:
        ...


def _validate_airport(airport_code: str) -> str:
    code = airport_code.strip().upper()
    if code not in SUPPORTED_AIRPORTS:
        raise ProviderError(
            "UNSUPPORTED_AIRPORT",
            f"Airport '{airport_code}' is not in supported airports: {', '.join(SUPPORTED_AIRPORTS)}",
        )
    return code


class MockWeatherClient:
    """Deterministic mock weather adapter for HYD, BOM, and VTZ."""

    def get_airport_weather(self, airport_code: str) -> ProviderResult:
        code = _validate_airport(airport_code)
        return ProviderResult(
            data=dict(_MOCK_WEATHER[code]),
            data_source="mock",
            provider="weather_mock",
        )


class OpenWeatherMapClient:
    """OpenWeatherMap adapter using WEATHER_API_KEY."""

    def __init__(
        self,
        config: WeatherConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._transport = transport

    def get_airport_weather(self, airport_code: str) -> ProviderResult:
        code = _validate_airport(airport_code)
        if not self.config.api_key:
            raise ProviderError("WEATHER_NOT_CONFIGURED", "WEATHER_API_KEY is not set.")

        meta = SUPPORTED_AIRPORTS[code]
        try:
            with httpx.Client(
                base_url=self.config.base_url,
                timeout=self.config.timeout_seconds,
                transport=self._transport,
            ) as client:
                response = client.get(
                    "/weather",
                    params={
                        "lat": meta["lat"],
                        "lon": meta["lon"],
                        "appid": self.config.api_key,
                        "units": "metric",
                    },
                )
            if response.status_code != 200:
                raise ProviderError(
                    "WEATHER_HTTP_ERROR",
                    f"OpenWeatherMap returned HTTP {response.status_code}",
                    status_code=response.status_code,
                    retryable=response.status_code >= 500 or response.status_code == 429,
                )
            body = response.json()
            weather_list = body.get("weather") or [{}]
            main = body.get("main") or {}
            wind = body.get("wind") or {}
            return ProviderResult(
                data={
                    "airport_code": code,
                    "condition": weather_list[0].get("main", "Unknown"),
                    "temp_c": main.get("temp"),
                    "wind_kph": round(float(wind.get("speed", 0.0)) * 3.6, 1),
                    "visibility_km": round(float(body.get("visibility", 10000)) / 1000.0, 1),
                },
                data_source="live",
                provider="openweathermap",
            )
        except httpx.RequestError as exc:
            raise ProviderError("WEATHER_UNAVAILABLE", f"Weather request failed: {exc}", retryable=True) from exc


class OpenMeteoWeatherClient:
    """Keyless Open-Meteo adapter as a low-friction live weather option."""

    def __init__(
        self,
        config: WeatherConfig,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self._transport = transport

    def get_airport_weather(self, airport_code: str) -> ProviderResult:
        code = _validate_airport(airport_code)
        meta = SUPPORTED_AIRPORTS[code]
        try:
            with httpx.Client(
                timeout=self.config.timeout_seconds,
                transport=self._transport,
            ) as client:
                response = client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": meta["lat"],
                        "longitude": meta["lon"],
                        "current": "temperature_2m,wind_speed_10m,weather_code",
                    },
                )
            if response.status_code != 200:
                raise ProviderError(
                    "WEATHER_HTTP_ERROR",
                    f"Open-Meteo returned HTTP {response.status_code}",
                    status_code=response.status_code,
                    retryable=response.status_code >= 500,
                )
            current = (response.json() or {}).get("current") or {}
            return ProviderResult(
                data={
                    "airport_code": code,
                    "condition": f"WMO-{current.get('weather_code', 'unknown')}",
                    "temp_c": current.get("temperature_2m"),
                    "wind_kph": current.get("wind_speed_10m"),
                    "visibility_km": None,
                },
                data_source="live",
                provider="openmeteo",
            )
        except httpx.RequestError as exc:
            raise ProviderError("WEATHER_UNAVAILABLE", f"Open-Meteo request failed: {exc}", retryable=True) from exc


def create_weather_client(
    config: WeatherConfig,
    *,
    transport: httpx.BaseTransport | None = None,
) -> WeatherProvider:
    """Return the configured weather adapter, defaulting to mock."""
    if config.provider == "openweathermap" and config.is_configured:
        return OpenWeatherMapClient(config, transport=transport)
    if config.provider == "openmeteo":
        return OpenMeteoWeatherClient(config, transport=transport)
    return MockWeatherClient()

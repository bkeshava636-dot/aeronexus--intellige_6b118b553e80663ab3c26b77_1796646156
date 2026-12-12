"""Shared external provider clients and configuration wrappers (M1)."""

from app.services.providers.aviation_client import (
    AviationProvider,
    AviationStackClient,
    MockAviationClient,
    create_aviation_client,
)
from app.services.providers.base import DataSource, ProviderError, ProviderResult, mask_secret
from app.services.providers.groq_client import GroqClient
from app.services.providers.opensky_client import OpenSkyClient
from app.services.providers.twilio_client import TwilioWhatsAppClient
from app.services.providers.weather_client import (
    MockWeatherClient,
    OpenMeteoWeatherClient,
    OpenWeatherMapClient,
    WeatherProvider,
    create_weather_client,
)

__all__ = [
    "AviationProvider",
    "AviationStackClient",
    "DataSource",
    "GroqClient",
    "MockAviationClient",
    "MockWeatherClient",
    "OpenMeteoWeatherClient",
    "OpenSkyClient",
    "OpenWeatherMapClient",
    "ProviderError",
    "ProviderResult",
    "TwilioWhatsAppClient",
    "WeatherProvider",
    "create_aviation_client",
    "create_weather_client",
    "mask_secret",
]

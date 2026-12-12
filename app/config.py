"""Centralised environment-backed configuration for AeroNexus."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Mapping

from dotenv import load_dotenv

SUPPORTED_AIRPORTS: dict[str, dict[str, object]] = {
    "HYD": {
        "name": "Rajiv Gandhi International Airport",
        "city": "Hyderabad",
        "icao": "VOHS",
        "lat": 17.2403,
        "lon": 78.4294,
        "timezone": "Asia/Kolkata",
    },
    "BOM": {
        "name": "Chhatrapati Shivaji Maharaj International Airport",
        "city": "Mumbai",
        "icao": "VABB",
        "lat": 19.0896,
        "lon": 72.8656,
        "timezone": "Asia/Kolkata",
    },
    "VTZ": {
        "name": "Visakhapatnam International Airport",
        "city": "Visakhapatnam",
        "icao": "VOVZ",
        "lat": 17.7212,
        "lon": 83.2245,
        "timezone": "Asia/Kolkata",
    },
}

DEFAULT_GROQ_PRIMARY_MODEL = "llama-3.3-70b-versatile"
DEFAULT_GROQ_FALLBACK_MODELS = ("llama-3.1-8b-instant", "llama3-70b-8192")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_float(value: str | None, default: float) -> float:
    if value is None or value.strip() == "":
        return default
    try:
        parsed = float(value)
        return parsed if parsed > 0 else default
    except ValueError:
        return default


def _parse_csv(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(item.strip() for item in value.split(",") if item.strip())


@dataclass(frozen=True)
class GroqConfig:
    api_key: str | None
    base_url: str
    primary_model: str
    fallback_models: tuple[str, ...]
    timeout_seconds: float

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    @property
    def ordered_models(self) -> tuple[str, ...]:
        seen: list[str] = []
        for model in (self.primary_model, *self.fallback_models):
            if model and model not in seen:
                seen.append(model)
        return tuple(seen)


@dataclass(frozen=True)
class AviationConfig:
    provider: str
    api_key: str | None
    base_url: str
    timeout_seconds: float

    @property
    def is_configured(self) -> bool:
        return self.provider != "mock" and bool(self.api_key and self.api_key.strip())


@dataclass(frozen=True)
class WeatherConfig:
    provider: str
    api_key: str | None
    base_url: str
    timeout_seconds: float

    @property
    def is_configured(self) -> bool:
        if self.provider == "openmeteo":
            return True
        return self.provider != "mock" and bool(self.api_key and self.api_key.strip())


@dataclass(frozen=True)
class OpenSkyConfig:
    client_id: str | None
    client_secret: str | None
    token_url: str
    base_url: str
    timeout_seconds: float

    @property
    def is_configured(self) -> bool:
        return bool(
            self.client_id
            and self.client_id.strip()
            and self.client_secret
            and self.client_secret.strip()
        )


@dataclass(frozen=True)
class TwilioConfig:
    account_sid: str | None
    auth_token: str | None
    whatsapp_from: str
    sandbox_mode: bool
    approved_recipients: tuple[str, ...]
    timeout_seconds: float

    @property
    def is_configured(self) -> bool:
        return bool(
            self.account_sid
            and self.account_sid.strip()
            and self.auth_token
            and self.auth_token.strip()
            and self.whatsapp_from.strip()
        )


@dataclass(frozen=True)
class AppConfig:
    flask_secret_key: str
    database_url: str
    groq: GroqConfig
    aviation: AviationConfig
    weather: WeatherConfig
    opensky: OpenSkyConfig
    twilio: TwilioConfig
    public_base_url: str | None = None
    supported_airports: Mapping[str, Mapping[str, object]] = field(
        default_factory=lambda: SUPPORTED_AIRPORTS
    )


def load_config(
    env: Mapping[str, str] | None = None,
    *,
    load_dotenv_file: bool = True,
) -> AppConfig:
    """Load application configuration from environment variables."""
    if load_dotenv_file and env is None:
        load_dotenv(override=False)

    source = env if env is not None else os.environ

    primary_model = (
        source.get("GROQ_PRIMARY_MODEL") or DEFAULT_GROQ_PRIMARY_MODEL
    ).strip()

    fallback_csv = _parse_csv(source.get("GROQ_FALLBACK_MODELS"))
    single_fallback = (source.get("GROQ_FALLBACK_MODEL") or "").strip()
    if fallback_csv:
        fallback_models = fallback_csv
    elif single_fallback:
        fallback_models = (single_fallback,)
    else:
        fallback_models = DEFAULT_GROQ_FALLBACK_MODELS

    return AppConfig(
        flask_secret_key=(source.get("FLASK_SECRET_KEY") or "dev-insecure-key").strip(),
        database_url=(source.get("DATABASE_URL") or "sqlite:///aeronexus_local.db").strip(),
        groq=GroqConfig(
            api_key=(source.get("GROQ_API_KEY") or "").strip() or None,
            base_url=(source.get("GROQ_BASE_URL") or "https://api.groq.com/openai/v1").strip().rstrip("/"),
            primary_model=primary_model,
            fallback_models=fallback_models,
            timeout_seconds=_parse_float(source.get("GROQ_TIMEOUT_SECONDS"), 20.0),
        ),
        aviation=AviationConfig(
            provider=(source.get("AVIATION_PROVIDER") or "mock").strip().lower(),
            api_key=(source.get("AVIATION_API_KEY") or "").strip() or None,
            base_url=(source.get("AVIATION_BASE_URL") or "https://api.aviationstack.com/v1").strip().rstrip("/"),
            timeout_seconds=_parse_float(source.get("AVIATION_TIMEOUT_SECONDS"), 10.0),
        ),
        weather=WeatherConfig(
            provider=(source.get("WEATHER_PROVIDER") or "mock").strip().lower(),
            api_key=(source.get("WEATHER_API_KEY") or "").strip() or None,
            base_url=(source.get("WEATHER_BASE_URL") or "https://api.openweathermap.org/data/2.5").strip().rstrip("/"),
            timeout_seconds=_parse_float(source.get("WEATHER_TIMEOUT_SECONDS"), 10.0),
        ),
        opensky=OpenSkyConfig(
            client_id=(source.get("OPENSKY_CLIENT_ID") or "").strip() or None,
            client_secret=(source.get("OPENSKY_CLIENT_SECRET") or "").strip() or None,
            token_url=(
                source.get("OPENSKY_TOKEN_URL")
                or "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
            ).strip(),
            base_url=(source.get("OPENSKY_BASE_URL") or "https://opensky-network.org/api").strip().rstrip("/"),
            timeout_seconds=_parse_float(source.get("OPENSKY_TIMEOUT_SECONDS"), 10.0),
        ),
        twilio=TwilioConfig(
            account_sid=(source.get("TWILIO_ACCOUNT_SID") or "").strip() or None,
            auth_token=(source.get("TWILIO_AUTH_TOKEN") or "").strip() or None,
            whatsapp_from=(source.get("TWILIO_WHATSAPP_FROM") or "whatsapp:+14155238886").strip(),
            sandbox_mode=_parse_bool(source.get("TWILIO_SANDBOX_MODE"), default=True),
            approved_recipients=_parse_csv(source.get("TWILIO_APPROVED_RECIPIENTS")),
            timeout_seconds=_parse_float(source.get("TWILIO_TIMEOUT_SECONDS"), 10.0),
        ),
        public_base_url=(source.get("PUBLIC_BASE_URL") or "").strip() or None,
    )

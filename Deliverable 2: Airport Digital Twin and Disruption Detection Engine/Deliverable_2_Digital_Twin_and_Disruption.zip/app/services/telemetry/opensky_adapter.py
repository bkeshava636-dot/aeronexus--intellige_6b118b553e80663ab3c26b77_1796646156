"""OpenSky Network telemetry adapter wrapping M1's shared OpenSkyClient (D2.3)."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import SUPPORTED_AIRPORTS, OpenSkyConfig, load_config
from app.models.airport import Flight
from app.models.base import format_utc_iso, utc_now
from app.services.providers.base import DataSource, ProviderError, mask_secret
from app.services.providers.opensky_client import OpenSkyClient

logger = logging.getLogger(__name__)

METERS_TO_FEET = 3.28084
MPS_TO_KNOTS = 1.94384


def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return num


def _valid_coords(lat: float | None, lon: float | None) -> bool:
    if lat is None or lon is None:
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


@dataclass(frozen=True)
class AircraftState:
    """Canonical normalised aircraft telemetry vector aligned with API contracts."""

    icao24: str
    callsign: str
    origin_country: str | None
    airport_code: str
    latitude: float | None
    longitude: float | None
    baro_altitude_m: float | None
    altitude_ft: float | None
    velocity_mps: float | None
    speed_knots: float | None
    heading: float | None
    on_ground: bool
    captured_at_utc: datetime
    data_source: DataSource

    def to_dict(self) -> dict[str, Any]:
        return {
            "icao24": self.icao24,
            "callsign": self.callsign,
            "origin_country": self.origin_country,
            "airport_code": self.airport_code,
            "lat": self.latitude,
            "lng": self.longitude,
            "baro_altitude_m": self.baro_altitude_m,
            "altitude_ft": self.altitude_ft,
            "velocity_mps": self.velocity_mps,
            "speed_knots": self.speed_knots,
            "heading": self.heading,
            "on_ground": self.on_ground,
            "captured_at_utc": format_utc_iso(self.captured_at_utc),
            "data_source": self.data_source,
        }


@dataclass(frozen=True)
class TelemetryResult:
    """Envelope returned by OpenSkyTelemetryAdapter with explicit data_source."""

    airport_code: str
    aircraft: tuple[AircraftState, ...]
    data_source: DataSource
    captured_at_utc: datetime
    skipped_count: int = 0
    error_code: str | None = None
    error_message: str | None = None
    fallback_used: bool = False
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "airport_code": self.airport_code,
            "data_source": self.data_source,
            "updated_at_utc": format_utc_iso(self.captured_at_utc),
            "count": len(self.aircraft),
            "skipped_count": self.skipped_count,
            "fallback_used": self.fallback_used,
            "error_code": self.error_code,
            "error_message": self.error_message,
            "items": [item.to_dict() for item in self.aircraft],
        }


def normalize_state_vector(
    raw: Mapping[str, Any] | Sequence[Any],
    *,
    airport_code: str,
    data_source: DataSource,
    captured_at_utc: datetime | None = None,
) -> AircraftState | None:
    """Normalise a dict or raw OpenSky list state vector into AircraftState.

    Returns None when the record is malformed or lacks a usable `icao24`.
    """
    timestamp = captured_at_utc or utc_now()
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)

    icao24: str | None = None
    callsign = ""
    origin_country: str | None = None
    lon: float | None = None
    lat: float | None = None
    baro_alt_m: float | None = None
    on_ground = False
    velocity_mps: float | None = None
    heading: float | None = None

    if isinstance(raw, Mapping):
        raw_icao = raw.get("icao24")
        if isinstance(raw_icao, str) and raw_icao.strip():
            icao24 = raw_icao.strip().lower()
        callsign = str(raw.get("callsign") or "").strip().upper()
        origin_country = (
            str(raw["origin_country"]).strip()
            if raw.get("origin_country") is not None
            else None
        )
        lat = _safe_float(raw.get("latitude", raw.get("lat")))
        lon = _safe_float(raw.get("longitude", raw.get("lng")))
        baro_alt_m = _safe_float(raw.get("baro_altitude_m", raw.get("baro_altitude")))
        velocity_mps = _safe_float(raw.get("velocity_mps", raw.get("velocity")))
        heading = _safe_float(raw.get("heading", raw.get("true_track")))
        on_ground = bool(raw.get("on_ground", False))
    elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        if len(raw) < 10:
            return None
        raw_icao = raw[0]
        if not isinstance(raw_icao, str) or not raw_icao.strip():
            return None
        icao24 = raw_icao.strip().lower()
        callsign = str(raw[1] or "").strip().upper()
        origin_country = str(raw[2]).strip() if raw[2] is not None else None
        lon = _safe_float(raw[5])
        lat = _safe_float(raw[6])
        baro_alt_m = _safe_float(raw[7])
        on_ground = bool(raw[8])
        velocity_mps = _safe_float(raw[9])
        if len(raw) > 10:
            heading = _safe_float(raw[10])
    else:
        return None

    if not icao24:
        return None
    if not _valid_coords(lat, lon):
        lat = None
        lon = None

    alt_ft = round(baro_alt_m * METERS_TO_FEET, 1) if baro_alt_m is not None else None
    speed_kt = (
        round(velocity_mps * MPS_TO_KNOTS, 1) if velocity_mps is not None else None
    )

    return AircraftState(
        icao24=icao24,
        callsign=callsign,
        origin_country=origin_country,
        airport_code=airport_code.strip().upper(),
        latitude=lat,
        longitude=lon,
        baro_altitude_m=baro_alt_m,
        altitude_ft=alt_ft,
        velocity_mps=velocity_mps,
        speed_knots=speed_kt,
        heading=heading,
        on_ground=on_ground,
        captured_at_utc=timestamp,
        data_source=data_source,
    )


_DEFAULT_FALLBACK_MOCK: dict[str, list[dict[str, Any]]] = {
    "HYD": [
        {
            "icao24": "800abc",
            "callsign": "AI202",
            "origin_country": "India",
            "latitude": 17.62,
            "longitude": 77.25,
            "baro_altitude_m": 8534.4,
            "velocity_mps": 215.0,
            "heading": 292.0,
            "on_ground": False,
        }
    ],
    "BOM": [
        {
            "icao24": "800def",
            "callsign": "6E418",
            "origin_country": "India",
            "latitude": 19.09,
            "longitude": 72.87,
            "baro_altitude_m": 0.0,
            "velocity_mps": 0.0,
            "heading": 108.0,
            "on_ground": True,
        }
    ],
    "VTZ": [
        {
            "icao24": "800ghi",
            "callsign": "UK512",
            "origin_country": "India",
            "latitude": 17.72,
            "longitude": 83.22,
            "baro_altitude_m": 0.0,
            "velocity_mps": 0.0,
            "heading": 265.0,
            "on_ground": True,
        }
    ],
}


class OpenSkyTelemetryAdapter:
    """M3 telemetry adapter reusing M1's OpenSkyClient with normalisation & fallbacks."""

    def __init__(
        self,
        config: OpenSkyConfig | None = None,
        *,
        client: OpenSkyClient | None = None,
        transport: httpx.BaseTransport | None = None,
        cache_ttl_seconds: float = 120.0,
        fallback_to_mock: bool = True,
    ) -> None:
        self.config = config if config is not None else load_config().opensky
        self._client = (
            client
            if client is not None
            else OpenSkyClient(self.config, transport=transport)
        )
        self.cache_ttl_seconds = max(cache_ttl_seconds, 0.0)
        self.fallback_to_mock = fallback_to_mock
        self._cache: dict[str, tuple[float, TelemetryResult]] = {}

    @property
    def auth_status(self) -> dict[str, Any]:
        """Return secret-safe OAuth2 configuration status."""
        return {
            "configured": self.config.is_configured,
            "client_id": mask_secret(self.config.client_id),
            "token_url": self.config.token_url,
            "base_url": self.config.base_url,
            "mode": "oauth2_client_credentials" if self.config.is_configured else "mock",
        }

    def _build_mock_result(
        self,
        code: str,
        *,
        captured_at_utc: datetime,
        error_code: str | None = None,
        error_message: str | None = None,
        fallback_used: bool = False,
    ) -> TelemetryResult:
        raw_items = _DEFAULT_FALLBACK_MOCK.get(code, [])
        vectors = tuple(
            v
            for item in raw_items
            if (
                v := normalize_state_vector(
                    item,
                    airport_code=code,
                    data_source="mock",
                    captured_at_utc=captured_at_utc,
                )
            )
            is not None
        )
        return TelemetryResult(
            airport_code=code,
            aircraft=vectors,
            data_source="mock",
            captured_at_utc=captured_at_utc,
            error_code=error_code,
            error_message=error_message,
            fallback_used=fallback_used,
        )

    def _get_cached_result(self, code: str) -> TelemetryResult | None:
        entry = self._cache.get(code)
        if entry is None:
            return None
        stored_at, cached = entry
        if (time.monotonic() - stored_at) > self.cache_ttl_seconds:
            return None
        return TelemetryResult(
            airport_code=cached.airport_code,
            aircraft=tuple(
                AircraftState(
                    icao24=item.icao24,
                    callsign=item.callsign,
                    origin_country=item.origin_country,
                    airport_code=item.airport_code,
                    latitude=item.latitude,
                    longitude=item.longitude,
                    baro_altitude_m=item.baro_altitude_m,
                    altitude_ft=item.altitude_ft,
                    velocity_mps=item.velocity_mps,
                    speed_knots=item.speed_knots,
                    heading=item.heading,
                    on_ground=item.on_ground,
                    captured_at_utc=item.captured_at_utc,
                    data_source="cached",
                )
                for item in cached.aircraft
            ),
            data_source="cached",
            captured_at_utc=cached.captured_at_utc,
            skipped_count=cached.skipped_count,
            fallback_used=True,
        )

    def _handle_failure(
        self,
        code: str,
        *,
        error_code: str,
        error_message: str,
        captured_at_utc: datetime,
    ) -> TelemetryResult:
        logger.warning(
            "OpenSky telemetry fallback for %s (%s): %s",
            code,
            error_code,
            error_message,
        )
        cached = self._get_cached_result(code)
        if cached is not None:
            return TelemetryResult(
                airport_code=cached.airport_code,
                aircraft=cached.aircraft,
                data_source="cached",
                captured_at_utc=cached.captured_at_utc,
                skipped_count=cached.skipped_count,
                error_code=error_code,
                error_message=error_message,
                fallback_used=True,
            )

        if self.fallback_to_mock:
            return self._build_mock_result(
                code,
                captured_at_utc=captured_at_utc,
                error_code=error_code,
                error_message=error_message,
                fallback_used=True,
            )

        return TelemetryResult(
            airport_code=code,
            aircraft=(),
            data_source="unavailable",
            captured_at_utc=captured_at_utc,
            error_code=error_code,
            error_message=error_message,
            fallback_used=True,
        )

    def fetch_airport_telemetry(
        self,
        airport_code: str,
        *,
        radius_deg: float = 0.5,
    ) -> TelemetryResult:
        """Fetch and normalise aircraft state vectors for HYD, BOM, or VTZ."""
        code = airport_code.strip().upper()
        if code not in SUPPORTED_AIRPORTS:
            raise ValueError(
                f"Unsupported airport code '{airport_code}'. Expected one of: "
                f"{', '.join(sorted(SUPPORTED_AIRPORTS))}."
            )

        now = utc_now()
        try:
            provider_result = self._client.get_states_for_airport(
                code, radius_deg=radius_deg
            )
        except ProviderError as exc:
            return self._handle_failure(
                code,
                error_code=exc.code,
                error_message=exc.message,
                captured_at_utc=now,
            )
        except Exception as exc:  # pragma: no cover - defensive boundary
            return self._handle_failure(
                code,
                error_code="OPENSKY_UNEXPECTED_ERROR",
                error_message=f"Unexpected telemetry failure: {exc}",
                captured_at_utc=now,
            )

        raw_data = provider_result.data
        if not isinstance(raw_data, Sequence) or isinstance(raw_data, (str, bytes)):
            return self._handle_failure(
                code,
                error_code="OPENSKY_MALFORMED",
                error_message="OpenSky client returned a non-sequence payload.",
                captured_at_utc=now,
            )

        normalized: list[AircraftState] = []
        skipped = 0
        for row in raw_data:
            vector = normalize_state_vector(
                row,
                airport_code=code,
                data_source=provider_result.data_source,
                captured_at_utc=now,
            )
            if vector is None:
                skipped += 1
            else:
                normalized.append(vector)

        result = TelemetryResult(
            airport_code=code,
            aircraft=tuple(normalized),
            data_source=provider_result.data_source,
            captured_at_utc=now,
            skipped_count=skipped,
            fallback_used=False,
        )
        if result.data_source == "live":
            self._cache[code] = (time.monotonic(), result)
        return result

    def fetch_all_airports(self, *, radius_deg: float = 0.5) -> dict[str, TelemetryResult]:
        """Fetch normalised telemetry for all supported airports (HYD, BOM, VTZ)."""
        return {
            code: self.fetch_airport_telemetry(code, radius_deg=radius_deg)
            for code in SUPPORTED_AIRPORTS
        }


def sync_flight_telemetry(
    session: Session,
    telemetry: TelemetryResult,
) -> int:
    """Update matching Flight rows from a TelemetryResult by icao24 or flight_id/callsign.

    Returns the number of flights updated. Does not create duplicate flights.
    """
    if not telemetry.aircraft or telemetry.data_source == "unavailable":
        return 0

    flights = (
        session.query(Flight)
        .filter_by(airport_code=telemetry.airport_code)
        .all()
    )
    if not flights:
        return 0

    by_icao24 = {
        f.icao24.strip().lower(): f for f in flights if f.icao24 and f.icao24.strip()
    }
    by_flight_id = {f.flight_id.strip().upper(): f for f in flights}

    updated = 0
    for vector in telemetry.aircraft:
        flight = by_icao24.get(vector.icao24) or by_flight_id.get(vector.callsign)
        if flight is None:
            continue
        if vector.latitude is not None:
            flight.latitude = vector.latitude
        if vector.longitude is not None:
            flight.longitude = vector.longitude
        if vector.altitude_ft is not None:
            flight.altitude_ft = vector.altitude_ft
        if vector.heading is not None:
            flight.heading = vector.heading
        flight.data_source = vector.data_source
        updated += 1

    if updated:
        session.flush()
    return updated

"""AeroNexus OpenSky aircraft telemetry adapter (D2.3)."""

from app.services.telemetry.opensky_adapter import (
    AircraftState,
    OpenSkyTelemetryAdapter,
    TelemetryResult,
    normalize_state_vector,
    sync_flight_telemetry,
)

__all__ = [
    "AircraftState",
    "OpenSkyTelemetryAdapter",
    "TelemetryResult",
    "normalize_state_vector",
    "sync_flight_telemetry",
]

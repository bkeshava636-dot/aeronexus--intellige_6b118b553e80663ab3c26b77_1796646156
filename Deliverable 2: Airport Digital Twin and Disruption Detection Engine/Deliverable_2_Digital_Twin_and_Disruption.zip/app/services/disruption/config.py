"""Configurable thresholds for the AeroNexus disruption engine (Task 2.2.1)."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Mapping

DEFAULT_DELAY_LOW_MINUTES = 15
DEFAULT_DELAY_MEDIUM_MINUTES = 30
DEFAULT_DELAY_HIGH_MINUTES = 60
DEFAULT_DELAY_CRITICAL_MINUTES = 90

DEFAULT_CONNECTION_RISK_DELAY_MINUTES = 45
DEFAULT_CONNECTION_RISK_PASSENGER_THRESHOLD = 20
DEFAULT_GATE_CONFLICT_DELAY_MINUTES = 60
DEFAULT_CREW_FDTL_DELAY_MINUTES = 75
DEFAULT_CREW_FDTL_WARNING_RATIO = 0.85
DEFAULT_TURNAROUND_BUFFER_MINUTES = 45
DEFAULT_MAX_SIMULATION_DELAY_MINUTES = 720


def _parse_int(source: Mapping[str, str], key: str, default: int) -> int:
    raw = source.get(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {key} must be an integer, got {raw!r}.") from exc


def _parse_float(source: Mapping[str, str], key: str, default: float) -> float:
    raw = source.get(key)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {key} must be a number, got {raw!r}.") from exc


@dataclass(frozen=True)
class DisruptionThresholds:
    """Validated, immutable threshold configuration for detection and classification.

    All delay thresholds are expressed in minutes. Defaults align with
    ``docs/API_CONTRACTS.md`` and ``scripts/init_db.py``.
    """

    delay_low_minutes: int = DEFAULT_DELAY_LOW_MINUTES
    delay_medium_minutes: int = DEFAULT_DELAY_MEDIUM_MINUTES
    delay_high_minutes: int = DEFAULT_DELAY_HIGH_MINUTES
    delay_critical_minutes: int = DEFAULT_DELAY_CRITICAL_MINUTES

    connection_risk_delay_minutes: int = DEFAULT_CONNECTION_RISK_DELAY_MINUTES
    connection_risk_passenger_threshold: int = DEFAULT_CONNECTION_RISK_PASSENGER_THRESHOLD
    gate_conflict_delay_minutes: int = DEFAULT_GATE_CONFLICT_DELAY_MINUTES
    crew_fdtl_delay_minutes: int = DEFAULT_CREW_FDTL_DELAY_MINUTES
    crew_fdtl_warning_ratio: float = DEFAULT_CREW_FDTL_WARNING_RATIO
    turnaround_buffer_minutes: int = DEFAULT_TURNAROUND_BUFFER_MINUTES
    max_simulation_delay_minutes: int = DEFAULT_MAX_SIMULATION_DELAY_MINUTES

    def __post_init__(self) -> None:
        if not (
            0
            < self.delay_low_minutes
            < self.delay_medium_minutes
            < self.delay_high_minutes
            < self.delay_critical_minutes
        ):
            raise ValueError(
                "Delay thresholds must satisfy 0 < low < medium < high < critical "
                f"(got low={self.delay_low_minutes}, medium={self.delay_medium_minutes}, "
                f"high={self.delay_high_minutes}, critical={self.delay_critical_minutes})."
            )
        if self.connection_risk_delay_minutes <= 0:
            raise ValueError("connection_risk_delay_minutes must be positive.")
        if self.connection_risk_passenger_threshold < 0:
            raise ValueError("connection_risk_passenger_threshold cannot be negative.")
        if self.gate_conflict_delay_minutes <= 0:
            raise ValueError("gate_conflict_delay_minutes must be positive.")
        if self.crew_fdtl_delay_minutes <= 0:
            raise ValueError("crew_fdtl_delay_minutes must be positive.")
        if not (0.0 < self.crew_fdtl_warning_ratio <= 1.0):
            raise ValueError("crew_fdtl_warning_ratio must be in (0.0, 1.0].")
        if self.turnaround_buffer_minutes <= 0:
            raise ValueError("turnaround_buffer_minutes must be positive.")
        if self.max_simulation_delay_minutes < self.delay_critical_minutes:
            raise ValueError(
                "max_simulation_delay_minutes must be >= delay_critical_minutes."
            )

    def to_dict(self) -> dict[str, int | float]:
        return asdict(self)


def load_disruption_thresholds(
    env: Mapping[str, str] | None = None,
) -> DisruptionThresholds:
    """Load and validate disruption thresholds from environment variables."""
    source = env if env is not None else os.environ
    return DisruptionThresholds(
        delay_low_minutes=_parse_int(
            source, "DISRUPTION_DELAY_LOW_MINUTES", DEFAULT_DELAY_LOW_MINUTES
        ),
        delay_medium_minutes=_parse_int(
            source, "DISRUPTION_DELAY_MEDIUM_MINUTES", DEFAULT_DELAY_MEDIUM_MINUTES
        ),
        delay_high_minutes=_parse_int(
            source, "DISRUPTION_DELAY_HIGH_MINUTES", DEFAULT_DELAY_HIGH_MINUTES
        ),
        delay_critical_minutes=_parse_int(
            source, "DISRUPTION_DELAY_CRITICAL_MINUTES", DEFAULT_DELAY_CRITICAL_MINUTES
        ),
        connection_risk_delay_minutes=_parse_int(
            source,
            "DISRUPTION_CONNECTION_RISK_DELAY_MINUTES",
            DEFAULT_CONNECTION_RISK_DELAY_MINUTES,
        ),
        connection_risk_passenger_threshold=_parse_int(
            source,
            "DISRUPTION_CONNECTION_RISK_PAX_THRESHOLD",
            DEFAULT_CONNECTION_RISK_PASSENGER_THRESHOLD,
        ),
        gate_conflict_delay_minutes=_parse_int(
            source,
            "DISRUPTION_GATE_CONFLICT_DELAY_MINUTES",
            DEFAULT_GATE_CONFLICT_DELAY_MINUTES,
        ),
        crew_fdtl_delay_minutes=_parse_int(
            source,
            "DISRUPTION_CREW_FDTL_DELAY_MINUTES",
            DEFAULT_CREW_FDTL_DELAY_MINUTES,
        ),
        crew_fdtl_warning_ratio=_parse_float(
            source,
            "DISRUPTION_CREW_FDTL_WARNING_RATIO",
            DEFAULT_CREW_FDTL_WARNING_RATIO,
        ),
        turnaround_buffer_minutes=_parse_int(
            source,
            "DISRUPTION_TURNAROUND_BUFFER_MINUTES",
            DEFAULT_TURNAROUND_BUFFER_MINUTES,
        ),
        max_simulation_delay_minutes=_parse_int(
            source,
            "DISRUPTION_MAX_SIMULATION_DELAY_MINUTES",
            DEFAULT_MAX_SIMULATION_DELAY_MINUTES,
        ),
    )

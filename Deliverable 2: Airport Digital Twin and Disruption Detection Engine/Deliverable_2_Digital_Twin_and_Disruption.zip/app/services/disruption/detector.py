"""Threshold-based disruption detection engine (Task 2.2.1)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from app.models.base import DATA_SOURCES, format_utc_iso, utc_now
from app.services.disruption.config import DisruptionThresholds
from app.services.disruption.severity import (
    SEVERITY_RANK,
    SeverityClassification,
    classify_severity,
)

logger = logging.getLogger(__name__)


def _parse_utc(value: Any) -> datetime | None:
    """Normalise a datetime or ISO-8601 string into timezone-aware UTC."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def _flight_to_snapshot(flight: Any) -> dict[str, Any]:
    """Convert an M3 Flight ORM instance or mapping into a read-only dict snapshot."""
    if isinstance(flight, Mapping):
        return dict(flight)
    if hasattr(flight, "to_dict") and callable(flight.to_dict):
        return dict(flight.to_dict())
    raise TypeError(
        "flight must be a mapping or an object exposing .to_dict() (e.g., app.models.Flight)."
    )


def _normalize_data_source(raw: Any, default: str = "mock") -> str:
    value = str(raw).strip().lower() if raw is not None else default
    return value if value in DATA_SOURCES else default


def compute_delay_minutes(
    flight_snapshot: Mapping[str, Any],
    *,
    reference_time_utc: datetime | None = None,
) -> int:
    """Determine flight delay in minutes without mutating input data.

    Uses the largest non-negative value among:
    1. explicit ``delay_minutes`` field,
    2. ``estimated_departure_utc - scheduled_departure_utc``,
    3. ``actual_departure_utc - scheduled_departure_utc``.
    """
    candidates: list[int] = []
    explicit = flight_snapshot.get("delay_minutes")
    if explicit is not None:
        try:
            candidates.append(max(0, int(round(float(explicit)))))
        except (TypeError, ValueError):
            logger.warning("Ignoring non-numeric delay_minutes value: %r", explicit)

    sched = _parse_utc(flight_snapshot.get("scheduled_departure_utc"))
    est = _parse_utc(flight_snapshot.get("estimated_departure_utc"))
    actual = _parse_utc(flight_snapshot.get("actual_departure_utc"))

    if sched is not None and est is not None:
        candidates.append(max(0, int(round((est - sched).total_seconds() / 60.0))))
    if sched is not None and actual is not None:
        candidates.append(max(0, int(round((actual - sched).total_seconds() / 60.0))))

    if not candidates and sched is not None and reference_time_utc is not None:
        status = str(flight_snapshot.get("status") or "").lower()
        if status in {"scheduled", "on_time", "boarding"}:
            ref = _parse_utc(reference_time_utc)
            if ref is not None and ref > sched:
                candidates.append(int(round((ref - sched).total_seconds() / 60.0)))

    return max(candidates) if candidates else 0


@dataclass(frozen=True)
class DetectedDisruption:
    """Read-only disruption detection result aligned with DB and AgentState contracts."""

    disruption_id: str
    flight_id: str
    airport_code: str
    disruption_type: str
    severity: str
    delay_minutes: int
    reason: str
    rule_triggered: str
    classification: SeverityClassification
    detected_at_utc: datetime
    data_source: str = "mock"
    is_simulation: bool = False
    context_flags: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "disruption_id": self.disruption_id,
            "flight_id": self.flight_id,
            "airport_code": self.airport_code,
            "disruption_type": self.disruption_type,
            "severity": self.severity,
            "delay_minutes": self.delay_minutes,
            "root_cause": self.reason,
            "reason": self.reason,
            "rule_triggered": self.rule_triggered,
            "delay_category": self.classification.delay_category,
            "rationale": self.classification.rationale,
            "factors": list(self.classification.factors),
            "status": "detected",
            "is_simulation": self.is_simulation,
            "detected_at_utc": format_utc_iso(self.detected_at_utc),
            "data_source": self.data_source,
            "context_flags": dict(self.context_flags),
        }

    def to_disruption_context(self) -> dict[str, Any]:
        """Return a dict matching ``DisruptionContext`` in ``docs/AGENT_STATE.md``."""
        return {
            "disruption_id": self.disruption_id,
            "flight_id": self.flight_id,
            "airport_code": self.airport_code,
            "disruption_type": self.disruption_type,
            "severity": self.severity,
            "delay_minutes": self.delay_minutes,
            "reason": self.reason,
            "is_simulation": self.is_simulation,
            "detected_at_utc": format_utc_iso(self.detected_at_utc) or "",
            "rule_triggered": self.rule_triggered,
            "data_source": self.data_source,
        }


def _infer_disruption_type(
    status: str,
    delay_minutes: int,
    *,
    gate_conflict: bool,
    crew_fdtl_risk: bool,
    bags_at_risk: int,
    thresholds: DisruptionThresholds,
) -> str | None:
    if status == "cancelled":
        return "cancellation"
    if status == "diverted":
        return "diversion"
    if delay_minutes >= thresholds.delay_low_minutes:
        return "delay"
    if crew_fdtl_risk:
        return "crew_shortage"
    if gate_conflict:
        return "gate_conflict"
    if bags_at_risk > 0:
        return "baggage_issue"
    return None


def detect_flight_disruption(
    flight: Any,
    *,
    thresholds: DisruptionThresholds | None = None,
    context: Mapping[str, Any] | None = None,
    reference_time_utc: datetime | None = None,
    detected_at_utc: datetime | None = None,
) -> DetectedDisruption | None:
    """Evaluate one flight against configurable disruption thresholds.

    Returns a ``DetectedDisruption`` if a disruption rule triggers, else ``None``.
    """
    cfg = thresholds or DisruptionThresholds()
    snap = _flight_to_snapshot(flight)
    ctx = dict(context or {})

    flight_id = str(snap.get("flight_id") or "").strip()
    airport_code = str(snap.get("airport_code") or snap.get("origin") or "").strip().upper()
    if not flight_id:
        raise ValueError("Flight record is missing required 'flight_id'.")
    if not airport_code:
        raise ValueError(f"Flight {flight_id!r} is missing required 'airport_code'.")

    status = str(snap.get("status") or "").strip().lower()
    delay_minutes = compute_delay_minutes(snap, reference_time_utc=reference_time_utc)
    connecting_passengers = max(
        0, int(ctx.get("connecting_passengers", snap.get("connecting_passengers") or 0))
    )
    gate_conflict = bool(ctx.get("gate_conflict", False))
    crew_fdtl_risk = bool(ctx.get("crew_fdtl_risk", False))
    bags_at_risk = max(0, int(ctx.get("bags_at_risk", 0)))
    weather_severity = ctx.get("weather_severity")

    disruption_type = _infer_disruption_type(
        status,
        delay_minutes,
        gate_conflict=gate_conflict,
        crew_fdtl_risk=crew_fdtl_risk,
        bags_at_risk=bags_at_risk,
        thresholds=cfg,
    )
    if disruption_type is None:
        return None

    classification = classify_severity(
        disruption_type=disruption_type,
        delay_minutes=delay_minutes,
        connecting_passengers=connecting_passengers,
        gate_conflict=gate_conflict,
        crew_fdtl_risk=crew_fdtl_risk,
        weather_severity=weather_severity,
        bags_at_risk=bags_at_risk,
        thresholds=cfg,
    )
    if classification.severity == "none":
        return None

    timestamp = _parse_utc(detected_at_utc) or utc_now()
    date_tag = timestamp.strftime("%Y%m%d")
    disruption_id = f"DIS-{airport_code}-{flight_id}-{date_tag}"
    reason = str(snap.get("reason") or ctx.get("reason") or "").strip()
    if not reason:
        if disruption_type == "cancellation":
            reason = "Flight cancelled"
        elif disruption_type == "diversion":
            reason = "Flight diverted"
        elif disruption_type == "delay":
            reason = f"Delay of {delay_minutes} min exceeded {cfg.delay_low_minutes} min threshold"
        else:
            reason = f"Operational disruption detected ({disruption_type.replace('_', ' ')})"

    data_source = _normalize_data_source(snap.get("data_source"), default="mock")
    return DetectedDisruption(
        disruption_id=disruption_id,
        flight_id=flight_id,
        airport_code=airport_code,
        disruption_type=disruption_type,
        severity=classification.severity,
        delay_minutes=delay_minutes,
        reason=reason,
        rule_triggered=classification.rule_triggered,
        classification=classification,
        detected_at_utc=timestamp,
        data_source=data_source,
        is_simulation=bool(ctx.get("is_simulation", False)),
        context_flags={
            "connecting_passengers": connecting_passengers,
            "gate_conflict": gate_conflict,
            "crew_fdtl_risk": crew_fdtl_risk,
            "bags_at_risk": bags_at_risk,
            "weather_severity": weather_severity,
        },
    )


def detect_disruptions(
    flights: Iterable[Any],
    *,
    thresholds: DisruptionThresholds | None = None,
    context_by_flight: Mapping[str, Mapping[str, Any]] | None = None,
    reference_time_utc: datetime | None = None,
    detected_at_utc: datetime | None = None,
) -> list[DetectedDisruption]:
    """Run threshold-based detection across a collection of flights.

    Results are ordered by severity (critical first), then delay minutes descending,
    then flight_id ascending for deterministic output.
    """
    cfg = thresholds or DisruptionThresholds()
    detected: list[DetectedDisruption] = []
    for flight in flights:
        snap = _flight_to_snapshot(flight)
        flight_id = str(snap.get("flight_id") or "")
        ctx = context_by_flight.get(flight_id) if context_by_flight else None
        result = detect_flight_disruption(
            snap,
            thresholds=cfg,
            context=ctx,
            reference_time_utc=reference_time_utc,
            detected_at_utc=detected_at_utc,
        )
        if result is not None:
            detected.append(result)

    detected.sort(
        key=lambda item: (
            -SEVERITY_RANK.get(item.severity, 0),
            -item.delay_minutes,
            item.flight_id,
        )
    )
    return detected


def detect_disruptions_from_db(
    session: Any,
    *,
    airport_code: str | None = None,
    thresholds: DisruptionThresholds | None = None,
    weather_by_airport: Mapping[str, Mapping[str, Any]] | None = None,
    reference_time_utc: datetime | None = None,
    detected_at_utc: datetime | None = None,
) -> list[DetectedDisruption]:
    """Inspect M3 SQLAlchemy models in read-only mode and detect disruptions.

    Never inserts, modifies, or deletes database rows. When ``weather_by_airport``
    is supplied, weather severity is derived deterministically per airport and
    passed to the severity classifier.
    """
    from app.models.airport import Flight
    from app.models.operations import Baggage, CrewMember
    from app.services.disruption.severity import derive_weather_severity

    cfg = thresholds or DisruptionThresholds()
    query = session.query(Flight)
    if airport_code and airport_code.strip().upper() != "ALL":
        query = query.filter(Flight.airport_code == airport_code.strip().upper())
    flights = query.all()

    weather_severity_cache: dict[str, str | None] = {}
    if weather_by_airport:
        for code, wdata in weather_by_airport.items():
            weather_severity_cache[code.strip().upper()] = derive_weather_severity(wdata)

    context_by_flight: dict[str, dict[str, Any]] = {}
    for flight in flights:
        gate_conflict = bool(flight.gate is not None and flight.gate.status == "conflict")
        bags_at_risk = (
            session.query(Baggage)
            .filter(Baggage.flight_id == flight.id, Baggage.status.in_(("at_risk", "delayed", "hold")))
            .count()
        )
        assigned_crew = (
            session.query(CrewMember)
            .filter(CrewMember.assigned_flight_id == flight.id)
            .all()
        )
        crew_fdtl_risk = any(
            member.fdtl_risk == "high"
            or member.status in {"at_risk", "rest_required", "unavailable"}
            or (
                member.duty_limit_hours > 0
                and (member.duty_hours_used / member.duty_limit_hours)
                >= cfg.crew_fdtl_warning_ratio
            )
            for member in assigned_crew
        )
        context_by_flight[flight.flight_id] = {
            "gate_conflict": gate_conflict,
            "bags_at_risk": bags_at_risk,
            "crew_fdtl_risk": crew_fdtl_risk,
            "connecting_passengers": flight.connecting_passengers,
            "weather_severity": weather_severity_cache.get(flight.airport_code.upper()),
        }

    return detect_disruptions(
        flights,
        thresholds=cfg,
        context_by_flight=context_by_flight,
        reference_time_utc=reference_time_utc,
        detected_at_utc=detected_at_utc,
    )

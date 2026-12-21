"""Non-destructive what-if disruption simulation engine (Task 2.2.3)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Iterable, Mapping

from app.config import SUPPORTED_AIRPORTS
from app.models.base import format_utc_iso, utc_now
from app.models.disruption import DISRUPTION_SEVERITIES, DISRUPTION_TYPES
from app.services.disruption.config import DisruptionThresholds
from app.services.disruption.detector import _flight_to_snapshot, _parse_utc
from app.services.disruption.severity import SeverityClassification, classify_severity


class SimulationValidationError(ValueError):
    """Structured validation error for simulation inputs (maps to HTTP 400)."""

    def __init__(self, message: str, *, field: str | None = None, code: str = "VALIDATION_ERROR"):
        super().__init__(message)
        self.message = message
        self.field = field
        self.code = code

    def to_error_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "error": {
                "code": self.code,
                "message": self.message,
            }
        }
        if self.field:
            payload["error"]["field"] = self.field
        return payload


@dataclass(frozen=True)
class SimulationRequest:
    """Validated manual what-if disruption request payload."""

    airport_code: str
    flight_id: str
    disruption_type: str = "delay"
    delay_minutes: int = 0
    severity_override: str | None = None
    reason: str = ""
    include_agent_pipeline: bool = True
    is_simulation: bool = True


@dataclass(frozen=True)
class SimulationResult:
    """Output of a non-destructive what-if disruption simulation.

    Matches ``POST /api/v1/simulations`` in ``docs/API_CONTRACTS.md``.
    """

    simulation_id: str
    airport_code: str
    flight_id: str
    disruption_type: str
    delay_minutes: int
    classified_severity: str
    rule_triggered: str
    reason: str
    impact_summary: dict[str, Any]
    classification: SeverityClassification
    created_at_utc: datetime
    pipeline_request_id: str | None = None
    is_simulation: bool = True
    persisted_to_live_db: bool = False
    data_source: str = "simulated"
    simulated_flight_snapshot: dict[str, Any] = field(default_factory=dict)

    def to_disruption_context(self) -> dict[str, Any]:
        """Return a dict matching ``DisruptionContext`` in ``docs/AGENT_STATE.md``."""
        return {
            "disruption_id": self.simulation_id,
            "flight_id": self.flight_id,
            "airport_code": self.airport_code,
            "disruption_type": self.disruption_type,
            "severity": self.classified_severity,
            "delay_minutes": self.delay_minutes,
            "reason": self.reason,
            "is_simulation": True,
            "detected_at_utc": format_utc_iso(self.created_at_utc) or "",
            "rule_triggered": self.rule_triggered,
            "data_source": "simulated",
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "simulation_id": self.simulation_id,
            "is_simulation": self.is_simulation,
            "persisted_to_live_db": self.persisted_to_live_db,
            "data_source": self.data_source,
            "flight_id": self.flight_id,
            "airport_code": self.airport_code,
            "disruption_type": self.disruption_type,
            "delay_minutes": self.delay_minutes,
            "classified_severity": self.classified_severity,
            "rule_triggered": self.rule_triggered,
            "reason": self.reason,
            "impact_summary": dict(self.impact_summary),
            "pipeline_request_id": self.pipeline_request_id,
            "created_at_utc": format_utc_iso(self.created_at_utc),
            "classification": self.classification.to_dict(),
            "disruption_context": self.to_disruption_context(),
        }


def parse_simulation_request(
    payload: Mapping[str, Any],
    *,
    thresholds: DisruptionThresholds | None = None,
) -> SimulationRequest:
    """Validate and normalise a raw JSON/dict simulation request."""
    cfg = thresholds or DisruptionThresholds()
    if not isinstance(payload, Mapping):
        raise SimulationValidationError("Simulation payload must be a JSON object.")

    # Never allow a simulation request to pretend to be live.
    if payload.get("is_simulation") is False:
        raise SimulationValidationError(
            "What-if simulations must run with is_simulation=true.",
            field="is_simulation",
        )

    airport_code = str(payload.get("airport_code") or "").strip().upper()
    if airport_code not in SUPPORTED_AIRPORTS:
        supported = ", ".join(sorted(SUPPORTED_AIRPORTS))
        raise SimulationValidationError(
            f"Unsupported airport_code {airport_code!r}. Expected one of: {supported}.",
            field="airport_code",
        )

    flight_id = str(payload.get("flight_id") or "").strip().upper()
    if not flight_id:
        raise SimulationValidationError("flight_id is required.", field="flight_id")

    disruption_type = str(payload.get("disruption_type") or "delay").strip().lower()
    if disruption_type not in DISRUPTION_TYPES:
        raise SimulationValidationError(
            f"Invalid disruption_type {disruption_type!r}. "
            f"Expected one of: {', '.join(DISRUPTION_TYPES)}.",
            field="disruption_type",
        )

    raw_delay = payload.get("delay_minutes", 0)
    if disruption_type == "cancellation":
        delay_minutes = 0
    else:
        try:
            delay_minutes = int(raw_delay)
        except (TypeError, ValueError) as exc:
            raise SimulationValidationError(
                "delay_minutes must be an integer.",
                field="delay_minutes",
            ) from exc
        if delay_minutes < 0 or delay_minutes > cfg.max_simulation_delay_minutes:
            raise SimulationValidationError(
                f"delay_minutes must be between 0 and {cfg.max_simulation_delay_minutes}.",
                field="delay_minutes",
            )
        if disruption_type == "delay" and delay_minutes < cfg.delay_low_minutes:
            raise SimulationValidationError(
                f"For disruption_type='delay', delay_minutes must be at least "
                f"{cfg.delay_low_minutes} minutes.",
                field="delay_minutes",
            )

    raw_override = payload.get("severity_override")
    severity_override: str | None = None
    if raw_override is not None and str(raw_override).strip() != "":
        candidate = str(raw_override).strip().lower()
        if candidate not in DISRUPTION_SEVERITIES:
            raise SimulationValidationError(
                f"Invalid severity_override {raw_override!r}. "
                f"Expected one of: {', '.join(DISRUPTION_SEVERITIES)}.",
                field="severity_override",
            )
        severity_override = candidate

    reason = str(payload.get("reason") or "").strip()
    if not reason:
        reason = f"Simulated {disruption_type.replace('_', ' ')} for {flight_id}"

    include_pipeline = bool(payload.get("include_agent_pipeline", True))

    return SimulationRequest(
        airport_code=airport_code,
        flight_id=flight_id,
        disruption_type=disruption_type,
        delay_minutes=delay_minutes,
        severity_override=severity_override,
        reason=reason,
        include_agent_pipeline=include_pipeline,
        is_simulation=True,
    )


def _estimate_at_risk_connections(
    *,
    connecting_passengers: int,
    disruption_type: str,
    delay_minutes: int,
    thresholds: DisruptionThresholds,
) -> int:
    if connecting_passengers <= 0:
        return 0
    if disruption_type in {"cancellation", "diversion"}:
        return connecting_passengers
    if delay_minutes >= thresholds.delay_critical_minutes:
        return connecting_passengers
    if delay_minutes >= thresholds.delay_high_minutes:
        return int(round(connecting_passengers * 0.75))
    if delay_minutes >= thresholds.connection_risk_delay_minutes:
        return int(round(connecting_passengers * 0.5))
    if delay_minutes >= thresholds.delay_medium_minutes:
        return int(round(connecting_passengers * 0.25))
    return 0


def _estimate_knock_on_flights(
    flight_snapshot: Mapping[str, Any],
    candidates: Iterable[Mapping[str, Any]],
    *,
    disruption_type: str,
    delay_minutes: int,
    next_gate_flight: str | None,
    thresholds: DisruptionThresholds,
) -> list[str]:
    flight_id = str(flight_snapshot.get("flight_id") or "")
    airport_code = str(flight_snapshot.get("airport_code") or "").upper()
    sched_dep = _parse_utc(flight_snapshot.get("scheduled_departure_utc"))
    effective_window = (
        timedelta(minutes=max(delay_minutes, thresholds.delay_critical_minutes))
        if disruption_type in {"cancellation", "diversion"}
        else timedelta(minutes=delay_minutes + thresholds.turnaround_buffer_minutes)
    )

    knock_on: list[str] = []
    if next_gate_flight and next_gate_flight != flight_id:
        knock_on.append(next_gate_flight)

    if sched_dep is None:
        return knock_on

    window_end = sched_dep + effective_window
    for candidate in candidates:
        cid = str(candidate.get("flight_id") or "")
        if not cid or cid == flight_id or cid in knock_on:
            continue
        if str(candidate.get("airport_code") or "").upper() != airport_code:
            continue
        cand_dep = _parse_utc(candidate.get("scheduled_departure_utc"))
        if cand_dep is not None and sched_dep <= cand_dep <= window_end:
            knock_on.append(cid)

    return knock_on


def simulate_disruption(
    request: SimulationRequest | Mapping[str, Any],
    flight: Any | None = None,
    *,
    session: Any | None = None,
    thresholds: DisruptionThresholds | None = None,
    knock_on_candidates: Iterable[Any] | None = None,
    created_at_utc: datetime | None = None,
    simulation_id: str | None = None,
) -> SimulationResult:
    """Run an isolated, read-only what-if disruption simulation.

    Guarantees:
    - Never inserts, updates, or deletes live database records.
    - Returns ``is_simulation=True``, ``persisted_to_live_db=False``, and
      ``data_source="simulated"``.
    - Works with either a read-only SQLAlchemy ``session`` or an in-memory
      flight snapshot dict (for tests and mock preview mode).
    """
    cfg = thresholds or DisruptionThresholds()
    req = (
        request
        if isinstance(request, SimulationRequest)
        else parse_simulation_request(request, thresholds=cfg)
    )

    flight_row = None
    existing_gate_conflict = False
    existing_next_gate_flight: str | None = None
    db_bags_count = 0
    db_crew_fdtl_risk = False
    db_knock_on_snapshots: list[dict[str, Any]] = []

    if flight is not None:
        base_snapshot = _flight_to_snapshot(flight)
    elif session is not None:
        from app.models.airport import Flight
        from app.models.operations import Baggage, CrewMember

        flight_row = (
            session.query(Flight).filter(Flight.flight_id == req.flight_id).one_or_none()
        )
        if flight_row is None:
            raise SimulationValidationError(
                f"No flight was found for ID {req.flight_id!r}.",
                field="flight_id",
                code="FLIGHT_NOT_FOUND",
            )
        if flight_row.airport_code != req.airport_code:
            raise SimulationValidationError(
                f"Flight {req.flight_id!r} belongs to airport {flight_row.airport_code!r}, "
                f"not {req.airport_code!r}.",
                field="airport_code",
            )
        base_snapshot = flight_row.to_dict()
        if flight_row.gate is not None:
            existing_gate_conflict = flight_row.gate.status == "conflict"
            existing_next_gate_flight = flight_row.gate.next_flight_code
        db_bags_count = (
            session.query(Baggage).filter(Baggage.flight_id == flight_row.id).count()
        )
        assigned_crew = (
            session.query(CrewMember)
            .filter(CrewMember.assigned_flight_id == flight_row.id)
            .all()
        )
        projected_extra_hours = (
            req.delay_minutes / 60.0 if req.disruption_type != "cancellation" else 0.0
        )
        db_crew_fdtl_risk = any(
            member.fdtl_risk == "high"
            or member.status in {"at_risk", "rest_required", "unavailable"}
            or (
                member.duty_limit_hours > 0
                and ((member.duty_hours_used + projected_extra_hours) / member.duty_limit_hours)
                >= cfg.crew_fdtl_warning_ratio
            )
            for member in assigned_crew
        )
        siblings = (
            session.query(Flight)
            .filter(Flight.airport_code == req.airport_code, Flight.id != flight_row.id)
            .all()
        )
        db_knock_on_snapshots = [item.to_dict() for item in siblings]
    else:
        raise SimulationValidationError(
            "Either a flight snapshot or a database session must be supplied.",
            field="flight_id",
        )

    snapshot_airport = str(base_snapshot.get("airport_code") or "").upper()
    if snapshot_airport and snapshot_airport != req.airport_code:
        raise SimulationValidationError(
            f"Flight {req.flight_id!r} belongs to airport {snapshot_airport!r}, "
            f"not {req.airport_code!r}.",
            field="airport_code",
        )

    affected_passengers = max(0, int(base_snapshot.get("passenger_count") or 0))
    connecting_passengers = max(0, int(base_snapshot.get("connecting_passengers") or 0))
    at_risk_connections = _estimate_at_risk_connections(
        connecting_passengers=connecting_passengers,
        disruption_type=req.disruption_type,
        delay_minutes=req.delay_minutes,
        thresholds=cfg,
    )

    gate_conflict = (
        existing_gate_conflict
        or req.disruption_type == "gate_conflict"
        or req.delay_minutes >= cfg.gate_conflict_delay_minutes
    )
    crew_fdtl_risk = (
        db_crew_fdtl_risk
        or req.disruption_type == "crew_shortage"
        or req.delay_minutes >= cfg.crew_fdtl_delay_minutes
    )

    if req.disruption_type == "baggage_issue":
        bags_at_risk = max(db_bags_count, max(10, at_risk_connections))
    elif req.disruption_type in {"cancellation", "diversion"}:
        bags_at_risk = max(db_bags_count, affected_passengers)
    elif req.delay_minutes > 0:
        bags_at_risk = max(db_bags_count, max(0, at_risk_connections))
    else:
        bags_at_risk = db_bags_count

    classification = classify_severity(
        disruption_type=req.disruption_type,
        delay_minutes=req.delay_minutes,
        connecting_passengers=connecting_passengers,
        gate_conflict=gate_conflict,
        crew_fdtl_risk=crew_fdtl_risk,
        bags_at_risk=bags_at_risk,
        severity_override=req.severity_override,
        thresholds=cfg,
    )

    candidates = (
        [_flight_to_snapshot(item) for item in knock_on_candidates]
        if knock_on_candidates is not None
        else db_knock_on_snapshots
    )
    knock_on_flights = _estimate_knock_on_flights(
        base_snapshot,
        candidates,
        disruption_type=req.disruption_type,
        delay_minutes=req.delay_minutes,
        next_gate_flight=existing_next_gate_flight,
        thresholds=cfg,
    )

    timestamp = _parse_utc(created_at_utc) or utc_now()
    sim_id = simulation_id or f"SIM-{timestamp.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    pipeline_request_id = f"REQ-{sim_id}" if req.include_agent_pipeline else None

    # Build an isolated copy of the flight snapshot reflecting the hypothetical scenario.
    simulated_flight = dict(base_snapshot)
    simulated_flight["status"] = (
        "cancelled"
        if req.disruption_type == "cancellation"
        else "diverted"
        if req.disruption_type == "diversion"
        else "delayed"
        if req.delay_minutes > 0
        else simulated_flight.get("status", "on_time")
    )
    simulated_flight["delay_minutes"] = req.delay_minutes
    simulated_flight["severity"] = classification.severity
    simulated_flight["reason"] = req.reason
    simulated_flight["data_source"] = "simulated"
    sched_dep = _parse_utc(base_snapshot.get("scheduled_departure_utc"))
    if sched_dep is not None and req.disruption_type != "cancellation":
        simulated_flight["estimated_departure_utc"] = format_utc_iso(
            sched_dep + timedelta(minutes=req.delay_minutes)
        )

    impact_summary = {
        "affected_passengers": affected_passengers,
        "at_risk_connections": at_risk_connections,
        "knock_on_flights": knock_on_flights,
        "gate_conflict": gate_conflict,
        "bags_at_risk": bags_at_risk,
        "crew_fdtl_risk": crew_fdtl_risk,
    }

    return SimulationResult(
        simulation_id=sim_id,
        airport_code=req.airport_code,
        flight_id=req.flight_id,
        disruption_type=req.disruption_type,
        delay_minutes=req.delay_minutes,
        classified_severity=classification.severity,
        rule_triggered=classification.rule_triggered,
        reason=req.reason,
        impact_summary=impact_summary,
        classification=classification,
        created_at_utc=timestamp,
        pipeline_request_id=pipeline_request_id,
        is_simulation=True,
        persisted_to_live_db=False,
        data_source="simulated",
        simulated_flight_snapshot=simulated_flight,
    )


def persist_simulation_record(session: Any, result: SimulationResult) -> Any:
    """Explicitly store a simulation record tagged ``is_simulation=True``.

    Never modifies the live ``Flight`` row; writes only isolated simulation
    ``Disruption`` and ``OperationalHistory`` records.
    """
    from app.models.airport import Flight
    from app.models.disruption import Disruption, OperationalHistory

    flight_row = (
        session.query(Flight).filter(Flight.flight_id == result.flight_id).one_or_none()
    )
    if flight_row is None:
        raise SimulationValidationError(
            f"No flight was found for ID {result.flight_id!r}.",
            field="flight_id",
            code="FLIGHT_NOT_FOUND",
        )

    disruption = Disruption(
        disruption_id=result.simulation_id,
        airport_code=result.airport_code,
        flight_id=flight_row.id,
        disruption_type=result.disruption_type,
        severity=result.classified_severity,
        delay_minutes=result.delay_minutes,
        root_cause=result.reason,
        rule_triggered=result.rule_triggered,
        status="detected",
        is_simulation=True,
        detected_at_utc=result.created_at_utc,
        data_source="simulated",
    )
    session.add(disruption)
    session.flush()

    history = OperationalHistory(
        event_id=f"EVT-{result.simulation_id}",
        airport_code=result.airport_code,
        flight_id=flight_row.id,
        disruption_id=disruption.id,
        event_type="simulation_run",
        actor="disruption_simulator",
        description=f"What-if simulation {result.simulation_id}: {result.reason}",
        details_json=result.to_dict(),
        is_simulation=True,
        occurred_at_utc=result.created_at_utc,
        data_source="simulated",
    )
    session.add(history)
    session.flush()
    return disruption


def reset_simulations(
    session: Any,
    *,
    simulation_id: str | None = None,
    airport_code: str | None = None,
) -> int:
    """Delete isolated simulation records only (never touches live rows)."""
    from app.models.disruption import Disruption, OperationalHistory

    hist_query = session.query(OperationalHistory).filter(
        OperationalHistory.is_simulation.is_(True)
    )
    dis_query = session.query(Disruption).filter(Disruption.is_simulation.is_(True))

    if simulation_id:
        dis_query = dis_query.filter(Disruption.disruption_id == simulation_id)
        hist_query = hist_query.filter(
            OperationalHistory.event_id == f"EVT-{simulation_id}"
        )
    if airport_code and airport_code.strip().upper() != "ALL":
        code = airport_code.strip().upper()
        dis_query = dis_query.filter(Disruption.airport_code == code)
        hist_query = hist_query.filter(OperationalHistory.airport_code == code)

    hist_query.delete(synchronize_session=False)
    deleted = dis_query.delete(synchronize_session=False)
    session.flush()
    return int(deleted)

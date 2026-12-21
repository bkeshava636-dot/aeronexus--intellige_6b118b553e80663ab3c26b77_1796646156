"""Canonical AgentState and helper utilities for the six-agent pipeline (M5).

Implements the schema documented in ``docs/AGENT_STATE.md`` so that all six
LangGraph nodes read from and return partial updates to one shared state object.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, TypedDict
from uuid import uuid4

from app.config import SUPPORTED_AIRPORTS

DataSource = Literal["live", "mock", "simulated", "cached", "unavailable"]
AirportCode = Literal["HYD", "BOM", "VTZ"]
SeverityLevel = Literal["low", "medium", "high", "critical"]
ExecutionStatus = Literal["pending", "running", "completed", "failed", "partial"]
AgentRunStatus = Literal["pending", "running", "completed", "failed", "skipped"]

VALID_AIRPORT_CODES = frozenset(SUPPORTED_AIRPORTS.keys())
VALID_SEVERITIES = frozenset({"low", "medium", "high", "critical"})
VALID_DATA_SOURCES = frozenset({"live", "mock", "simulated", "cached", "unavailable"})

AGENT_DISPLAY_NAMES: dict[str, tuple[str, Literal["deterministic", "llm"]]] = {
    "flight_delay_agent": ("Flight Delay Agent", "deterministic"),
    "passenger_agent": ("Passenger Agent", "deterministic"),
    "gate_agent": ("Gate Agent", "deterministic"),
    "baggage_agent": ("Baggage Agent", "deterministic"),
    "crew_agent": ("Crew Agent", "deterministic"),
    "resolution_agent": ("Resolution Agent", "llm"),
}

PIPELINE_SEQUENCE: tuple[str, ...] = (
    "flight_delay_agent",
    "passenger_agent",
    "gate_agent",
    "baggage_agent",
    "crew_agent",
    "resolution_agent",
)


class ErrorEntry(TypedDict):
    agent: str
    code: str
    message: str
    severity: Literal["warning", "error", "critical"]
    recoverable: bool
    timestamp_utc: str


class AgentExecutionMeta(TypedDict):
    agent_id: str
    display_name: str
    status: AgentRunStatus
    started_at_utc: Optional[str]
    completed_at_utc: Optional[str]
    duration_ms: Optional[int]
    mode: Literal["deterministic", "llm"]
    summary: Optional[str]
    error_message: Optional[str]


class FlightSnapshot(TypedDict, total=False):
    flight_id: str
    airline: str
    origin: str
    destination: str
    aircraft_type: str
    icao24: Optional[str]
    gate_current: Optional[str]
    terminal: Optional[str]
    scheduled_departure_utc: str
    estimated_departure_utc: Optional[str]
    scheduled_arrival_utc: Optional[str]
    status: str
    delay_minutes: int
    passenger_count: int
    data_source: DataSource
    # Optional richer operational inputs when supplied by M3/M4
    scheduled_turnaround_minutes: int
    available_turnaround_minutes: int
    is_curfew_sensitive: bool
    downline_flight_ids: List[str]
    connecting_passengers: int
    priority_passengers: int
    passengers: List[Dict[str, Any]]
    gate_schedule: List[Dict[str, Any]]
    baggage_records: List[Dict[str, Any]]
    crew_members: List[Dict[str, Any]]


class DisruptionContext(TypedDict, total=False):
    disruption_id: str
    flight_id: str
    airport_code: AirportCode
    disruption_type: str
    severity: SeverityLevel
    delay_minutes: int
    reason: str
    is_simulation: bool
    detected_at_utc: str
    rule_triggered: Optional[str]
    data_source: DataSource


class AirportContext(TypedDict, total=False):
    airport_code: AirportCode
    airport_name: str
    timezone: str
    weather_summary: Optional[str]
    weather_severity: Optional[SeverityLevel]
    active_runways: Optional[int]
    available_gates: List[str]
    gate_capacities: Dict[str, str]
    standby_crew_count: int
    reserve_crew: List[Dict[str, Any]]
    congestion_level: Literal["low", "moderate", "high"]
    data_source: DataSource


class FlightDelayFindings(TypedDict):
    delay_minutes: int
    delay_category: str
    severity: SeverityLevel
    rule_triggered: str
    knock_on_flight_ids: List[str]
    turnaround_breach: bool
    curfew_risk: bool
    recommended_buffer_minutes: int
    rationale: str


class PassengerFindings(TypedDict):
    total_passengers: int
    connecting_passengers: int
    at_risk_connections: int
    missed_connections: int
    unaffected_passengers: int
    priority_passengers: int
    special_assistance_details: Dict[str, int]
    rebooking_required_count: int
    meal_voucher_eligible: int
    hotel_eligible: int
    notification_candidates: int
    rationale: str


class GateFindings(TypedDict):
    current_gate: Optional[str]
    gate_conflict_detected: bool
    conflicting_flight_ids: List[str]
    recommended_gate: Optional[str]
    alternative_gates: List[str]
    gate_compatibility_notes: str
    rationale: str


class BaggageFindings(TypedDict):
    total_bags: int
    transfer_bags: int
    at_risk_bags: int
    hold_count: int
    transfer_count: int
    retag_count: int
    reroute_required_count: int
    hold_action_required: bool
    carousel_impact: Optional[str]
    recommended_actions: List[str]
    rationale: str


class CrewFindings(TypedDict):
    crew_flight_duty_risk: bool
    fdtl_compliant: bool
    affected_crew_ids: List[str]
    flight_deck_at_risk: int
    cabin_crew_at_risk: int
    standby_crew_available: bool
    proposed_replacement_crew_ids: List[str]
    estimated_crew_ready_minutes: int
    rationale: str


class RecoveryAction(TypedDict):
    action_id: str
    category: Literal["flight", "passenger", "gate", "baggage", "crew", "communication"]
    priority: Literal["P1", "P2", "P3"]
    title: str
    description: str
    owner_team: str
    target_resource: Optional[str]
    eta_minutes: Optional[int]
    status: Literal["proposed", "approved", "in_progress", "completed", "rejected"]


class RecoveryPlan(TypedDict):
    plan_id: str
    summary: str
    severity: SeverityLevel
    estimated_recovery_minutes: int
    confidence_score: Optional[float]
    actions: List[RecoveryAction]
    gate_change: Optional[Dict[str, Optional[str]]]
    passenger_impact_summary: str
    crew_impact_summary: str
    baggage_impact_summary: str
    model_used: Optional[str]
    fallback_triggered: bool
    is_mock: bool
    generated_at_utc: str
    approval_status: Literal["pending_review", "approved", "executed", "rejected"]


class NotificationRecord(TypedDict):
    notification_id: str
    channel: Literal["whatsapp", "dashboard", "email_placeholder"]
    recipient_masked: str
    template_type: str
    status: Literal["queued", "sent", "failed", "simulated", "not_configured"]
    rebooking_url: Optional[str]
    qr_checkin_url: Optional[str]
    timestamp_utc: str


class AgentState(TypedDict):
    request_id: str
    airport_code: AirportCode
    flight: FlightSnapshot
    airport_context: AirportContext
    disruption: DisruptionContext

    flight_delay_findings: Optional[FlightDelayFindings]
    passenger_findings: Optional[PassengerFindings]
    gate_findings: Optional[GateFindings]
    baggage_findings: Optional[BaggageFindings]
    crew_findings: Optional[CrewFindings]

    recovery_plan: Optional[RecoveryPlan]
    notifications: List[NotificationRecord]

    execution_status: ExecutionStatus
    agent_statuses: Dict[str, AgentExecutionMeta]
    errors: List[ErrorEntry]
    data_sources: Dict[str, DataSource]
    started_at_utc: str
    updated_at_utc: str
    completed_at_utc: Optional[str]


def utc_now_iso() -> str:
    """Return current timezone-aware UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def make_error_entry(
    agent: str,
    code: str,
    message: str,
    *,
    severity: Literal["warning", "error", "critical"] = "error",
    recoverable: bool = True,
) -> ErrorEntry:
    return {
        "agent": agent,
        "code": code,
        "message": message,
        "severity": severity,
        "recoverable": recoverable,
        "timestamp_utc": utc_now_iso(),
    }


def make_agent_meta(
    agent_id: str,
    *,
    status: AgentRunStatus = "pending",
    started_at_utc: Optional[str] = None,
    completed_at_utc: Optional[str] = None,
    duration_ms: Optional[int] = None,
    summary: Optional[str] = None,
    error_message: Optional[str] = None,
) -> AgentExecutionMeta:
    display_name, mode = AGENT_DISPLAY_NAMES.get(agent_id, (agent_id, "deterministic"))
    return {
        "agent_id": agent_id,
        "display_name": display_name,
        "status": status,
        "started_at_utc": started_at_utc,
        "completed_at_utc": completed_at_utc,
        "duration_ms": duration_ms,
        "mode": mode,
        "summary": summary,
        "error_message": error_message,
    }


def initialise_agent_state(
    *,
    airport_code: str,
    flight: FlightSnapshot,
    disruption: DisruptionContext,
    airport_context: Optional[AirportContext] = None,
    request_id: Optional[str] = None,
) -> AgentState:
    """Build a validated canonical ``AgentState`` ready for LangGraph execution."""
    code = (airport_code or "").strip().upper()
    if code not in VALID_AIRPORT_CODES:
        raise ValueError(
            f"Unsupported airport_code {airport_code!r}. Expected one of {sorted(VALID_AIRPORT_CODES)}."
        )
    if not isinstance(flight, dict) or not str(flight.get("flight_id") or "").strip():
        raise ValueError("flight snapshot must be a dict containing a non-empty 'flight_id'.")
    if not isinstance(disruption, dict) or not str(disruption.get("disruption_id") or "").strip():
        raise ValueError("disruption context must be a dict containing a non-empty 'disruption_id'.")

    airport_info = SUPPORTED_AIRPORTS[code]
    now = utc_now_iso()
    default_source: DataSource = (
        "simulated" if disruption.get("is_simulation") else str(flight.get("data_source") or "mock")  # type: ignore[assignment]
    )
    if default_source not in VALID_DATA_SOURCES:
        default_source = "mock"

    resolved_context: AirportContext = {
        "airport_code": code,  # type: ignore[typeddict-item]
        "airport_name": str(airport_info["name"]),
        "timezone": str(airport_info["timezone"]),
        "weather_summary": None,
        "weather_severity": None,
        "active_runways": 2,
        "available_gates": [],
        "standby_crew_count": 0,
        "congestion_level": "moderate",
        "data_source": default_source,
    }
    if airport_context:
        resolved_context.update(airport_context)

    flight_copy: FlightSnapshot = dict(flight)  # type: ignore[assignment]
    disruption_copy: DisruptionContext = dict(disruption)  # type: ignore[assignment]
    flight_copy.setdefault("data_source", default_source)
    disruption_copy.setdefault("airport_code", code)  # type: ignore[typeddict-item]
    disruption_copy.setdefault("flight_id", str(flight_copy["flight_id"]))
    disruption_copy.setdefault("is_simulation", False)
    disruption_copy.setdefault("detected_at_utc", now)
    disruption_copy.setdefault("data_source", default_source)

    data_sources: Dict[str, DataSource] = {
        "flight": flight_copy.get("data_source", default_source),  # type: ignore[assignment]
        "airport_context": resolved_context.get("data_source", default_source),  # type: ignore[assignment]
        "disruption": disruption_copy.get("data_source", default_source),  # type: ignore[assignment]
    }

    return {
        "request_id": request_id or f"REQ-{uuid4().hex[:10].upper()}",
        "airport_code": code,  # type: ignore[typeddict-item]
        "flight": flight_copy,
        "airport_context": resolved_context,
        "disruption": disruption_copy,
        "flight_delay_findings": None,
        "passenger_findings": None,
        "gate_findings": None,
        "baggage_findings": None,
        "crew_findings": None,
        "recovery_plan": None,
        "notifications": [],
        "execution_status": "pending",
        "agent_statuses": {agent_id: make_agent_meta(agent_id) for agent_id in PIPELINE_SEQUENCE},
        "errors": [],
        "data_sources": data_sources,
        "started_at_utc": now,
        "updated_at_utc": now,
        "completed_at_utc": None,
    }


def parse_utc_iso(value: Optional[str]) -> Optional[datetime]:
    """Parse an ISO-8601 UTC timestamp string safely."""
    if not value:
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

"""Flight Delay Agent — deterministic disruption, delay, and risk analysis (Subtask 3.2.1)."""

from __future__ import annotations

import time
from datetime import timedelta
from typing import Any

from app.services.agents.state import (
    AgentState,
    FlightDelayFindings,
    SeverityLevel,
    make_agent_meta,
    make_error_entry,
    parse_utc_iso,
    utc_now_iso,
)
from app.services.disruption.severity import classify_severity

AGENT_ID = "flight_delay_agent"

# Curfew hours in IST (UTC+5:30) for noise-sensitive late-night departures.
CURFEW_START_HOUR_IST = 23
CURFEW_END_HOUR_IST = 5
IST_OFFSET = timedelta(hours=5, minutes=30)
DEFAULT_TURNAROUND_MINUTES = 45


def run_flight_delay_agent(state: AgentState) -> dict[str, Any]:
    """Evaluate delay duration, severity, turnaround breach, knock-on, and curfew risk."""
    started = utc_now_iso()
    t0 = time.perf_counter()
    statuses = dict(state.get("agent_statuses") or {})
    errors = list(state.get("errors") or [])

    try:
        flight = state.get("flight") or {}
        disruption = state.get("disruption") or {}
        airport_ctx = state.get("airport_context") or {}

        delay_minutes = int(
            max(0, disruption.get("delay_minutes", flight.get("delay_minutes", 0)) or 0)
        )
        disruption_type = str(disruption.get("disruption_type") or "delay").strip().lower()
        status = str(flight.get("status") or "").strip().lower()
        if status == "cancelled":
            disruption_type = "cancellation"

        weather_severity = airport_ctx.get("weather_severity")
        classification = classify_severity(
            disruption_type=disruption_type,
            delay_minutes=delay_minutes,
            connecting_passengers=int(flight.get("connecting_passengers") or 0),
            weather_severity=str(weather_severity) if weather_severity else None,
        )
        severity: SeverityLevel = (
            classification.severity  # type: ignore[assignment]
            if classification.severity in {"low", "medium", "high", "critical"}
            else (
                str(disruption.get("severity") or "low")  # type: ignore[assignment]
                if str(disruption.get("severity") or "low") in {"low", "medium", "high", "critical"}
                else "low"
            )
        )
        delay_category = classification.delay_category

        # Turnaround breach check
        scheduled_turnaround = int(flight.get("scheduled_turnaround_minutes") or DEFAULT_TURNAROUND_MINUTES)
        available_turnaround = int(
            flight.get("available_turnaround_minutes")
            if flight.get("available_turnaround_minutes") is not None
            else max(0, scheduled_turnaround - delay_minutes)
        )
        turnaround_breach = (
            disruption_type == "cancellation"
            or delay_minutes >= scheduled_turnaround
            or available_turnaround < 30
        )

        # Knock-on flights
        downline = [str(fid) for fid in (flight.get("downline_flight_ids") or []) if fid]
        if turnaround_breach or delay_minutes >= 45:
            knock_on_flight_ids = downline
        else:
            knock_on_flight_ids = []

        # Curfew risk based on estimated departure in IST
        curfew_risk = bool(flight.get("is_curfew_sensitive", False))
        sched_dep = parse_utc_iso(flight.get("scheduled_departure_utc"))
        if sched_dep is not None and not curfew_risk:
            est_dep_ist = sched_dep + timedelta(minutes=delay_minutes) + IST_OFFSET
            if est_dep_ist.hour >= CURFEW_START_HOUR_IST or est_dep_ist.hour < CURFEW_END_HOUR_IST:
                curfew_risk = True

        # Recommended operational buffer
        if disruption_type == "cancellation":
            buffer_minutes = 120
        elif delay_minutes >= 90 or curfew_risk:
            buffer_minutes = 45
        elif delay_minutes >= 45 or turnaround_breach:
            buffer_minutes = 30
        elif delay_minutes >= 15:
            buffer_minutes = 15
        else:
            buffer_minutes = 0

        rationale_parts = [
            f"Flight {flight.get('flight_id', 'UNKNOWN')} has {delay_minutes} min delay "
            f"({delay_category}, severity={severity}, rule={classification.rule_triggered})."
        ]
        if turnaround_breach:
            rationale_parts.append(
                f"Turnaround breach detected (remaining {available_turnaround} min vs {scheduled_turnaround} min baseline)."
            )
        if knock_on_flight_ids:
            rationale_parts.append(f"Potential knock-on impact on: {', '.join(knock_on_flight_ids)}.")
        if curfew_risk:
            rationale_parts.append("Estimated departure approaches night-curfew window (23:00–05:00 IST).")

        findings: FlightDelayFindings = {
            "delay_minutes": delay_minutes,
            "delay_category": delay_category,
            "severity": severity,
            "rule_triggered": classification.rule_triggered,
            "knock_on_flight_ids": knock_on_flight_ids,
            "turnaround_breach": turnaround_breach,
            "curfew_risk": curfew_risk,
            "recommended_buffer_minutes": buffer_minutes,
            "rationale": " ".join(rationale_parts),
        }

        updated_disruption = dict(disruption)
        updated_disruption["severity"] = severity
        updated_disruption["delay_minutes"] = delay_minutes
        if not updated_disruption.get("rule_triggered"):
            updated_disruption["rule_triggered"] = classification.rule_triggered

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        statuses[AGENT_ID] = make_agent_meta(
            AGENT_ID,
            status="completed",
            started_at_utc=started,
            completed_at_utc=utc_now_iso(),
            duration_ms=elapsed_ms,
            summary=f"{delay_category.title()} ({delay_minutes}m), severity={severity}, knock-on={len(knock_on_flight_ids)}.",
        )
        return {
            "disruption": updated_disruption,
            "flight_delay_findings": findings,
            "agent_statuses": statuses,
            "errors": errors,
            "execution_status": "running",
            "updated_at_utc": utc_now_iso(),
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        errors.append(make_error_entry(AGENT_ID, "FLIGHT_DELAY_AGENT_ERROR", str(exc)))
        statuses[AGENT_ID] = make_agent_meta(
            AGENT_ID,
            status="failed",
            started_at_utc=started,
            completed_at_utc=utc_now_iso(),
            duration_ms=elapsed_ms,
            error_message=str(exc),
        )
        return {
            "agent_statuses": statuses,
            "errors": errors,
            "execution_status": "partial",
            "updated_at_utc": utc_now_iso(),
        }

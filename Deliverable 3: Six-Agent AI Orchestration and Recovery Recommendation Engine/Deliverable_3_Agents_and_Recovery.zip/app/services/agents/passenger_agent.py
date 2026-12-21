"""Passenger Agent — deterministic connection, assistance, and rebooking analysis (Subtask 3.2.1)."""

from __future__ import annotations

import time
from typing import Any

from app.services.agents.state import (
    AgentState,
    PassengerFindings,
    make_agent_meta,
    make_error_entry,
    utc_now_iso,
)

AGENT_ID = "passenger_agent"

MINIMUM_CONNECTION_TIME_MINUTES = 45
MEAL_VOUCHER_DELAY_MINUTES = 120
HOTEL_ELIGIBLE_DELAY_MINUTES = 360
PRIORITY_CATEGORIES = frozenset({"prm", "wheelchair", "unaccompanied_minor", "um", "medical", "vip", "infant"})


def run_passenger_agent(state: AgentState) -> dict[str, Any]:
    """Identify missed/at-risk connections, special assistance needs, and unaffected travellers."""
    started = utc_now_iso()
    t0 = time.perf_counter()
    statuses = dict(state.get("agent_statuses") or {})
    errors = list(state.get("errors") or [])

    try:
        flight = state.get("flight") or {}
        disruption = state.get("disruption") or {}
        delay_findings = state.get("flight_delay_findings") or {}

        delay_minutes = int(
            delay_findings.get("delay_minutes", disruption.get("delay_minutes", flight.get("delay_minutes", 0))) or 0
        )
        is_cancelled = (
            str(disruption.get("disruption_type") or "").lower() == "cancellation"
            or str(flight.get("status") or "").lower() == "cancelled"
        )

        pax_records = flight.get("passengers")
        special_breakdown: dict[str, int] = {}

        if isinstance(pax_records, list) and pax_records:
            total_passengers = len(pax_records)
            connecting = 0
            missed = 0
            at_risk = 0
            priority = 0

            for pax in pax_records:
                is_conn = bool(pax.get("has_connection") or pax.get("connecting_flight_id"))
                if is_conn:
                    connecting += 1
                    conn_buffer = pax.get("connection_buffer_minutes")
                    if is_cancelled:
                        missed += 1
                    elif conn_buffer is not None:
                        remaining = int(conn_buffer) - delay_minutes
                        if remaining < MINIMUM_CONNECTION_TIME_MINUTES:
                            missed += 1
                        elif remaining < MINIMUM_CONNECTION_TIME_MINUTES + 20:
                            at_risk += 1
                    else:
                        if delay_minutes >= 60:
                            missed += 1
                        elif delay_minutes >= 30:
                            at_risk += 1

                assist = str(pax.get("special_assistance") or "").strip().lower()
                is_priority = bool(pax.get("is_priority")) or assist in PRIORITY_CATEGORIES
                if is_priority:
                    priority += 1
                    label = assist if assist else "priority"
                    special_breakdown[label] = special_breakdown.get(label, 0) + 1
        else:
            total_passengers = max(0, int(flight.get("passenger_count") or 0))
            if flight.get("connecting_passengers") is not None:
                connecting = max(0, min(total_passengers, int(flight.get("connecting_passengers") or 0)))
            else:
                connecting = round(total_passengers * 0.25)

            if is_cancelled:
                missed = connecting
                at_risk = 0
            elif delay_minutes >= 60:
                missed = round(connecting * 0.6)
                at_risk = connecting - missed
            elif delay_minutes >= 30:
                missed = round(connecting * 0.2)
                at_risk = round(connecting * 0.5)
            elif delay_minutes >= 15:
                missed = 0
                at_risk = round(connecting * 0.2)
            else:
                missed = 0
                at_risk = 0

            if flight.get("priority_passengers") is not None:
                priority = max(0, min(total_passengers, int(flight.get("priority_passengers") or 0)))
            else:
                priority = round(total_passengers * 0.05)
            if priority > 0:
                special_breakdown["special_assistance"] = priority

        rebooking_required = total_passengers if is_cancelled else missed
        unaffected = max(0, total_passengers - (rebooking_required + at_risk))
        if not is_cancelled and delay_minutes >= 15:
            # All passengers still receive updated departure notifications,
            # though only missed/at-risk connections require rebooking.
            notification_candidates = total_passengers
        elif is_cancelled:
            notification_candidates = total_passengers
        else:
            notification_candidates = missed + at_risk + priority

        meal_eligible = total_passengers if (is_cancelled or delay_minutes >= MEAL_VOUCHER_DELAY_MINUTES) else 0
        hotel_eligible = (
            total_passengers
            if (is_cancelled and delay_findings.get("curfew_risk"))
            or delay_minutes >= HOTEL_ELIGIBLE_DELAY_MINUTES
            else 0
        )

        rationale = (
            f"{total_passengers} passengers assessed: {missed} missed connections, "
            f"{at_risk} at-risk connections, {priority} special-assistance/priority passengers, "
            f"{rebooking_required} requiring rebooking, and {unaffected} unaffected."
        )
        if meal_eligible:
            rationale += f" {meal_eligible} eligible for meal vouchers."
        if hotel_eligible:
            rationale += f" {hotel_eligible} eligible for hotel accommodation."

        findings: PassengerFindings = {
            "total_passengers": total_passengers,
            "connecting_passengers": connecting,
            "at_risk_connections": at_risk + missed,
            "missed_connections": missed,
            "unaffected_passengers": unaffected,
            "priority_passengers": priority,
            "special_assistance_details": special_breakdown,
            "rebooking_required_count": rebooking_required,
            "meal_voucher_eligible": meal_eligible,
            "hotel_eligible": hotel_eligible,
            "notification_candidates": notification_candidates,
            "rationale": rationale,
        }

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        statuses[AGENT_ID] = make_agent_meta(
            AGENT_ID,
            status="completed",
            started_at_utc=started,
            completed_at_utc=utc_now_iso(),
            duration_ms=elapsed_ms,
            summary=f"{missed} missed, {at_risk} at-risk, {priority} priority, {unaffected} unaffected.",
        )
        return {
            "passenger_findings": findings,
            "agent_statuses": statuses,
            "errors": errors,
            "updated_at_utc": utc_now_iso(),
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        errors.append(make_error_entry(AGENT_ID, "PASSENGER_AGENT_ERROR", str(exc)))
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

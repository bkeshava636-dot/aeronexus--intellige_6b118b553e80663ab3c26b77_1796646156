"""Gate Agent — deterministic conflict detection and compatible gate recommendation (Subtask 3.2.2)."""

from __future__ import annotations

import time
from typing import Any

from app.services.agents.state import (
    AgentState,
    GateFindings,
    make_agent_meta,
    make_error_entry,
    utc_now_iso,
)

AGENT_ID = "gate_agent"

WIDEBODY_PREFIXES = ("A330", "A340", "A350", "A380", "B747", "B767", "B777", "B787")


def _is_widebody(aircraft_type: str) -> bool:
    upper = (aircraft_type or "").upper()
    return any(upper.startswith(prefix) for prefix in WIDEBODY_PREFIXES)


def _is_gate_compatible(gate_code: str, aircraft_type: str, gate_capacities: dict[str, str]) -> bool:
    if not _is_widebody(aircraft_type):
        return True
    cap = str(gate_capacities.get(gate_code) or "narrowbody").strip().lower()
    return cap in {"widebody", "heavy", "code_e", "code_f", "all"}


def run_gate_agent(state: AgentState) -> dict[str, Any]:
    """Detect gate scheduling conflicts and recommend compatible available gates."""
    started = utc_now_iso()
    t0 = time.perf_counter()
    statuses = dict(state.get("agent_statuses") or {})
    errors = list(state.get("errors") or [])

    try:
        flight = state.get("flight") or {}
        airport_ctx = state.get("airport_context") or {}
        disruption = state.get("disruption") or {}
        delay_findings = state.get("flight_delay_findings") or {}

        flight_id = str(flight.get("flight_id") or "")
        current_gate = flight.get("gate_current")
        aircraft_type = str(flight.get("aircraft_type") or "A320")
        delay_minutes = int(
            delay_findings.get("delay_minutes", disruption.get("delay_minutes", flight.get("delay_minutes", 0))) or 0
        )

        gate_schedule = flight.get("gate_schedule") or []
        available_gates = [str(g) for g in (airport_ctx.get("available_gates") or []) if g]
        gate_capacities = {str(k): str(v) for k, v in (airport_ctx.get("gate_capacities") or {}).items()}

        conflicting_flight_ids: list[str] = []
        if current_gate and isinstance(gate_schedule, list):
            for entry in gate_schedule:
                entry_gate = entry.get("gate_code")
                entry_flight = str(entry.get("flight_id") or "")
                if entry_gate == current_gate and entry_flight and entry_flight != flight_id:
                    overlap_minutes = entry.get("buffer_minutes")
                    if overlap_minutes is None:
                        if delay_minutes >= 30:
                            conflicting_flight_ids.append(entry_flight)
                    elif int(overlap_minutes) - delay_minutes < 15:
                        conflicting_flight_ids.append(entry_flight)

        disruption_type = str(disruption.get("disruption_type") or "").lower()
        gate_conflict = bool(conflicting_flight_ids) or disruption_type == "gate_conflict"

        # Filter compatible candidate gates (exclude current gate when in conflict)
        candidates = [
            g for g in available_gates
            if g != current_gate and _is_gate_compatible(g, aircraft_type, gate_capacities)
        ]

        if gate_conflict:
            recommended_gate = candidates[0] if candidates else None
            alternatives = candidates[1:4]
            if recommended_gate:
                compat_notes = (
                    f"Gate {recommended_gate} is compatible with {aircraft_type}"
                    f"{' (widebody-rated)' if _is_widebody(aircraft_type) else ''} and currently available."
                )
            else:
                compat_notes = (
                    f"No compatible spare gate found for {aircraft_type}; coordinate remote stand or hold."
                )
            rationale = (
                f"Gate conflict detected on {current_gate or 'unassigned'} "
                f"(conflicting flights: {', '.join(conflicting_flight_ids) or 'reported conflict'}). "
                f"Recommended reassignment: {recommended_gate or 'NONE — remote stand required'}."
            )
        else:
            recommended_gate = current_gate
            alternatives = candidates[:3]
            compat_notes = (
                f"Current gate {current_gate or 'TBD'} remains compatible with {aircraft_type}."
            )
            rationale = (
                f"No gate conflict detected for {flight_id} at gate {current_gate or 'TBD'} "
                f"with {delay_minutes} min delay."
            )

        findings: GateFindings = {
            "current_gate": current_gate,
            "gate_conflict_detected": gate_conflict,
            "conflicting_flight_ids": conflicting_flight_ids,
            "recommended_gate": recommended_gate,
            "alternative_gates": alternatives,
            "gate_compatibility_notes": compat_notes,
            "rationale": rationale,
        }

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        statuses[AGENT_ID] = make_agent_meta(
            AGENT_ID,
            status="completed",
            started_at_utc=started,
            completed_at_utc=utc_now_iso(),
            duration_ms=elapsed_ms,
            summary=(
                f"Conflict on {current_gate} -> recommend {recommended_gate or 'remote stand'}."
                if gate_conflict
                else f"No conflict on {current_gate or 'TBD'}."
            ),
        )
        return {
            "gate_findings": findings,
            "agent_statuses": statuses,
            "errors": errors,
            "updated_at_utc": utc_now_iso(),
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        errors.append(make_error_entry(AGENT_ID, "GATE_AGENT_ERROR", str(exc)))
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

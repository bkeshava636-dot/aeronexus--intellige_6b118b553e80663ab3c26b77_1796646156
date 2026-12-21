"""Crew Agent — deterministic FDTL / Flight Time Limitation compliance check (Subtask 3.2.3)."""

from __future__ import annotations

import time
from typing import Any

from app.services.agents.state import (
    AgentState,
    CrewFindings,
    make_agent_meta,
    make_error_entry,
    utc_now_iso,
)

AGENT_ID = "crew_agent"

# Default DGCA-inspired maximum daily flight duty period (hours)
MAX_FDP_FLIGHT_DECK_HOURS = 10.0
MAX_FDP_CABIN_CREW_HOURS = 12.0
RESERVE_CALLOUT_MINUTES = 45
FLIGHT_DECK_ROLES = frozenset({"captain", "first_officer", "pilot", "flight_deck", "copilot"})


def _is_flight_deck(role: str) -> bool:
    normalized = (role or "").strip().lower()
    return any(key in normalized for key in FLIGHT_DECK_ROLES)


def run_crew_agent(state: AgentState) -> dict[str, Any]:
    """Evaluate flight deck and cabin crew against FDTL limits and propose reserve replacements."""
    started = utc_now_iso()
    t0 = time.perf_counter()
    statuses = dict(state.get("agent_statuses") or {})
    errors = list(state.get("errors") or [])

    try:
        flight = state.get("flight") or {}
        airport_ctx = state.get("airport_context") or {}
        disruption = state.get("disruption") or {}
        delay_findings = state.get("flight_delay_findings") or {}

        delay_minutes = int(
            delay_findings.get("delay_minutes", disruption.get("delay_minutes", flight.get("delay_minutes", 0))) or 0
        )
        delay_hours = delay_minutes / 60.0
        disruption_type = str(disruption.get("disruption_type") or "").lower()

        crew_members = flight.get("crew_members") or []
        reserve_crew = airport_ctx.get("reserve_crew") or []
        standby_count = int(airport_ctx.get("standby_crew_count") or len(reserve_crew))

        affected_ids: list[str] = []
        flight_deck_at_risk = 0
        cabin_crew_at_risk = 0
        replacement_ids: list[str] = []

        if isinstance(crew_members, list) and crew_members:
            for member in crew_members:
                crew_id = str(member.get("crew_id") or "")
                role = str(member.get("role") or "")
                is_deck = _is_flight_deck(role)
                max_duty = float(
                    member.get("max_duty_hours")
                    or (MAX_FDP_FLIGHT_DECK_HOURS if is_deck else MAX_FDP_CABIN_CREW_HOURS)
                )
                current_duty = float(member.get("duty_hours_elapsed") or 0.0)
                projected_duty = current_duty + delay_hours + float(member.get("remaining_sector_hours") or 2.0)

                if projected_duty > max_duty or str(member.get("status") or "").lower() == "unavailable":
                    if crew_id:
                        affected_ids.append(crew_id)
                    if is_deck:
                        flight_deck_at_risk += 1
                    else:
                        cabin_crew_at_risk += 1

            # Match qualified reserve crew by deck/cabin category
            used_reserves: set[str] = set()
            for need_deck, count in ((True, flight_deck_at_risk), (False, cabin_crew_at_risk)):
                if count <= 0:
                    continue
                assigned = 0
                for candidate in reserve_crew:
                    cid = str(candidate.get("crew_id") or "")
                    if not cid or cid in used_reserves:
                        continue
                    if str(candidate.get("status") or "standby").lower() not in {"standby", "available"}:
                        continue
                    if _is_flight_deck(str(candidate.get("role") or "")) == need_deck:
                        replacement_ids.append(cid)
                        used_reserves.add(cid)
                        assigned += 1
                        if assigned >= count:
                            break
        else:
            # Heuristic evaluation when individual crew rosters are not supplied.
            if disruption_type == "crew_shortage":
                affected_ids = ["FD-ROSTER-TBD"]
                flight_deck_at_risk = 1
            elif delay_minutes >= 90:
                affected_ids = ["FD-ROSTER-TBD", "CC-ROSTER-TBD"]
                flight_deck_at_risk = 1
                cabin_crew_at_risk = 1
            elif delay_minutes >= 60:
                affected_ids = ["FD-ROSTER-TBD"]
                flight_deck_at_risk = 1

            needed = flight_deck_at_risk + cabin_crew_at_risk
            if needed > 0 and standby_count > 0:
                for idx in range(min(needed, standby_count)):
                    if idx < len(reserve_crew) and reserve_crew[idx].get("crew_id"):
                        replacement_ids.append(str(reserve_crew[idx]["crew_id"]))
                    else:
                        replacement_ids.append(f"RSV-{state.get('airport_code', 'AP')}-{idx + 1:02d}")

        fdtl_risk = bool(affected_ids)
        standby_available = (
            standby_count >= max(1, len(affected_ids)) if fdtl_risk else standby_count > 0
        )
        if not fdtl_risk:
            ready_minutes = 0
        elif standby_available:
            ready_minutes = RESERVE_CALLOUT_MINUTES
        else:
            ready_minutes = 180

        if fdtl_risk:
            rationale = (
                f"FDTL risk detected for {len(affected_ids)} crew member(s) "
                f"(flight deck={flight_deck_at_risk}, cabin={cabin_crew_at_risk}). "
            )
            if replacement_ids:
                rationale += (
                    f"Proposed reserve replacement(s): {', '.join(replacement_ids)} "
                    f"(estimated ready in {ready_minutes} min)."
                )
            else:
                rationale += "Insufficient standby crew available; escalate to Crew Scheduling immediately."
        else:
            rationale = (
                f"All crew remain within FDTL limits for a {delay_minutes} min delay "
                f"({standby_count} standby crew available if further delay occurs)."
            )

        findings: CrewFindings = {
            "crew_flight_duty_risk": fdtl_risk,
            "fdtl_compliant": not fdtl_risk,
            "affected_crew_ids": affected_ids,
            "flight_deck_at_risk": flight_deck_at_risk,
            "cabin_crew_at_risk": cabin_crew_at_risk,
            "standby_crew_available": standby_available,
            "proposed_replacement_crew_ids": replacement_ids,
            "estimated_crew_ready_minutes": ready_minutes,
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
                f"FDTL risk: {len(affected_ids)} affected, {len(replacement_ids)} reserve proposed."
                if fdtl_risk
                else "Crew FDTL compliant."
            ),
        )
        return {
            "crew_findings": findings,
            "agent_statuses": statuses,
            "errors": errors,
            "updated_at_utc": utc_now_iso(),
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        errors.append(make_error_entry(AGENT_ID, "CREW_AGENT_ERROR", str(exc)))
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

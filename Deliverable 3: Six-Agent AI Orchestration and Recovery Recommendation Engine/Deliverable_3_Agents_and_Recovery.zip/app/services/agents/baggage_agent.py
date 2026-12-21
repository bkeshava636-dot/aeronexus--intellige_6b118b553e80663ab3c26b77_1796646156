"""Baggage Agent — deterministic hold, transfer, and re-tagging assessment (Subtask 3.2.2)."""

from __future__ import annotations

import time
from typing import Any

from app.services.agents.state import (
    AgentState,
    BaggageFindings,
    make_agent_meta,
    make_error_entry,
    utc_now_iso,
)

AGENT_ID = "baggage_agent"


def run_baggage_agent(state: AgentState) -> dict[str, Any]:
    """Assess baggage handling requirements and recommend hold/transfer/re-tag actions."""
    started = utc_now_iso()
    t0 = time.perf_counter()
    statuses = dict(state.get("agent_statuses") or {})
    errors = list(state.get("errors") or [])

    try:
        flight = state.get("flight") or {}
        disruption = state.get("disruption") or {}
        pax_findings = state.get("passenger_findings") or {}
        gate_findings = state.get("gate_findings") or {}

        is_cancelled = (
            str(disruption.get("disruption_type") or "").lower() == "cancellation"
            or str(flight.get("status") or "").lower() == "cancelled"
        )
        gate_changed = bool(
            gate_findings.get("gate_conflict_detected")
            and gate_findings.get("recommended_gate")
            and gate_findings.get("recommended_gate") != gate_findings.get("current_gate")
        )

        bag_records = flight.get("baggage_records")
        if isinstance(bag_records, list) and bag_records:
            total_bags = len(bag_records)
            transfer_bags = sum(1 for b in bag_records if b.get("is_transfer"))
            at_risk_bags = sum(
                1 for b in bag_records if b.get("is_transfer") and (is_cancelled or b.get("at_risk", True))
            )
            retag_count = total_bags if is_cancelled else sum(1 for b in bag_records if b.get("requires_retag"))
            hold_count = sum(1 for b in bag_records if not b.get("is_transfer") and is_cancelled)
        else:
            total_pax = int(pax_findings.get("total_passengers") or flight.get("passenger_count") or 0)
            total_bags = max(0, round(total_pax * 1.15))
            connecting = int(pax_findings.get("connecting_passengers") or 0)
            at_risk_pax = int(pax_findings.get("at_risk_connections") or 0)
            transfer_bags = max(0, round(connecting * 1.1))
            at_risk_bags = total_bags if is_cancelled else max(0, min(transfer_bags, round(at_risk_pax * 1.1)))
            retag_count = int(pax_findings.get("rebooking_required_count") or 0)
            if is_cancelled:
                retag_count = total_bags
            hold_count = max(0, total_bags - retag_count) if (is_cancelled or gate_changed) else 0

        transfer_count = at_risk_bags if not is_cancelled else 0
        hold_action_required = is_cancelled or gate_changed or at_risk_bags > 0

        actions: list[str] = []
        if is_cancelled:
            actions.append(f"Hold {hold_count} terminating bags for passenger collection or re-flight staging.")
            actions.append(f"Re-tag {retag_count} bags once passengers are confirmed on replacement flights.")
        else:
            if gate_changed:
                actions.append(
                    f"Redirect baggage belt feed from {gate_findings.get('current_gate')} to "
                    f"{gate_findings.get('recommended_gate')}."
                )
            if transfer_count > 0:
                actions.append(f"Expedite hot-transfer handling for {transfer_count} at-risk connecting bags.")
            if retag_count > 0:
                actions.append(f"Re-tag {retag_count} bags linked to missed-connection rebookings.")
            if not actions:
                actions.append("Maintain standard baggage loading sequence; no intervention required.")

        carousel_impact: str | None = None
        if is_cancelled:
            carousel_impact = "Assign return-to-passenger carousel for cancelled flight baggage offload."
        elif gate_changed:
            carousel_impact = (
                f"Update departure sortation chute from {gate_findings.get('current_gate')} "
                f"to {gate_findings.get('recommended_gate')}."
            )
        elif at_risk_bags > 0:
            carousel_impact = "Prioritise transfer belt routing for connecting baggage."

        rationale = (
            f"Assessed {total_bags} bags ({transfer_bags} transfer, {at_risk_bags} at-risk). "
            f"Actions: hold={hold_count}, transfer={transfer_count}, retag={retag_count}."
        )

        findings: BaggageFindings = {
            "total_bags": total_bags,
            "transfer_bags": transfer_bags,
            "at_risk_bags": at_risk_bags,
            "hold_count": hold_count,
            "transfer_count": transfer_count,
            "retag_count": retag_count,
            "reroute_required_count": retag_count,
            "hold_action_required": hold_action_required,
            "carousel_impact": carousel_impact,
            "recommended_actions": actions,
            "rationale": rationale,
        }

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        statuses[AGENT_ID] = make_agent_meta(
            AGENT_ID,
            status="completed",
            started_at_utc=started,
            completed_at_utc=utc_now_iso(),
            duration_ms=elapsed_ms,
            summary=f"{total_bags} bags: hold={hold_count}, transfer={transfer_count}, retag={retag_count}.",
        )
        return {
            "baggage_findings": findings,
            "agent_statuses": statuses,
            "errors": errors,
            "updated_at_utc": utc_now_iso(),
        }
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        errors.append(make_error_entry(AGENT_ID, "BAGGAGE_AGENT_ERROR", str(exc)))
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

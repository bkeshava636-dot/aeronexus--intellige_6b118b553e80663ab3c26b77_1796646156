"""Resolution Agent — Groq primary/fallback recovery synthesis (Subtasks 3.2.4 & 3.3.1).

Reuses M1's shared ``GroqClient`` so primary and fallback model configuration
remains centralised in ``app/config.py`` without duplicating provider clients.
"""

from __future__ import annotations

import json
import time
from typing import Any, Optional
from uuid import uuid4

from app.config import load_config
from app.services.agents.state import (
    AgentState,
    ExecutionStatus,
    PIPELINE_SEQUENCE,
    RecoveryAction,
    RecoveryPlan,
    SeverityLevel,
    make_agent_meta,
    make_error_entry,
    utc_now_iso,
)
from app.services.providers.base import ProviderError
from app.services.providers.groq_client import GroqClient

AGENT_ID = "resolution_agent"

VALID_CATEGORIES = frozenset({"flight", "passenger", "gate", "baggage", "crew", "communication"})
VALID_PRIORITIES = frozenset({"P1", "P2", "P3"})
VALID_SEVERITIES = frozenset({"low", "medium", "high", "critical"})

SYSTEM_PROMPT = (
    "You are the AeroNexus Resolution Agent for Indian airport operations (HYD, BOM, VTZ). "
    "Synthesise the five specialist agent findings into a single concise, prioritised JSON recovery plan. "
    "Return ONLY valid JSON with keys: summary (str), estimated_recovery_minutes (int), "
    "confidence_score (float 0.0-1.0 or null), actions (list of objects with category "
    "[flight|passenger|gate|baggage|crew|communication], priority [P1|P2|P3], title, description, "
    "owner_team, target_resource, eta_minutes), passenger_impact_summary (str), "
    "crew_impact_summary (str), baggage_impact_summary (str). "
    "Do not invent facts not supported by the findings."
)


def _default_groq_client() -> GroqClient:
    return GroqClient(load_config().groq)


def _build_deterministic_actions(state: AgentState) -> list[RecoveryAction]:
    """Build structured prioritised actions directly from the five specialist findings."""
    actions: list[RecoveryAction] = []
    delay = state.get("flight_delay_findings") or {}
    pax = state.get("passenger_findings") or {}
    gate = state.get("gate_findings") or {}
    bag = state.get("baggage_findings") or {}
    crew = state.get("crew_findings") or {}

    def _add(
        category: str,
        priority: str,
        title: str,
        description: str,
        owner_team: str,
        target_resource: Optional[str] = None,
        eta_minutes: Optional[int] = None,
    ) -> None:
        actions.append(
            {
                "action_id": f"ACT-{len(actions) + 1:03d}",
                "category": category,  # type: ignore[typeddict-item]
                "priority": priority,  # type: ignore[typeddict-item]
                "title": title,
                "description": description,
                "owner_team": owner_team,
                "target_resource": target_resource,
                "eta_minutes": eta_minutes,
                "status": "proposed",
            }
        )

    if delay.get("delay_minutes", 0) >= 15 or delay.get("delay_category") == "cancellation":
        _add(
            "flight",
            "P1" if delay.get("severity") in {"high", "critical"} else "P2",
            "Update flight schedule and notify downline stations",
            str(delay.get("rationale") or "Publish revised departure time and turnaround buffer."),
            "flight_ops",
            target_resource=str((state.get("flight") or {}).get("flight_id") or None),
            eta_minutes=10,
        )

    if crew.get("crew_flight_duty_risk"):
        replacements = crew.get("proposed_replacement_crew_ids") or []
        _add(
            "crew",
            "P1",
            "Activate reserve crew for FDTL compliance",
            str(crew.get("rationale") or "Replace at-risk crew members before duty limit breach."),
            "crew_scheduling",
            target_resource=", ".join(replacements) if replacements else "Reserve Pool",
            eta_minutes=int(crew.get("estimated_crew_ready_minutes") or 45),
        )

    if gate.get("gate_conflict_detected") and gate.get("recommended_gate"):
        _add(
            "gate",
            "P1",
            f"Reassign flight gate to {gate['recommended_gate']}",
            str(gate.get("rationale") or "Resolve scheduling conflict by switching gates."),
            "gate_control",
            target_resource=f"Gate {gate['recommended_gate']}",
            eta_minutes=15,
        )

    if (pax.get("rebooking_required_count") or 0) > 0 or (pax.get("priority_passengers") or 0) > 0:
        _add(
            "passenger",
            "P1" if (pax.get("rebooking_required_count") or 0) > 0 else "P2",
            "Rebook missed connections and assist priority passengers",
            str(pax.get("rationale") or "Prioritise PRM/special-assistance passengers and rebookings."),
            "passenger_services",
            target_resource=f"{pax.get('rebooking_required_count', 0)} pax",
            eta_minutes=20,
        )

    if bag.get("hold_action_required"):
        _add(
            "baggage",
            "P2",
            "Execute baggage hold/transfer/re-tag plan",
            "; ".join(bag.get("recommended_actions") or [str(bag.get("rationale") or "")]),
            "baggage_handling",
            target_resource=f"{bag.get('at_risk_bags', 0)} at-risk bags",
            eta_minutes=25,
        )

    if (pax.get("notification_candidates") or 0) > 0:
        _add(
            "communication",
            "P2",
            "Send disruption updates and QR/rebooking links",
            f"Queue WhatsApp/dashboard notifications for {pax.get('notification_candidates', 0)} passenger(s).",
            "passenger_comms",
            target_resource="Twilio WhatsApp / Portal",
            eta_minutes=5,
        )

    if not actions:
        _add(
            "flight",
            "P3",
            "Monitor flight status",
            "No immediate recovery intervention required; continue routine monitoring.",
            "flight_ops",
            eta_minutes=15,
        )

    priority_rank = {"P1": 0, "P2": 1, "P3": 2}
    actions.sort(key=lambda item: priority_rank.get(item["priority"], 9))
    for idx, act in enumerate(actions, start=1):
        act["action_id"] = f"ACT-{idx:03d}"
    return actions


def _normalise_llm_actions(raw_actions: Any, fallback_actions: list[RecoveryAction]) -> list[RecoveryAction]:
    if not isinstance(raw_actions, list) or not raw_actions:
        return fallback_actions

    normalised: list[RecoveryAction] = []
    for idx, item in enumerate(raw_actions, start=1):
        if isinstance(item, str):
            normalised.append(
                {
                    "action_id": f"ACT-{idx:03d}",
                    "category": "flight",
                    "priority": "P1" if idx == 1 else "P2",
                    "title": item[:120],
                    "description": item,
                    "owner_team": "operations",
                    "target_resource": None,
                    "eta_minutes": None,
                    "status": "proposed",
                }
            )
            continue
        if not isinstance(item, dict):
            continue
        category = str(item.get("category") or "flight").strip().lower()
        if category not in VALID_CATEGORIES:
            category = "flight"
        priority = str(item.get("priority") or "P2").strip().upper()
        if priority not in VALID_PRIORITIES:
            priority = "P2"
        eta_raw = item.get("eta_minutes")
        eta_minutes = int(eta_raw) if isinstance(eta_raw, (int, float)) and eta_raw >= 0 else None
        normalised.append(
            {
                "action_id": str(item.get("action_id") or f"ACT-{idx:03d}"),
                "category": category,  # type: ignore[typeddict-item]
                "priority": priority,  # type: ignore[typeddict-item]
                "title": str(item.get("title") or item.get("action") or f"Recovery Action {idx}"),
                "description": str(item.get("description") or item.get("title") or ""),
                "owner_team": str(item.get("owner_team") or "operations"),
                "target_resource": str(item["target_resource"]) if item.get("target_resource") else None,
                "eta_minutes": eta_minutes,
                "status": "proposed",
            }
        )

    return normalised or fallback_actions


def _estimate_recovery_minutes(state: AgentState) -> int:
    delay = state.get("flight_delay_findings") or {}
    crew = state.get("crew_findings") or {}
    gate = state.get("gate_findings") or {}
    candidates = [
        int(delay.get("recommended_buffer_minutes") or 0),
        int(crew.get("estimated_crew_ready_minutes") or 0),
        30 if gate.get("gate_conflict_detected") else 0,
        20 if (delay.get("delay_minutes") or 0) >= 15 else 0,
    ]
    return max(candidates)


def _derive_execution_status(statuses: dict[str, Any], resolution_ok: bool) -> ExecutionStatus:
    specialist_ids = [aid for aid in PIPELINE_SEQUENCE if aid != AGENT_ID]
    any_specialist_failed = any(statuses.get(aid, {}).get("status") == "failed" for aid in specialist_ids)
    if not resolution_ok:
        return "failed" if any_specialist_failed else "partial"
    if any_specialist_failed:
        return "partial"
    return "completed"


def run_resolution_agent(
    state: AgentState,
    *,
    groq_client: Optional[GroqClient] = None,
) -> dict[str, Any]:
    """Synthesise specialist findings via Groq primary/fallback into a validated ``RecoveryPlan``."""
    started = utc_now_iso()
    t0 = time.perf_counter()
    statuses = dict(state.get("agent_statuses") or {})
    errors = list(state.get("errors") or [])
    data_sources = dict(state.get("data_sources") or {})

    client = groq_client or _default_groq_client()
    flight = state.get("flight") or {}
    disruption = state.get("disruption") or {}
    delay = state.get("flight_delay_findings") or {}
    pax = state.get("passenger_findings") or {}
    gate = state.get("gate_findings") or {}
    bag = state.get("baggage_findings") or {}
    crew = state.get("crew_findings") or {}

    raw_sev = str(delay.get("severity") or disruption.get("severity") or "medium").lower()
    severity: SeverityLevel = raw_sev if raw_sev in VALID_SEVERITIES else "medium"  # type: ignore[assignment]
    deterministic_actions = _build_deterministic_actions(state)
    default_eta = _estimate_recovery_minutes(state)

    gate_change: Optional[dict[str, Optional[str]]] = None
    if gate.get("gate_conflict_detected") and gate.get("recommended_gate"):
        gate_change = {
            "from": gate.get("current_gate"),
            "to": gate.get("recommended_gate"),
        }

    user_payload = {
        "airport_code": state.get("airport_code"),
        "flight": {
            "flight_id": flight.get("flight_id"),
            "origin": flight.get("origin"),
            "destination": flight.get("destination"),
            "aircraft_type": flight.get("aircraft_type"),
            "status": flight.get("status"),
            "gate_current": flight.get("gate_current"),
        },
        "disruption": {
            "disruption_type": disruption.get("disruption_type"),
            "severity": severity,
            "delay_minutes": delay.get("delay_minutes", disruption.get("delay_minutes", 0)),
            "reason": disruption.get("reason"),
            "is_simulation": bool(disruption.get("is_simulation", False)),
        },
        "findings": {
            "flight_delay": delay,
            "passenger": pax,
            "gate": gate,
            "baggage": bag,
            "crew": crew,
        },
    }

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(user_payload)},
    ]

    model_used: Optional[str] = None
    fallback_triggered = False
    is_mock = True
    resolution_ok = True
    llm_data: dict[str, Any] = {}

    try:
        result = client.generate_structured(messages, temperature=0.2, max_tokens=1024, json_mode=True)
        model_used = result.model
        is_mock = result.data_source != "live"
        data_sources["recovery_plan"] = result.data_source  # type: ignore[assignment]
        if isinstance(result.data, dict):
            llm_data = result.data
        primary_model = client.config.primary_model
        failed_attempts = [
            a for a in result.attempts if a.get("status") not in {"success", "mock"}
        ]
        fallback_triggered = bool(failed_attempts) or (
            result.data_source == "live" and model_used is not None and model_used != primary_model
        )
        if fallback_triggered:
            errors.append(
                make_error_entry(
                    AGENT_ID,
                    "GROQ_FALLBACK_USED",
                    f"Primary Groq model unavailable; recovery synthesised with fallback model '{model_used}'.",
                    severity="warning",
                    recoverable=True,
                )
            )
    except ProviderError as exc:
        resolution_ok = False
        is_mock = True
        fallback_triggered = True
        data_sources["recovery_plan"] = "unavailable"
        errors.append(
            make_error_entry(
                AGENT_ID,
                exc.code,
                f"Groq recovery synthesis failed ({exc.message}); using deterministic recovery plan fallback.",
                severity="error",
                recoverable=True,
            )
        )

    # Extract & validate structured plan fields
    summary = str(llm_data.get("summary") or "").strip()
    if not summary or is_mock and "GROQ_API_KEY is not configured" in summary:
        summary = (
            f"Coordinated {severity}-severity recovery plan for flight "
            f"{flight.get('flight_id', 'UNKNOWN')} at {state.get('airport_code', 'AP')}: "
            f"{len(deterministic_actions)} prioritised action(s) across affected teams."
        )
        if is_mock and data_sources.get("recovery_plan") == "mock":
            summary += " (Synthesised in mock mode because GROQ_API_KEY is not configured.)"

    raw_actions = llm_data.get("actions") or llm_data.get("recommended_actions")
    actions = (
        _normalise_llm_actions(raw_actions, deterministic_actions)
        if not is_mock
        else deterministic_actions
    )

    raw_eta = llm_data.get("estimated_recovery_minutes")
    estimated_recovery_minutes = (
        int(raw_eta) if isinstance(raw_eta, (int, float)) and raw_eta >= 0 else default_eta
    )

    raw_conf = llm_data.get("confidence_score")
    if isinstance(raw_conf, (int, float)) and 0.0 <= float(raw_conf) <= 1.0:
        confidence_score: Optional[float] = round(float(raw_conf), 2)
    else:
        confidence_score = None

    plan: RecoveryPlan = {
        "plan_id": f"PLAN-{uuid4().hex[:8].upper()}",
        "summary": summary,
        "severity": severity,
        "estimated_recovery_minutes": estimated_recovery_minutes,
        "confidence_score": confidence_score,
        "actions": actions,
        "gate_change": gate_change,
        "passenger_impact_summary": str(
            llm_data.get("passenger_impact_summary")
            or pax.get("rationale")
            or "Passenger impact assessment unavailable."
        ),
        "crew_impact_summary": str(
            llm_data.get("crew_impact_summary")
            or crew.get("rationale")
            or "Crew impact assessment unavailable."
        ),
        "baggage_impact_summary": str(
            llm_data.get("baggage_impact_summary")
            or bag.get("rationale")
            or "Baggage impact assessment unavailable."
        ),
        "model_used": model_used,
        "fallback_triggered": fallback_triggered,
        "is_mock": is_mock,
        "generated_at_utc": utc_now_iso(),
        "approval_status": "pending_review",
    }

    completed = utc_now_iso()
    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    statuses[AGENT_ID] = make_agent_meta(
        AGENT_ID,
        status="completed" if resolution_ok else "failed",
        started_at_utc=started,
        completed_at_utc=completed,
        duration_ms=elapsed_ms,
        summary=(
            f"Plan {plan['plan_id']} ({len(actions)} actions, model={model_used or 'deterministic-fallback'}, "
            f"fallback={fallback_triggered})."
        ),
        error_message=None if resolution_ok else "Groq unavailable; deterministic backup plan generated.",
    )

    execution_status = _derive_execution_status(statuses, resolution_ok)
    return {
        "recovery_plan": plan,
        "agent_statuses": statuses,
        "errors": errors,
        "data_sources": data_sources,
        "execution_status": execution_status,
        "updated_at_utc": completed,
        "completed_at_utc": completed,
    }

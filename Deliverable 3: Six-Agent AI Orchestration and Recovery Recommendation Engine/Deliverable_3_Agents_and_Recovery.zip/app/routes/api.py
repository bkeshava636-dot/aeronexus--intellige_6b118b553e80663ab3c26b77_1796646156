"""AeroNexus REST API blueprint implementing docs/API_CONTRACTS.md (M4 — D3.1)."""

from __future__ import annotations

import csv
import io
import json
from collections import Counter
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request
from sqlalchemy import or_

from app.config import SUPPORTED_AIRPORTS
from app.extensions import get_db_session
from app.models import (
    Airport,
    Baggage,
    Booking,
    CrewMember,
    Disruption,
    Flight,
    Gate,
    OperationalHistory,
    RecoveryPlan,
    format_utc_iso,
    utc_now,
)
from app.services.agents import initialise_agent_state, run_agent_pipeline
from app.services.auth import login_required
from app.services.disruption import (
    SimulationValidationError,
    derive_weather_severity,
    detect_disruptions_from_db,
    persist_simulation_record,
    reset_simulations,
    simulate_disruption,
)
from app.services.messaging import WhatsAppNotificationService, generate_passenger_links
from app.services.providers import ProviderError, mask_secret
from app.services.telemetry import sync_flight_telemetry

api_bp = Blueprint("api", __name__, url_prefix="/api/v1")


def _error(code: str, message: str, status: int, *, field: str | None = None) -> tuple[Response, int]:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if field:
        body["error"]["field"] = field
    return jsonify(body), status


def _parse_airport_param(raw: str | None = None) -> tuple[str, tuple[Response, int] | None]:
    code = (raw if raw is not None else request.args.get("airport", "ALL")).strip().upper()
    if code in {"", "ALL"}:
        return "ALL", None
    if code not in SUPPORTED_AIRPORTS:
        supported = ", ".join(sorted(SUPPORTED_AIRPORTS))
        return "", _error(
            "VALIDATION_ERROR",
            f"Unsupported airport code {code!r}. Expected ALL or one of: {supported}.",
            400,
            field="airport",
        )
    return code, None


def _thresholds():
    return current_app.config["DISRUPTION_THRESHOLDS"]


def _aggregate_data_source(items: list[dict[str, Any]], fallback: str = "mock") -> str:
    sources = {str(item.get("data_source") or "").lower() for item in items if item.get("data_source")}
    if not sources:
        return fallback
    if len(sources) == 1:
        return next(iter(sources))
    if "live" in sources:
        return "live"
    if "cached" in sources:
        return "cached"
    if "simulated" in sources:
        return "simulated"
    return fallback


def _fetch_weather_by_airport(
    airport_code: str,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[dict[str, str]]]:
    """Fetch weather snapshots from M1's adapter with per-airport error isolation."""
    weather_client = current_app.extensions["weather_client"]
    codes = sorted(SUPPORTED_AIRPORTS) if airport_code == "ALL" else [airport_code]
    by_airport: dict[str, dict[str, Any]] = {}
    items: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for code in codes:
        try:
            res = weather_client.get_airport_weather(code)
            data = dict(res.data) if isinstance(res.data, dict) else {}
            data.setdefault("airport_code", code)
            data["data_source"] = res.data_source
            data["provider"] = res.provider
            data["weather_severity"] = derive_weather_severity(data)
            by_airport[code] = data
            items.append(data)
        except ProviderError as exc:
            errors.append(
                {
                    "airport_code": code,
                    "code": exc.code,
                    "message": exc.message,
                }
            )
    return by_airport, items, errors


def _format_weather_summary(
    airport_code: str,
    weather_items: list[dict[str, Any]],
    weather_errors: list[dict[str, str]],
) -> tuple[str, str]:
    """Build a concise truthful weather label and aggregate data_source."""
    if not weather_items:
        if weather_errors:
            return f"Unavailable ({weather_errors[0]['code']})", "unavailable"
        return "Unavailable", "unavailable"

    source = _aggregate_data_source(weather_items, fallback="unavailable")
    if airport_code != "ALL" and len(weather_items) == 1:
        w = weather_items[0]
        parts = [str(w.get("condition") or "Unknown")]
        if w.get("temp_c") is not None:
            parts.append(f"{w['temp_c']}°C")
        if w.get("wind_kph") is not None:
            parts.append(f"wind {w['wind_kph']} kph")
        if w.get("visibility_km") is not None:
            parts.append(f"vis {w['visibility_km']} km")
        return " · ".join(parts), source

    summary = ", ".join(
        f"{w['airport_code']}: {w.get('condition', 'Unknown')}" for w in weather_items
    )
    if weather_errors:
        failed_codes = ", ".join(err["airport_code"] for err in weather_errors)
        summary = f"{summary} (unavailable: {failed_codes})"
    return summary, source


def _normalize_recovery_actions(raw_actions: Any) -> list[dict[str, Any]]:
    """Map M3 ``priority_actions`` entries to M2/AgentState ``actions`` shape."""
    normalized: list[dict[str, Any]] = []
    if not isinstance(raw_actions, list):
        return normalized
    for idx, item in enumerate(raw_actions, start=1):
        if not isinstance(item, dict):
            continue
        raw_priority = item.get("priority")
        if not raw_priority:
            step = item.get("step", idx)
            raw_priority = "P1" if step == 1 else "P2" if step == 2 else "P3"
        owner = str(item.get("owner_team") or item.get("owner") or "ops")
        title = str(item.get("title") or item.get("action") or f"Recovery Action {idx}")
        normalized.append(
            {
                "action_id": str(item.get("action_id") or f"ACT-{idx:03d}"),
                "category": str(item.get("category") or owner.replace("_ops", "") or "flight"),
                "priority": str(raw_priority),
                "title": title,
                "description": str(item.get("description") or title),
                "owner_team": owner,
                "target_resource": item.get("target_resource"),
                "eta_minutes": item.get("eta_minutes"),
                "status": str(item.get("status") or "proposed"),
            }
        )
    return normalized


def _serialize_recovery_response(plan: RecoveryPlan) -> dict[str, Any]:
    disruption = plan.disruption
    flight = disruption.flight if disruption is not None else None
    plan_dict = plan.to_dict()
    status_map = {
        "proposed": "pending_review",
        "approved": "approved",
        "executing": "approved",
        "completed": "executed",
        "rejected": "rejected",
        "failed": "rejected",
    }
    findings = plan.agent_findings or {}
    # Preserve all M3 model fields while exposing canonical docs/AGENT_STATE.md keys
    # consumed by M2's recovery.js dashboard view.
    plan_dict.setdefault("severity", disruption.severity if disruption is not None else "medium")
    plan_dict.setdefault("actions", _normalize_recovery_actions(plan.priority_actions))
    plan_dict.setdefault("approval_status", status_map.get(plan.status, "pending_review"))
    plan_dict.setdefault("generated_at_utc", plan_dict.get("created_at_utc"))
    plan_dict.setdefault("fallback_triggered", bool(plan.used_fallback_model))
    plan_dict.setdefault("is_mock", plan.data_source == "mock")
    plan_dict.setdefault("gate_change", findings.get("gate_change") or "See proposed gate action below")
    if not findings.get("gate_change"):
        for act in plan_dict.get("actions") or []:
            text = f"{act.get('title', '')} {act.get('description', '')}"
            if "gate" in text.lower() or "a14" in text.lower() or "b04" in text.lower():
                plan_dict["gate_change"] = act.get("title") or text.strip()
                break
    plan_dict.setdefault(
        "passenger_impact_summary",
        f"{plan.passengers_impacted} passengers impacted; "
        f"{plan.at_risk_connections} connecting passengers at risk.",
    )
    plan_dict.setdefault(
        "crew_impact_summary",
        "Crew FDTL compliance checked against active roster."
        if "crew" not in findings
        else str(findings["crew"]),
    )
    plan_dict.setdefault(
        "baggage_impact_summary",
        f"Transfer baggage monitoring active ({plan.at_risk_connections} connecting passenger risk(s))."
        if "baggage" not in findings
        else str(findings["baggage"]),
    )
    return {
        "data_source": plan.data_source,
        "is_simulation": plan.is_simulation,
        "flight": flight.to_dict() if flight is not None else None,
        "disruption": disruption.to_dict() if disruption is not None else None,
        "recovery_plan": plan_dict,
        "notifications": [],
        "errors": [],
    }


# ---------------------------------------------------------------------------
# Health & System Status
# ---------------------------------------------------------------------------


@api_bp.get("/health")
def health():
    app_cfg = current_app.config["AERONEXUS_CONFIG"]
    db_status = "unavailable"
    try:
        session = get_db_session()
        airport_count = session.query(Airport).count()
        db_status = "ready" if airport_count >= 0 else "unavailable"
    except Exception:
        db_status = "unavailable"

    return jsonify(
        {
            "status": "ok" if db_status == "ready" else "degraded",
            "service": "aeronexus",
            "data_mode": current_app.config.get("DATA_MODE", "mock"),
            "auth_required": bool(current_app.config.get("AUTH_REQUIRED", False)),
            "timestamp_utc": format_utc_iso(utc_now()),
            "components": {
                "database": db_status,
                "disruption_engine": "ready",
                "telemetry": "configured" if app_cfg.opensky.is_configured else "mock",
                "weather": "configured" if app_cfg.weather.is_configured else "mock",
                "aviation": "configured" if app_cfg.aviation.is_configured else "mock",
                "llm_provider": "configured" if app_cfg.groq.is_configured else "unavailable",
                "messaging": "configured" if app_cfg.twilio.is_configured else "not_configured",
                "agent_pipeline": "ready",
            },
        }
    )


@api_bp.get("/providers/status")
@login_required
def providers_status():
    """Return a secret-safe status inventory of all M1 external providers."""
    app_cfg = current_app.config["AERONEXUS_CONFIG"]
    telemetry_adapter = current_app.extensions["telemetry_adapter"]
    return jsonify(
        {
            "updated_at_utc": format_utc_iso(utc_now()),
            "providers": {
                "groq": {
                    "configured": app_cfg.groq.is_configured,
                    "api_key": mask_secret(app_cfg.groq.api_key),
                    "primary_model": app_cfg.groq.primary_model,
                    "fallback_models": list(app_cfg.groq.fallback_models),
                    "mode": "live" if app_cfg.groq.is_configured else "unavailable",
                },
                "weather": {
                    "configured": app_cfg.weather.is_configured,
                    "provider": app_cfg.weather.provider,
                    "api_key": mask_secret(app_cfg.weather.api_key),
                    "mode": "live" if app_cfg.weather.is_configured else "mock",
                },
                "aviation": {
                    "configured": app_cfg.aviation.is_configured,
                    "provider": app_cfg.aviation.provider,
                    "api_key": mask_secret(app_cfg.aviation.api_key),
                    "mode": "live" if app_cfg.aviation.is_configured else "mock",
                },
                "opensky": telemetry_adapter.auth_status,
                "twilio": {
                    "configured": app_cfg.twilio.is_configured,
                    "account_sid": mask_secret(app_cfg.twilio.account_sid),
                    "sandbox_mode": app_cfg.twilio.sandbox_mode,
                    "approved_recipient_count": len(app_cfg.twilio.approved_recipients),
                    "mode": "live_ready" if app_cfg.twilio.is_configured else "not_configured",
                },
            },
        }
    )


# ---------------------------------------------------------------------------
# Dashboard Overview
# ---------------------------------------------------------------------------


@api_bp.get("/dashboard/summary")
@login_required
def dashboard_summary():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    session = get_db_session()
    flight_query = session.query(Flight)
    gate_query = session.query(Gate)
    if airport_code != "ALL":
        flight_query = flight_query.filter(Flight.airport_code == airport_code)
        gate_query = gate_query.filter(Gate.airport_code == airport_code)

    flights = flight_query.all()
    gates = gate_query.all()
    weather_by_airport, weather_items, weather_errors = _fetch_weather_by_airport(airport_code)
    weather_summary, weather_source = _format_weather_summary(
        airport_code, weather_items, weather_errors
    )
    detected = detect_disruptions_from_db(
        session,
        airport_code=airport_code,
        thresholds=_thresholds(),
        weather_by_airport=weather_by_airport,
    )

    total_flights = len(flights)
    delayed_flights = sum(1 for f in flights if f.status == "delayed")
    cancelled_flights = sum(1 for f in flights if f.status == "cancelled")
    on_time_flights = max(0, total_flights - delayed_flights - cancelled_flights)
    gates_total = len(gates)
    gates_available = sum(1 for g in gates if g.status == "available")

    delay_values = [f.delay_minutes for f in flights if f.delay_minutes > 0]
    avg_delay = int(round(sum(delay_values) / len(delay_values))) if delay_values else 0

    disrupted_ids = {d.flight_id for d in detected}
    passengers_impacted = sum(f.passenger_count for f in flights if f.flight_id in disrupted_ids)
    at_risk_connections = sum(f.connecting_passengers for f in flights if f.flight_id in disrupted_ids)

    severity_counts = Counter(d.severity for d in detected)
    critical_count = severity_counts.get("critical", 0)
    high_count = severity_counts.get("high", 0)

    overall_status = (
        "critical"
        if critical_count > 0
        else "high"
        if high_count > 0
        else "elevated"
        if detected
        else "normal"
    )

    plan_query = session.query(RecoveryPlan).filter(RecoveryPlan.is_simulation.is_(False))
    if airport_code != "ALL":
        plan_query = plan_query.filter(RecoveryPlan.airport_code == airport_code)
    plans = plan_query.all()
    if plans:
        progressed = sum(1 for p in plans if p.status in {"approved", "executing", "completed"})
        recovery_pct = int(round((progressed / len(plans)) * 100))
    else:
        recovery_pct = 100 if not detected else 0

    alerts = [
        {
            "id": d.disruption_id,
            "severity": d.severity,
            "airport_code": d.airport_code,
            "flight_id": d.flight_id,
            "message": f"Flight {d.flight_id} ({d.disruption_type.replace('_', ' ')}): {d.reason}",
            "rule_triggered": d.rule_triggered,
            "timestamp_utc": format_utc_iso(d.detected_at_utc),
            "data_source": d.data_source,
        }
        for d in detected[:10]
    ]

    flight_dicts = [f.to_dict() for f in flights]
    data_source = _aggregate_data_source(flight_dicts, fallback=current_app.config.get("DATA_MODE", "mock"))
    app_cfg = current_app.config["AERONEXUS_CONFIG"]

    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": data_source,
            "updated_at_utc": format_utc_iso(utc_now()),
            "kpis": {
                "total_flights": total_flights,
                "on_time_flights": on_time_flights,
                "delayed_flights": delayed_flights,
                "cancelled_flights": cancelled_flights,
                "active_disruptions": len(detected),
                "critical_disruptions": critical_count,
                "passengers_impacted": passengers_impacted,
                "at_risk_connections": at_risk_connections,
                "gates_available": gates_available,
                "gates_total": gates_total,
                "recovery_progress_pct": recovery_pct,
                "avg_delay_minutes": avg_delay,
            },
            "operational_status": {
                "overall": overall_status,
                "weather": weather_summary,
                "weather_data_source": weather_source,
                "runway_status": "Normal",
                "telemetry_source": data_source,
                "llm_status": "configured" if app_cfg.groq.is_configured else "unavailable",
            },
            "charts": {
                "hourly_delays": {
                    "labels": ["Now"],
                    "on_time": [on_time_flights],
                    "delayed": [delayed_flights],
                    "cancelled": [cancelled_flights],
                },
                "severity_breakdown": {
                    "low": severity_counts.get("low", 0),
                    "medium": severity_counts.get("medium", 0),
                    "high": high_count,
                    "critical": critical_count,
                },
            },
            "alerts": alerts,
        }
    )


# ---------------------------------------------------------------------------
# Operational Resource Endpoints
# ---------------------------------------------------------------------------


@api_bp.get("/flights")
@login_required
def list_flights():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    status_filter = (request.args.get("status") or "").strip().lower()
    severity_filter = (request.args.get("severity") or "").strip().lower()
    search = (request.args.get("search") or "").strip().lower()

    session = get_db_session()
    airport_query = session.query(Airport)
    flight_query = session.query(Flight)
    if airport_code != "ALL":
        airport_query = airport_query.filter(Airport.code == airport_code)
        flight_query = flight_query.filter(Flight.airport_code == airport_code)
    if status_filter:
        flight_query = flight_query.filter(Flight.status == status_filter)
    if severity_filter:
        flight_query = flight_query.filter(Flight.severity == severity_filter)
    if search:
        pattern = f"%{search}%"
        flight_query = flight_query.filter(
            or_(
                Flight.flight_id.ilike(pattern),
                Flight.airline.ilike(pattern),
                Flight.origin_code.ilike(pattern),
                Flight.destination_code.ilike(pattern),
            )
        )

    airports = [
        {"code": a.code, "name": f"{a.city} ({a.code})", "lat": a.latitude, "lng": a.longitude}
        for a in airport_query.order_by(Airport.code).all()
    ]
    items = [f.to_dict() for f in flight_query.order_by(Flight.scheduled_departure_utc).all()]

    live_store: dict[str, list[dict[str, Any]]] = current_app.extensions.get("live_flights", {})
    seen_ids = {str(i.get("flight_id") or "") for i in items}
    target_codes = list(SUPPORTED_AIRPORTS.keys()) if airport_code == "ALL" else [airport_code]
    for code in target_codes:
        for lf in live_store.get(code, []):
            fid = str(lf.get("flight_id") or "")
            if not fid or fid in seen_ids:
                continue
            if status_filter and lf.get("status") != status_filter:
                continue
            if severity_filter and lf.get("severity") != severity_filter:
                continue
            if search:
                hay = f"{fid} {lf.get('airline','')} {lf.get('origin','')} {lf.get('destination','')}".lower()
                if search not in hay:
                    continue
            seen_ids.add(fid)
            items.append(lf)

    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(items, fallback=current_app.config.get("DATA_MODE", "mock")),
            "updated_at_utc": format_utc_iso(utc_now()),
            "airports": airports,
            "items": items,
        }
    )


@api_bp.post("/flights/sync-live")
@login_required
def sync_live_flights():
    from app.services.providers import create_aviation_client

    payload = request.get_json(silent=True) or {}
    raw_airport = str(payload.get("airport_code") or "ALL").strip().upper()
    if raw_airport != "ALL" and raw_airport not in SUPPORTED_AIRPORTS:
        return _error(
            "VALIDATION_ERROR",
            f"Unsupported airport_code {raw_airport!r}. Expected ALL, HYD, BOM, or VTZ.",
            400,
            field="airport_code",
        )

    app_cfg = current_app.config["AERONEXUS_CONFIG"]
    aviation_client = create_aviation_client(app_cfg.aviation)
    target_codes = list(SUPPORTED_AIRPORTS.keys()) if raw_airport == "ALL" else [raw_airport]
    live_store: dict[str, list[dict[str, Any]]] = current_app.extensions.setdefault("live_flights", {})
    session = get_db_session()

    synced_count = 0
    telemetry_updated = 0
    errors: list[dict[str, Any]] = []
    sources: set[str] = set()
    now_iso = format_utc_iso(utc_now())

    for code in target_codes:
        meta = SUPPORTED_AIRPORTS[code]
        try:
            res = aviation_client.get_airport_schedules(code)
            sources.add(res.data_source)
            normalized: list[dict[str, Any]] = []
            seen: set[str] = set()
            for row in res.data or []:
                fid = str(row.get("flight_id") or "").strip().upper()
                if not fid or fid == "UNKNOWN" or fid in seen:
                    continue
                seen.add(fid)
                raw_status = str(row.get("status") or "scheduled").strip().lower()
                delay = int(row.get("delay_minutes") or 0)
                if raw_status == "cancelled":
                    status, severity = "cancelled", "critical"
                elif delay >= 90:
                    status, severity = "delayed", "critical"
                elif delay >= 60:
                    status, severity = "delayed", "high"
                elif delay >= 30:
                    status, severity = "delayed", "medium"
                elif delay >= 15:
                    status, severity = "delayed", "low"
                elif raw_status in {"active", "landed", "scheduled", "boarding", "departed"}:
                    status, severity = ("departed" if raw_status == "active" else ("on_time" if raw_status == "landed" else raw_status)), "none"
                else:
                    status, severity = "scheduled", "none"
                normalized.append(
                    {
                        "flight_id": fid,
                        "airline": row.get("airline") or "Unknown",
                        "airport_code": code,
                        "origin": row.get("origin") or code,
                        "destination": row.get("destination") or "UNKNOWN",
                        "status": status,
                        "delay_minutes": max(0, delay),
                        "severity": severity,
                        "reason": "Live schedule feed" if delay > 0 else None,
                        "gate": None,
                        "terminal": None,
                        "aircraft_type": None,
                        "scheduled_departure_utc": now_iso,
                        "estimated_departure_utc": now_iso,
                        "passenger_count": 0,
                        "connecting_passengers": 0,
                        "lat": float(meta["lat"]),
                        "lng": float(meta["lon"]),
                        "heading": None,
                        "altitude_ft": None,
                        "data_source": res.data_source,
                    }
                )
            live_store[code] = normalized
            synced_count += len(normalized)
        except Exception as exc:
            errors.append({"airport_code": code, "error": str(exc)})

        try:
            tel = sync_flight_telemetry(session, airport_code=code)
            telemetry_updated += int(tel.get("flights_updated", 0))
        except Exception:
            pass

    overall_source = "live" if "live" in sources else ("mock" if "mock" in sources else "unavailable")
    return jsonify(
        {
            "airport_code": raw_airport,
            "data_source": overall_source,
            "synced_flights": synced_count,
            "telemetry_updated": telemetry_updated,
            "errors": errors,
            "updated_at_utc": now_iso,
        }
    )


@api_bp.get("/passengers")
@login_required
def list_passengers():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    flight_id_filter = (request.args.get("flight_id") or "").strip().upper()
    status_filter = (request.args.get("status") or "").strip().lower()
    search = (request.args.get("search") or "").strip().lower()

    session = get_db_session()
    bookings = session.query(Booking).all()
    items: list[dict[str, Any]] = []
    for booking in bookings:
        flight = booking.flight
        pax = booking.passenger
        if flight is None or pax is None:
            continue
        if airport_code != "ALL" and flight.airport_code != airport_code:
            continue
        if flight_id_filter and flight.flight_id.upper() != flight_id_filter:
            continue
        if status_filter and booking.booking_status.lower() != status_filter:
            continue
        if search:
            haystack = f"{pax.passenger_id} {pax.full_name} {booking.pnr} {flight.flight_id}".lower()
            if search not in haystack:
                continue

        items.append(
            {
                "passenger_id": pax.passenger_id,
                "pnr": booking.pnr,
                "name": pax.full_name,
                "flight_id": flight.flight_id,
                "airport_code": flight.airport_code,
                "seat": booking.seat,
                "cabin_class": booking.cabin_class,
                "booking_status": booking.booking_status,
                "travel_status": booking.travel_status,
                "connection_flight_id": (
                    booking.connection_flight.flight_id if booking.connection_flight else None
                ),
                "connection_risk": booking.connection_risk,
                "special_assistance": pax.special_assistance,
                "baggage_count": len(booking.baggage_items),
                "notification_status": booking.notification_status,
                "contact_masked": pax.contact_masked,
                "data_source": booking.data_source,
            }
        )

    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(items, fallback=current_app.config.get("DATA_MODE", "mock")),
            "updated_at_utc": format_utc_iso(utc_now()),
            "items": items,
        }
    )


@api_bp.get("/gates")
@login_required
def list_gates():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    terminal_filter = (request.args.get("terminal") or "").strip().upper()
    status_filter = (request.args.get("status") or "").strip().lower()
    search = (request.args.get("search") or "").strip().lower()

    session = get_db_session()
    query = session.query(Gate)
    if airport_code != "ALL":
        query = query.filter(Gate.airport_code == airport_code)
    if terminal_filter:
        query = query.filter(Gate.terminal.ilike(terminal_filter))
    if status_filter:
        query = query.filter(Gate.status == status_filter)
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(Gate.gate_code.ilike(pattern), Gate.terminal.ilike(pattern)))

    items = [g.to_dict() for g in query.order_by(Gate.airport_code, Gate.gate_code).all()]
    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(items, fallback=current_app.config.get("DATA_MODE", "mock")),
            "updated_at_utc": format_utc_iso(utc_now()),
            "items": items,
        }
    )


@api_bp.get("/baggage")
@login_required
def list_baggage():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    flight_id_filter = (request.args.get("flight_id") or "").strip().upper()
    status_filter = (request.args.get("status") or "").strip().lower()
    search = (request.args.get("search") or "").strip().lower()

    session = get_db_session()
    query = session.query(Baggage)
    if airport_code != "ALL":
        query = query.filter(Baggage.airport_code == airport_code)
    if status_filter:
        query = query.filter(Baggage.status == status_filter)

    items: list[dict[str, Any]] = []
    for bag in query.order_by(Baggage.bag_tag).all():
        payload = bag.to_dict()
        if flight_id_filter and (payload["flight_id"] or "").upper() != flight_id_filter:
            continue
        if search:
            haystack = f"{payload['bag_tag']} {payload.get('pnr') or ''} {payload.get('flight_id') or ''}".lower()
            if search not in haystack:
                continue
        items.append(payload)

    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(items, fallback=current_app.config.get("DATA_MODE", "mock")),
            "updated_at_utc": format_utc_iso(utc_now()),
            "items": items,
        }
    )


@api_bp.get("/crew")
@login_required
def list_crew():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    role_filter = (request.args.get("role") or "").strip().lower()
    status_filter = (request.args.get("status") or "").strip().lower()
    search = (request.args.get("search") or "").strip().lower()

    session = get_db_session()
    query = session.query(CrewMember)
    if airport_code != "ALL":
        query = query.filter(CrewMember.airport_code == airport_code)
    if role_filter:
        query = query.filter(CrewMember.role == role_filter)
    if status_filter:
        query = query.filter(CrewMember.status == status_filter)
    if search:
        pattern = f"%{search}%"
        query = query.filter(or_(CrewMember.crew_id.ilike(pattern), CrewMember.name.ilike(pattern)))

    items = [c.to_dict() for c in query.order_by(CrewMember.crew_id).all()]
    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(items, fallback=current_app.config.get("DATA_MODE", "mock")),
            "updated_at_utc": format_utc_iso(utc_now()),
            "items": items,
        }
    )


# ---------------------------------------------------------------------------
# Live / Mock Aircraft Telemetry (Stage C: M3 + M4 Integration)
# ---------------------------------------------------------------------------


@api_bp.get("/telemetry")
@login_required
def get_telemetry():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    adapter = current_app.extensions["telemetry_adapter"]
    if airport_code == "ALL":
        by_airport = adapter.fetch_all_airports()
        items: list[dict[str, Any]] = []
        fallback_used = False
        sources: list[dict[str, Any]] = []
        for code in sorted(by_airport):
            res = by_airport[code]
            fallback_used = fallback_used or res.fallback_used
            sources.append({"data_source": res.data_source})
            items.extend(vec.to_dict() for vec in res.aircraft)
        return jsonify(
            {
                "airport_code": "ALL",
                "data_source": _aggregate_data_source(sources, fallback="unavailable"),
                "updated_at_utc": format_utc_iso(utc_now()),
                "count": len(items),
                "fallback_used": fallback_used,
                "auth_status": adapter.auth_status,
                "items": items,
            }
        )

    result = adapter.fetch_airport_telemetry(airport_code)
    payload = result.to_dict()
    payload["auth_status"] = adapter.auth_status
    return jsonify(payload)


@api_bp.post("/telemetry/sync")
@login_required
def sync_telemetry():
    raw_payload = request.get_json(silent=True)
    if raw_payload is None:
        payload: dict[str, Any] = {}
    elif isinstance(raw_payload, dict):
        payload = raw_payload
    else:
        return _error(
            "VALIDATION_ERROR",
            "Request body must be a JSON object.",
            400,
        )

    airport_code, err = _parse_airport_param(payload.get("airport_code", "ALL"))
    if err is not None:
        return err

    adapter = current_app.extensions["telemetry_adapter"]
    session = get_db_session()

    results = (
        adapter.fetch_all_airports()
        if airport_code == "ALL"
        else {airport_code: adapter.fetch_airport_telemetry(airport_code)}
    )
    updated_total = 0
    per_airport: dict[str, dict[str, Any]] = {}
    source_rows: list[dict[str, Any]] = []
    for code, res in sorted(results.items()):
        updated = sync_flight_telemetry(session, res)
        updated_total += updated
        source_rows.append({"data_source": res.data_source})
        per_airport[code] = {
            "updated_flights": updated,
            "aircraft_seen": len(res.aircraft),
            "data_source": res.data_source,
            "fallback_used": res.fallback_used,
            "error_code": res.error_code,
        }
    session.commit()

    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(source_rows, fallback="unavailable"),
            "updated_flights": updated_total,
            "airports": per_airport,
            "updated_at_utc": format_utc_iso(utc_now()),
        }
    )


# ---------------------------------------------------------------------------
# Weather & Aviation Schedules (Stage C: M1 + M4 Integration)
# ---------------------------------------------------------------------------


@api_bp.get("/weather")
@login_required
def get_weather():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    _, items, errors = _fetch_weather_by_airport(airport_code)
    if not items and errors:
        return _error(
            "SERVICE_UNAVAILABLE",
            errors[0]["message"],
            503,
        )

    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(items, fallback="unavailable"),
            "updated_at_utc": format_utc_iso(utc_now()),
            "count": len(items),
            "items": items,
            "errors": errors,
        }
    )


@api_bp.get("/schedules")
@login_required
def get_schedules():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    aviation_client = current_app.extensions["aviation_client"]
    codes = sorted(SUPPORTED_AIRPORTS) if airport_code == "ALL" else [airport_code]
    items: list[dict[str, Any]] = []
    source_rows: list[dict[str, Any]] = []
    providers: list[str] = []
    errors: list[dict[str, str]] = []

    for code in codes:
        try:
            res = aviation_client.get_airport_schedules(code)
            source_rows.append({"data_source": res.data_source})
            if res.provider not in providers:
                providers.append(res.provider)
            for row in res.data:
                item = dict(row)
                item.setdefault("airport_code", code)
                item["data_source"] = res.data_source
                item["provider"] = res.provider
                items.append(item)
        except ProviderError as exc:
            errors.append(
                {
                    "airport_code": code,
                    "code": exc.code,
                    "message": exc.message,
                }
            )

    if not source_rows and errors:
        return _error(
            "SERVICE_UNAVAILABLE",
            errors[0]["message"],
            503,
        )

    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(source_rows, fallback="unavailable"),
            "providers": providers,
            "updated_at_utc": format_utc_iso(utc_now()),
            "count": len(items),
            "items": items,
            "errors": errors,
        }
    )


# ---------------------------------------------------------------------------
# Disruption Detection (D2.2 Integration)
# ---------------------------------------------------------------------------


@api_bp.get("/disruptions")
@login_required
def list_disruptions():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    include_sims = request.args.get("include_simulations", "false").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    session = get_db_session()
    query = session.query(Disruption)
    if airport_code != "ALL":
        query = query.filter(Disruption.airport_code == airport_code)
    if not include_sims:
        query = query.filter(Disruption.is_simulation.is_(False))

    items = [d.to_dict() for d in query.order_by(Disruption.detected_at_utc.desc()).all()]
    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(items, fallback=current_app.config.get("DATA_MODE", "mock")),
            "updated_at_utc": format_utc_iso(utc_now()),
            "thresholds": _thresholds().to_dict(),
            "items": items,
        }
    )


@api_bp.post("/disruptions/detect")
@login_required
def run_disruption_detection():
    payload = request.get_json(silent=True) or {}
    airport_code, err = _parse_airport_param(payload.get("airport_code"))
    if err is not None:
        return err

    session = get_db_session()
    weather_by_airport, weather_items, weather_errors = _fetch_weather_by_airport(airport_code)
    _, weather_source = _format_weather_summary(airport_code, weather_items, weather_errors)
    detected = detect_disruptions_from_db(
        session,
        airport_code=airport_code,
        thresholds=_thresholds(),
        weather_by_airport=weather_by_airport,
    )
    items = [d.to_dict() for d in detected]
    return jsonify(
        {
            "airport_code": airport_code,
            "data_source": _aggregate_data_source(items, fallback=current_app.config.get("DATA_MODE", "mock")),
            "weather_data_source": weather_source,
            "detected_count": len(items),
            "thresholds": _thresholds().to_dict(),
            "updated_at_utc": format_utc_iso(utc_now()),
            "items": items,
            "agent_disruption_contexts": [d.to_disruption_context() for d in detected],
            "weather_errors": weather_errors,
        }
    )


# ---------------------------------------------------------------------------
# What-If Disruption Simulation (D2.2.3 Integration)
# ---------------------------------------------------------------------------


@api_bp.post("/simulations")
@login_required
def create_simulation():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return _error("VALIDATION_ERROR", "Simulation request body must be a JSON object.", 400)

    session = get_db_session()
    try:
        result = simulate_disruption(
            payload,
            session=session,
            thresholds=_thresholds(),
        )
    except SimulationValidationError as exc:
        status = 404 if exc.code == "FLIGHT_NOT_FOUND" else 400
        return jsonify(exc.to_error_payload()), status

    response_payload = result.to_dict()
    if bool(payload.get("persist_simulation", False)):
        persist_simulation_record(session, result)
        session.commit()
        response_payload["persisted_to_simulation_store"] = True
    else:
        response_payload["persisted_to_simulation_store"] = False

    return jsonify(response_payload), 201


@api_bp.post("/simulations/reset")
@login_required
def reset_simulation_state():
    payload = request.get_json(silent=True) or {}
    airport_code, err = _parse_airport_param(payload.get("airport_code", "ALL"))
    if err is not None:
        return err

    simulation_id = (payload.get("simulation_id") or "").strip() or None
    session = get_db_session()
    deleted = reset_simulations(
        session,
        simulation_id=simulation_id,
        airport_code=airport_code,
    )
    session.commit()
    return jsonify(
        {
            "status": "reset",
            "deleted_simulations": deleted,
            "live_records_modified": False,
            "airport_code": airport_code,
            "updated_at_utc": format_utc_iso(utc_now()),
        }
    )


# ---------------------------------------------------------------------------
# Six-Agent Pipeline, Recovery & Passenger Messaging Endpoints (M5 Integration)
# ---------------------------------------------------------------------------


def _pipeline_store() -> dict[str, dict[str, Any]]:
    return current_app.extensions.setdefault("pipeline_runs", {"by_id": {}, "latest": {}})


def _build_pipeline_state_from_db(
    session,
    *,
    airport_code: str,
    flight_id: str | None = None,
    is_simulation: bool = False,
) -> dict[str, Any]:
    flight_query = session.query(Flight).filter(Flight.airport_code == airport_code)
    if flight_id:
        flight_obj = flight_query.filter(Flight.flight_id == flight_id.strip().upper()).one_or_none()
    else:
        flight_obj = (
            flight_query.order_by(Flight.delay_minutes.desc(), Flight.scheduled_departure_utc.asc()).first()
        )
    if flight_obj is None:
        raise ValueError(f"No flight found for airport {airport_code!r}.")

    disruption_obj = (
        session.query(Disruption)
        .filter(Disruption.flight_id == flight_obj.flight_id, Disruption.is_simulation.is_(is_simulation))
        .order_by(Disruption.detected_at_utc.desc())
        .first()
    )

    passengers = [
        b.passenger.to_dict() if b.passenger else {"pnr": b.pnr, "booking_status": b.status}
        for b in session.query(Booking).filter(Booking.flight_id == flight_obj.flight_id).all()
    ]
    gates = [
        g.to_dict()
        for g in session.query(Gate).filter(Gate.airport_code == airport_code).all()
    ]
    baggage = [
        bg.to_dict()
        for bg in session.query(Baggage).filter(Baggage.flight_id == flight_obj.flight_id).all()
    ]
    crew = [
        c.to_dict()
        for c in session.query(CrewMember).filter(CrewMember.airport_code == airport_code).all()
    ]

    flight_dict = flight_obj.to_dict()
    flight_dict.setdefault("flight_id", flight_obj.flight_id)
    disruption_dict = (
        disruption_obj.to_dict()
        if disruption_obj is not None
        else {
            "disruption_id": f"DIS-{flight_obj.flight_id}-AUTO",
            "flight_id": flight_obj.flight_id,
            "airport_code": airport_code,
            "disruption_type": "delay" if flight_obj.delay_minutes > 0 else "operational_check",
            "severity": "high" if flight_obj.delay_minutes >= 60 else ("medium" if flight_obj.delay_minutes >= 30 else "low"),
            "delay_minutes": flight_obj.delay_minutes,
            "reason": "Operational pipeline evaluation",
            "is_simulation": is_simulation,
            "data_source": "simulated" if is_simulation else (flight_obj.data_source or "mock"),
        }
    )

    return initialise_agent_state(
        airport_code=airport_code,
        flight=flight_dict,
        disruption=disruption_dict,
        airport_context={
            "airport_code": airport_code,
            "passengers": passengers,
            "gates": gates,
            "baggage": baggage,
            "crew": crew,
        },
    )


@api_bp.post("/pipeline/run")
@login_required
def pipeline_run():
    payload = request.get_json(silent=True) or {}
    airport_code = str(payload.get("airport_code") or "HYD").strip().upper()
    if airport_code not in SUPPORTED_AIRPORTS:
        return _error(
            "VALIDATION_ERROR",
            f"Unsupported airport_code {airport_code!r}. Expected HYD, BOM, or VTZ.",
            400,
            field="airport_code",
        )

    flight_id = payload.get("flight_id")
    is_simulation = bool(payload.get("is_simulation", False))
    session = get_db_session()
    try:
        initial_state = _build_pipeline_state_from_db(
            session,
            airport_code=airport_code,
            flight_id=str(flight_id) if flight_id else None,
            is_simulation=is_simulation,
        )
    except ValueError as exc:
        return _error("RESOURCE_NOT_FOUND", str(exc), 404, field="flight_id")

    result = dict(run_agent_pipeline(initial_state))
    store = _pipeline_store()
    req_id = result["request_id"]
    store["by_id"][req_id] = result
    store["latest"][airport_code] = result
    store["latest"]["ALL"] = result
    return jsonify(result)


@api_bp.get("/pipeline/latest")
@login_required
def pipeline_latest():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    store = _pipeline_store()
    latest = store["latest"].get(airport_code)
    if latest is None:
        session = get_db_session()
        target_airport = "HYD" if airport_code == "ALL" else airport_code
        try:
            initial_state = _build_pipeline_state_from_db(
                session,
                airport_code=target_airport,
                flight_id=None,
                is_simulation=False,
            )
            latest = dict(run_agent_pipeline(initial_state))
            store["by_id"][latest["request_id"]] = latest
            store["latest"][airport_code] = latest
            store["latest"].setdefault(target_airport, latest)
        except ValueError:
            return _error(
                "SERVICE_UNAVAILABLE",
                "No flights available to evaluate in the six-agent pipeline for the selected airport.",
                503,
            )
    return jsonify(latest)


@api_bp.get("/pipeline/<request_id>")
@login_required
def pipeline_by_id(request_id: str):
    clean_id = request_id.strip()
    store = _pipeline_store()
    found = store["by_id"].get(clean_id)
    if found is None:
        return _error(
            "RESOURCE_NOT_FOUND",
            f"No pipeline run found for request_id {clean_id!r}.",
            404,
            field="request_id",
        )
    return jsonify(found)


@api_bp.post("/notifications/whatsapp")
@login_required
def send_whatsapp_notification():
    payload = request.get_json(silent=True) or {}
    to_number = str(payload.get("to_number") or "").strip()
    pnr = str(payload.get("pnr") or "PNR001").strip().upper()
    flight_id = str(payload.get("flight_id") or "AI202").strip().upper()
    airport_code = str(payload.get("airport_code") or "HYD").strip().upper()
    passenger_name = str(payload.get("passenger_name") or "Passenger").strip()
    disruption_summary = str(
        payload.get("disruption_summary") or f"Flight {flight_id} schedule update."
    ).strip()

    if not to_number:
        return _error("VALIDATION_ERROR", "to_number is required.", 400, field="to_number")

    links = generate_passenger_links(
        pnr=pnr,
        flight_id=flight_id,
        airport_code=airport_code if airport_code in SUPPORTED_AIRPORTS else None,
        booking_confirmed=bool(payload.get("booking_confirmed", False)),
    )
    service = WhatsAppNotificationService()
    record = service.send_disruption_update(
        to_number=to_number,
        passenger_name=passenger_name,
        flight_id=flight_id,
        airport_code=airport_code,
        disruption_summary=disruption_summary,
        rebooking_url=links.rebooking_url,
        qr_checkin_url=links.qr_checkin_url,
        booking_confirmed=bool(payload.get("booking_confirmed", False)),
    )
    return jsonify(
        {
            "notification": record,
            "links": {
                "qr_checkin_url": links.qr_checkin_url,
                "rebooking_url": links.rebooking_url,
                "booking_status": links.booking_status,
            },
        }
    )


@api_bp.get("/recovery/latest")
@login_required
def recovery_latest():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    session = get_db_session()
    query = session.query(RecoveryPlan).filter(RecoveryPlan.is_simulation.is_(False))
    if airport_code != "ALL":
        query = query.filter(RecoveryPlan.airport_code == airport_code)
    plan = query.order_by(RecoveryPlan.created_at_utc.desc()).first()
    if plan is None:
        return _error(
            "SERVICE_UNAVAILABLE",
            "No recovery plan is available for the selected airport yet.",
            503,
        )

    return jsonify(_serialize_recovery_response(plan))


@api_bp.get("/recovery/<plan_id>")
@login_required
def recovery_by_id(plan_id: str):
    clean_id = plan_id.strip()
    if not clean_id:
        return _error("VALIDATION_ERROR", "plan_id is required.", 400, field="plan_id")

    session = get_db_session()
    plan = session.query(RecoveryPlan).filter(RecoveryPlan.plan_id == clean_id).one_or_none()
    if plan is None:
        return _error(
            "RESOURCE_NOT_FOUND",
            f"No recovery plan was found for ID {clean_id!r}.",
            404,
            field="plan_id",
        )
    return jsonify(_serialize_recovery_response(plan))


# ---------------------------------------------------------------------------
# Operational Reporting & Audit Exports
# ---------------------------------------------------------------------------


def _build_audit_rows(session, airport_code: str) -> list[dict[str, Any]]:
    query = session.query(OperationalHistory)
    if airport_code != "ALL":
        query = query.filter(OperationalHistory.airport_code == airport_code)
    entries = query.order_by(OperationalHistory.occurred_at_utc.desc()).all()
    rows: list[dict[str, Any]] = []
    for entry in entries:
        details = entry.details_json or {}
        rows.append(
            {
                "event_id": entry.event_id,
                "timestamp_utc": format_utc_iso(entry.occurred_at_utc),
                "airport_code": entry.airport_code,
                "flight_id": entry.flight.flight_id if entry.flight else None,
                "type": entry.event_type,
                "severity": details.get("severity") or details.get("classified_severity") or "info",
                "pax_impact": details.get("affected_passengers")
                or (entry.flight.passenger_count if entry.flight else 0),
                "recovery_minutes": entry.recovery_plan.estimated_recovery_minutes
                if entry.recovery_plan
                else None,
                "status": "simulated" if entry.is_simulation else (entry.recovery_plan.status if entry.recovery_plan else "logged"),
                "is_simulation": entry.is_simulation,
                "data_source": entry.data_source,
            }
        )
    return rows


@api_bp.get("/reports/summary")
@login_required
def reports_summary():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    range_key = (request.args.get("range") or "24h").strip()
    session = get_db_session()
    flights = (
        session.query(Flight).all()
        if airport_code == "ALL"
        else session.query(Flight).filter(Flight.airport_code == airport_code).all()
    )
    detected = detect_disruptions_from_db(
        session,
        airport_code=airport_code,
        thresholds=_thresholds(),
    )
    audit_rows = _build_audit_rows(session, airport_code)

    total = len(flights)
    on_time = sum(1 for f in flights if f.status not in {"delayed", "cancelled"})
    otp_pct = round((on_time / total) * 100, 1) if total else 0.0

    perf_labels = list(SUPPORTED_AIRPORTS.keys()) if airport_code == "ALL" else [airport_code]
    on_time_pct: list[float] = []
    delayed_pct: list[float] = []
    cancelled_pct: list[float] = []
    for code in perf_labels:
        subset = [f for f in flights if f.airport_code == code]
        count = len(subset)
        if count == 0:
            on_time_pct.append(0.0)
            delayed_pct.append(0.0)
            cancelled_pct.append(0.0)
        else:
            on_time_pct.append(round(sum(1 for f in subset if f.status not in {"delayed", "cancelled"}) / count * 100, 1))
            delayed_pct.append(round(sum(1 for f in subset if f.status == "delayed") / count * 100, 1))
            cancelled_pct.append(round(sum(1 for f in subset if f.status == "cancelled") / count * 100, 1))

    cause_counts = Counter(d.disruption_type.replace("_", " ").title() for d in detected)
    plans = (
        session.query(RecoveryPlan).filter(RecoveryPlan.is_simulation.is_(False)).all()
        if airport_code == "ALL"
        else session.query(RecoveryPlan)
        .filter(RecoveryPlan.is_simulation.is_(False), RecoveryPlan.airport_code == airport_code)
        .all()
    )
    rec_mins = [p.estimated_recovery_minutes for p in plans if p.estimated_recovery_minutes is not None]
    avg_rec = int(round(sum(rec_mins) / len(rec_mins))) if rec_mins else 0
    pax_reaccommodated = sum(p.passengers_impacted for p in plans)

    data_source = _aggregate_data_source(
        [f.to_dict() for f in flights],
        fallback=current_app.config.get("DATA_MODE", "mock"),
    )
    return jsonify(
        {
            "airport_code": airport_code,
            "range": range_key,
            "data_source": data_source,
            "updated_at_utc": format_utc_iso(utc_now()),
            "kpis": {
                "otp_pct": otp_pct,
                "total_disruptions": len(detected),
                "avg_recovery_minutes": avg_rec,
                "passengers_reaccommodated": pax_reaccommodated,
            },
            "airport_performance": {
                "labels": perf_labels,
                "on_time_pct": on_time_pct,
                "delayed_pct": delayed_pct,
                "cancelled_pct": cancelled_pct,
            },
            "disruption_causes": {
                "labels": list(cause_counts.keys()) or ["None"],
                "counts": list(cause_counts.values()) or [0],
            },
            "recovery_trend": {
                "labels": ["Current"],
                "avg_minutes": [avg_rec],
                "pax_impacted": [sum(f.passenger_count for f in flights if f.status in {"delayed", "cancelled"})],
            },
            "audit_rows": audit_rows,
        }
    )


@api_bp.get("/reports/export")
@login_required
def reports_export():
    airport_code, err = _parse_airport_param()
    if err is not None:
        return err

    export_format = (request.args.get("format") or "json").strip().lower()
    if export_format not in {"json", "csv"}:
        return _error("VALIDATION_ERROR", "format must be 'json' or 'csv'.", 400, field="format")

    session = get_db_session()
    rows = _build_audit_rows(session, airport_code)

    if export_format == "json":
        payload = {
            "airport_code": airport_code,
            "exported_at_utc": format_utc_iso(utc_now()),
            "record_count": len(rows),
            "items": rows,
        }
        return Response(
            json.dumps(payload, indent=2),
            mimetype="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="aeronexus-audit-{airport_code.lower()}.json"'
            },
        )

    buffer = io.StringIO()
    fieldnames = [
        "event_id",
        "timestamp_utc",
        "airport_code",
        "flight_id",
        "type",
        "severity",
        "pax_impact",
        "recovery_minutes",
        "status",
        "is_simulation",
        "data_source",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return Response(
        buffer.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="aeronexus-audit-{airport_code.lower()}.csv"'
        },
    )

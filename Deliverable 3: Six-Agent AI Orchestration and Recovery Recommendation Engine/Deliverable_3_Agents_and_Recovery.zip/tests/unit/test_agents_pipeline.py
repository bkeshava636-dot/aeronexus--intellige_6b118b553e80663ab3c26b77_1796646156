"""Unit tests for M5 canonical AgentState, 5 specialist agents, and LangGraph sequence (D3.2)."""

from __future__ import annotations

import pytest

from app.config import load_config
from app.services.agents import (
    PIPELINE_SEQUENCE,
    build_agent_graph,
    initialise_agent_state,
    run_agent_pipeline,
    run_baggage_agent,
    run_crew_agent,
    run_flight_delay_agent,
    run_gate_agent,
    run_passenger_agent,
)
from app.services.providers.groq_client import GroqClient


def _sample_state(**overrides):
    flight = {
        "flight_id": "AI202",
        "airline": "Air India",
        "origin": "HYD",
        "destination": "BOM",
        "aircraft_type": "A320neo",
        "gate_current": "A12",
        "scheduled_departure_utc": "2026-12-21T16:30:00Z",
        "status": "delayed",
        "delay_minutes": 95,
        "passenger_count": 160,
        "connecting_passengers": 40,
        "priority_passengers": 8,
        "downline_flight_ids": ["AI205", "AI209"],
        "gate_schedule": [
            {"gate_code": "A12", "flight_id": "6E418", "buffer_minutes": 40},
        ],
        "crew_members": [
            {"crew_id": "FD-01", "role": "captain", "duty_hours_elapsed": 7.5, "remaining_sector_hours": 2.0, "max_duty_hours": 10.0},
            {"crew_id": "CC-01", "role": "cabin_crew", "duty_hours_elapsed": 5.0, "remaining_sector_hours": 2.0, "max_duty_hours": 12.0},
        ],
        "data_source": "mock",
    }
    disruption = {
        "disruption_id": "DIS-001",
        "flight_id": "AI202",
        "airport_code": "HYD",
        "disruption_type": "delay",
        "severity": "high",
        "delay_minutes": 95,
        "reason": "Monsoon holding pattern",
        "is_simulation": True,
        "data_source": "simulated",
    }
    airport_context = {
        "airport_code": "HYD",
        "weather_summary": "Thunderstorm",
        "weather_severity": "high",
        "available_gates": ["B04", "B08", "C02"],
        "standby_crew_count": 2,
        "reserve_crew": [
            {"crew_id": "RSV-FD-01", "role": "captain", "status": "standby"},
            {"crew_id": "RSV-CC-01", "role": "cabin_crew", "status": "standby"},
        ],
        "congestion_level": "high",
        "data_source": "mock",
    }
    flight.update(overrides.pop("flight", {}))
    disruption.update(overrides.pop("disruption", {}))
    airport_context.update(overrides.pop("airport_context", {}))
    return initialise_agent_state(
        airport_code=overrides.get("airport_code", "HYD"),
        flight=flight,
        disruption=disruption,
        airport_context=airport_context,
    )


def test_initialise_agent_state_validates_inputs():
    with pytest.raises(ValueError, match="Unsupported airport_code"):
        initialise_agent_state(
            airport_code="DEL",
            flight={"flight_id": "AI101"},
            disruption={"disruption_id": "DIS-1"},
        )
    with pytest.raises(ValueError, match="flight_id"):
        initialise_agent_state(
            airport_code="HYD",
            flight={},
            disruption={"disruption_id": "DIS-1"},
        )
    with pytest.raises(ValueError, match="disruption_id"):
        initialise_agent_state(
            airport_code="HYD",
            flight={"flight_id": "AI101"},
            disruption={},
        )


def test_flight_delay_agent_detects_critical_turnaround_and_knockon():
    state = _sample_state()
    update = run_flight_delay_agent(state)
    findings = update["flight_delay_findings"]
    assert findings["delay_minutes"] == 95
    assert findings["severity"] == "critical"
    assert findings["turnaround_breach"] is True
    assert findings["knock_on_flight_ids"] == ["AI205", "AI209"]
    assert findings["recommended_buffer_minutes"] == 45
    assert update["agent_statuses"]["flight_delay_agent"]["status"] == "completed"


def test_passenger_agent_with_explicit_records():
    state = _sample_state(
        flight={
            "passengers": [
                {"has_connection": True, "connection_buffer_minutes": 90, "special_assistance": "wheelchair"},
                {"has_connection": True, "connection_buffer_minutes": 180},
                {"has_connection": False, "special_assistance": "medical"},
                {"has_connection": False},
            ]
        }
    )
    state["flight_delay_findings"] = {"delay_minutes": 95}
    update = run_passenger_agent(state)
    findings = update["passenger_findings"]
    assert findings["total_passengers"] == 4
    assert findings["connecting_passengers"] == 2
    assert findings["missed_connections"] == 1
    assert findings["priority_passengers"] == 2
    assert findings["special_assistance_details"] == {"wheelchair": 1, "medical": 1}
    assert findings["rebooking_required_count"] == 1
    assert findings["unaffected_passengers"] == 3


def test_gate_agent_detects_conflict_and_respects_widebody_compatibility():
    state = _sample_state(
        flight={"aircraft_type": "B787-8"},
        airport_context={
            "available_gates": ["B04", "E01"],
            "gate_capacities": {"B04": "narrowbody", "E01": "widebody"},
        },
    )
    state["flight_delay_findings"] = {"delay_minutes": 95}
    update = run_gate_agent(state)
    findings = update["gate_findings"]
    assert findings["gate_conflict_detected"] is True
    assert findings["conflicting_flight_ids"] == ["6E418"]
    assert findings["recommended_gate"] == "E01"


def test_baggage_agent_recommends_transfer_and_redirect():
    state = _sample_state()
    state["passenger_findings"] = {
        "total_passengers": 160,
        "connecting_passengers": 40,
        "at_risk_connections": 30,
        "rebooking_required_count": 24,
    }
    state["gate_findings"] = {
        "current_gate": "A12",
        "gate_conflict_detected": True,
        "recommended_gate": "B04",
    }
    update = run_baggage_agent(state)
    findings = update["baggage_findings"]
    assert findings["hold_action_required"] is True
    assert findings["transfer_count"] > 0
    assert findings["retag_count"] == 24
    assert any("B04" in a for a in findings["recommended_actions"])


def test_crew_agent_detects_fdtl_risk_and_assigns_reserve():
    state = _sample_state()
    state["flight_delay_findings"] = {"delay_minutes": 95}
    update = run_crew_agent(state)
    findings = update["crew_findings"]
    assert findings["crew_flight_duty_risk"] is True
    assert findings["fdtl_compliant"] is False
    assert findings["affected_crew_ids"] == ["FD-01"]
    assert findings["flight_deck_at_risk"] == 1
    assert findings["proposed_replacement_crew_ids"] == ["RSV-FD-01"]
    assert findings["estimated_crew_ready_minutes"] == 45


def test_langgraph_registers_all_six_nodes_in_sequence():
    compiled = build_agent_graph()
    node_names = set(compiled.get_graph().nodes.keys())
    for agent_id in PIPELINE_SEQUENCE:
        assert agent_id in node_names

    assert PIPELINE_SEQUENCE == (
        "flight_delay_agent",
        "passenger_agent",
        "gate_agent",
        "baggage_agent",
        "crew_agent",
        "resolution_agent",
    )


def test_full_pipeline_executes_end_to_end_in_mock_mode():
    state = _sample_state()
    mock_groq = GroqClient(load_config({}, load_dotenv_file=False).groq)
    result = run_agent_pipeline(state, groq_client=mock_groq)
    assert result["execution_status"] == "completed"
    assert result["completed_at_utc"] is not None
    assert result["flight_delay_findings"] is not None
    assert result["passenger_findings"] is not None
    assert result["gate_findings"] is not None
    assert result["baggage_findings"] is not None
    assert result["crew_findings"] is not None
    assert result["recovery_plan"] is not None
    assert result["recovery_plan"]["is_mock"] is True
    assert len(result["recovery_plan"]["actions"]) >= 4
    for agent_id in PIPELINE_SEQUENCE:
        assert result["agent_statuses"][agent_id]["status"] == "completed"

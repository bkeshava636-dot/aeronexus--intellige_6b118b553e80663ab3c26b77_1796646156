"""Unit tests for M5 Resolution Agent Groq primary/fallback integration (3.2.4 & 3.3.1)."""

from __future__ import annotations

import json

import httpx

from app.config import GroqConfig
from app.services.agents import initialise_agent_state, run_agent_pipeline, run_resolution_agent
from app.services.providers.groq_client import GroqClient


def _groq_config(api_key: str | None = "gsk-test-key") -> GroqConfig:
    return GroqConfig(
        api_key=api_key,
        base_url="https://api.groq.com/openai/v1",
        primary_model="primary-model",
        fallback_models=("fallback-model-1",),
        timeout_seconds=5.0,
    )


def _prepared_state():
    state = initialise_agent_state(
        airport_code="BOM",
        flight={
            "flight_id": "6E505",
            "origin": "BOM",
            "destination": "VTZ",
            "aircraft_type": "A320",
            "gate_current": "G03",
            "status": "delayed",
            "delay_minutes": 75,
            "passenger_count": 150,
            "connecting_passengers": 30,
        },
        disruption={
            "disruption_id": "DIS-BOM-01",
            "disruption_type": "delay",
            "severity": "high",
            "delay_minutes": 75,
            "reason": "ATC slot delay",
            "is_simulation": False,
        },
        airport_context={"available_gates": ["G09"], "standby_crew_count": 2},
    )
    return state


def test_resolution_uses_primary_groq_model_when_available():
    llm_body = {
        "summary": "Primary model recovery plan for 6E505.",
        "estimated_recovery_minutes": 50,
        "confidence_score": 0.86,
        "actions": [
            {
                "category": "gate",
                "priority": "P1",
                "title": "Move 6E505 to G09",
                "description": "Avoid incoming overlap at G03.",
                "owner_team": "gate_control",
                "target_resource": "Gate G09",
                "eta_minutes": 15,
            }
        ],
        "passenger_impact_summary": "30 connecting passengers monitored.",
        "crew_impact_summary": "Reserve crew standing by.",
        "baggage_impact_summary": "Transfer bags prioritised.",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(llm_body)}}]},
        )

    client = GroqClient(_groq_config(), transport=httpx.MockTransport(handler))
    result = run_agent_pipeline(_prepared_state(), groq_client=client)
    plan = result["recovery_plan"]

    assert result["execution_status"] == "completed"
    assert plan["is_mock"] is False
    assert plan["fallback_triggered"] is False
    assert plan["model_used"] == "primary-model"
    assert plan["confidence_score"] == 0.86
    assert plan["estimated_recovery_minutes"] == 50
    assert plan["actions"][0]["title"] == "Move 6E505 to G09"
    assert result["data_sources"]["recovery_plan"] == "live"


def test_resolution_falls_back_on_primary_rate_limit():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        model = payload["model"]
        calls.append(model)
        if model == "primary-model":
            return httpx.Response(429, json={"error": {"message": "rate limit"}})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "summary": "Fallback recovery plan for 6E505.",
                                    "estimated_recovery_minutes": 60,
                                    "confidence_score": 0.72,
                                    "actions": [
                                        {
                                            "category": "communication",
                                            "priority": "P1",
                                            "title": "Send WhatsApp updates",
                                            "description": "Notify affected travellers.",
                                            "owner_team": "passenger_comms",
                                        }
                                    ],
                                }
                            )
                        }
                    }
                ]
            },
        )

    client = GroqClient(_groq_config(), transport=httpx.MockTransport(handler))
    result = run_agent_pipeline(_prepared_state(), groq_client=client)
    plan = result["recovery_plan"]

    assert calls == ["primary-model", "fallback-model-1"]
    assert result["execution_status"] == "completed"
    assert plan["is_mock"] is False
    assert plan["fallback_triggered"] is True
    assert plan["model_used"] == "fallback-model-1"
    assert any(err["code"] == "GROQ_FALLBACK_USED" for err in result["errors"])


def test_resolution_generates_deterministic_backup_when_all_models_fail():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "down"}})

    client = GroqClient(_groq_config(), transport=httpx.MockTransport(handler))
    state = _prepared_state()
    state["flight_delay_findings"] = {
        "delay_minutes": 75,
        "delay_category": "major",
        "severity": "high",
        "rationale": "ATC slot delay.",
    }
    update = run_resolution_agent(state, groq_client=client)
    plan = update["recovery_plan"]

    assert update["execution_status"] == "partial"
    assert update["agent_statuses"]["resolution_agent"]["status"] == "failed"
    assert plan["fallback_triggered"] is True
    assert plan["is_mock"] is True
    assert update["data_sources"]["recovery_plan"] == "unavailable"
    assert len(plan["actions"]) >= 1
    assert any(err["code"] == "GROQ_ALL_MODELS_FAILED" for err in update["errors"])

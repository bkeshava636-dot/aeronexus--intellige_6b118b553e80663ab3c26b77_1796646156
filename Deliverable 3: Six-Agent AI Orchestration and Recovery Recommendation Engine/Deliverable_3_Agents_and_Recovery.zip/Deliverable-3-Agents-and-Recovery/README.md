# Deliverable 3 — Six-Agent AI Orchestration & Recovery Recommendation Engine

All Deliverable 3 backend routes, authentication, LangGraph agents, and messaging services live in the unified AeroNexus codebase:

- **Flask Backend & Authentication (M4):** [`app/__init__.py`](../app/__init__.py), [`app/extensions.py`](../app/extensions.py), [`app/services/auth.py`](../app/services/auth.py), [`app/routes/auth.py`](../app/routes/auth.py), [`app/routes/api.py`](../app/routes/api.py), [`app/routes/pages.py`](../app/routes/pages.py)
- **Six-Agent LangGraph Pipeline (M5):** [`app/services/agents/`](../app/services/agents/) (`state.py`, `graph.py`, `flight_delay_agent.py`, `passenger_agent.py`, `gate_agent.py`, `baggage_agent.py`, `crew_agent.py`, `resolution_agent.py`)
- **Passenger Communication & QR Links (M5):** [`app/services/messaging/`](../app/services/messaging/) (`whatsapp_service.py`, `qr_service.py`)
- **Tests:** [`tests/unit/test_flask_api.py`](../tests/unit/test_flask_api.py), [`tests/unit/test_agents_pipeline.py`](../tests/unit/test_agents_pipeline.py), [`tests/unit/test_resolution_fallback.py`](../tests/unit/test_resolution_fallback.py), [`tests/unit/test_messaging_and_qr.py`](../tests/unit/test_messaging_and_qr.py)

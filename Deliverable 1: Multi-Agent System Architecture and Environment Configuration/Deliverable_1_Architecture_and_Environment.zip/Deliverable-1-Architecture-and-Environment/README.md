# Deliverable 1 — Multi-Agent System Architecture & Environment Configuration

All Deliverable 1 code, configuration, and documentation live in the unified AeroNexus codebase:

- **Configuration & Environment:** [`app/config.py`](../app/config.py), [`.env.example`](../.env.example), [`requirements.txt`](../requirements.txt)
- **External API Adapters (M1):** [`app/services/providers/`](../app/services/providers/) (`groq_client.py`, `aviation_client.py`, `weather_client.py`, `opensky_client.py`, `twilio_client.py`)
- **Architecture & Contracts (M2):** [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md), [`docs/AGENT_STATE.md`](../docs/AGENT_STATE.md), [`docs/API_CONTRACTS.md`](../docs/API_CONTRACTS.md), [`docs/ENVIRONMENT.md`](../docs/ENVIRONMENT.md), [`docs/PROVIDERS_AND_MODELS.md`](../docs/PROVIDERS_AND_MODELS.md)
- **Verification & Tests:** [`scripts/verify_providers.py`](../scripts/verify_providers.py), [`tests/unit/test_providers.py`](../tests/unit/test_providers.py), [`tests/unit/test_groq_fallback.py`](../tests/unit/test_groq_fallback.py)

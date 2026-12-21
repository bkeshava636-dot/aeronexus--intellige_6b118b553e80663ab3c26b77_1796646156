# Deliverable 2 — Airport Digital Twin & Disruption Detection Engine

All Deliverable 2 database models, telemetry adapters, and disruption rules live in the unified AeroNexus codebase:

- **SQLAlchemy Models & Seed Data (M3):** [`app/models/`](../app/models/) (`airport.py`, `passenger.py`, `operations.py`, `disruption.py`, `base.py`), [`scripts/init_db.py`](../scripts/init_db.py), [`docs/DATABASE_SCHEMA.md`](../docs/DATABASE_SCHEMA.md)
- **OpenSky Telemetry Adapter (M3):** [`app/services/telemetry/opensky_adapter.py`](../app/services/telemetry/opensky_adapter.py), [`tests/fixtures/opensky_sample.json`](../tests/fixtures/opensky_sample.json)
- **Disruption Detection, Severity & Simulation (M4):** [`app/services/disruption/`](../app/services/disruption/) (`config.py`, `detector.py`, `severity.py`, `simulator.py`), [`docs/DISRUPTION_ENGINE.md`](../docs/DISRUPTION_ENGINE.md)
- **Tests:** [`tests/unit/test_database_models.py`](../tests/unit/test_database_models.py), [`tests/unit/test_telemetry_adapter.py`](../tests/unit/test_telemetry_adapter.py), [`tests/unit/test_disruption_engine.py`](../tests/unit/test_disruption_engine.py)

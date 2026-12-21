# AeroNexus

**Intelligent Airport Disruption Management and Recovery System**

AeroNexus is a Flask and LangGraph operations platform for monitoring flight disruptions, running non-destructive what-if simulations, coordinating six recovery agents, and notifying passengers across three Indian airports: **Hyderabad (`HYD`)**, **Mumbai (`BOM`)**, and **Visakhapatnam (`VTZ`)**.

---

## Key Features

- **Airport Digital Twin & Telemetry:** SQLAlchemy operational models for airports, flights, passengers, bookings, gates, baggage, crew, disruptions, and recovery plans, paired with an OpenSky Network OAuth2 telemetry adapter and mock fallback.
- **Disruption Detection & Simulation:** Configurable delay/cancellation thresholds, rule-based severity classification (`low`, `medium`, `high`, `critical`), and isolated what-if simulations that never overwrite live operational records.
- **Six-Agent LangGraph Recovery Pipeline:** Sequential orchestration across five deterministic specialist agents (**Flight Delay**, **Passenger**, **Gate**, **Baggage**, **Crew**) and a Groq-powered **Resolution Agent** with automatic primary/fallback model handling.
- **Operations Dashboard:** Responsive Flask Jinja2 UI with live/mock data-source indicators, Leaflet flight map, operational views (`/flights`, `/passengers`, `/gates`, `/baggage`, `/crew`), pipeline visualiser (`/pipeline`), simulation console (`/simulation`), and reporting (`/reports`).
- **Passenger Communication & Audit Exports:** Twilio WhatsApp sandbox notifications, HMAC-signed QR check-in and rebooking links, and downloadable JSON/CSV operational audit exports.

---

## Tech Stack

- **Backend & ORM:** Python, Flask, SQLAlchemy
- **AI & Orchestration:** LangGraph, Groq (primary + ordered fallback models)
- **External Integrations:** OpenSky Network (OAuth2), AviationStack / OpenWeatherMap / Open-Meteo, Twilio WhatsApp
- **Frontend:** HTML, CSS, JavaScript, Jinja2, Leaflet, Chart.js
- **Testing & Deployment:** `pytest`, WSGI (`wsgi.py`), Ngrok

---

## Project Structure

```text
aeroxexus/
├── app/
│   ├── __init__.py            # Flask application factory
│   ├── config.py              # Environment-backed configuration
│   ├── extensions.py          # SQLAlchemy session lifecycle
│   ├── models/                # Operational database models
│   ├── routes/                # Auth, HTML pages, and /api/v1/* endpoints
│   ├── services/
│   │   ├── agents/            # Six-agent LangGraph pipeline & AgentState
│   │   ├── disruption/        # Detection, severity rules, and simulator
│   │   ├── messaging/         # Twilio WhatsApp & signed QR/rebooking links
│   │   ├── providers/         # Groq, aviation, weather, OpenSky, Twilio clients
│   │   └── telemetry/         # OpenSky state vector normalisation
│   ├── templates/             # Jinja2 HTML views
│   └── static/                # CSS, JS, and mock JSON fixtures
├── docs/                      # Architecture, API contracts, schema, deployment
├── scripts/
│   ├── init_db.py             # Initialise and seed HYD, BOM, VTZ records
│   └── verify_providers.py    # Check configured external APIs (mock or live)
├── tests/
│   ├── unit/                  # Module unit tests
│   └── integration/           # End-to-end workflow tests
├── .env.example
├── requirements.txt
└── wsgi.py
```

---

## Getting Started

### 1. Set Up the Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and add your local credentials (never commit `.env`):
```powershell
Copy-Item .env.example .env
```
If no external API keys are provided, AeroNexus runs safely in `mock` mode.

### 3. Initialise the Database
```powershell
python scripts/init_db.py
```

### 4. Run the Application
```powershell
python wsgi.py
```
Open `http://127.0.0.1:5000` in your browser.

---

## Verification & Testing

Run the full unit and integration test suite:
```powershell
python -m pytest -v
```

Verify configured external providers (Groq, Aviation, Weather, OpenSky, Twilio):
```powershell
python scripts/verify_providers.py
```

For public demonstration setup via Ngrok, see [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

---

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — System boundaries and data flow
- [`docs/API_CONTRACTS.md`](docs/API_CONTRACTS.md) — REST endpoints and error envelopes
- [`docs/DATABASE_SCHEMA.md`](docs/DATABASE_SCHEMA.md) — SQLAlchemy tables and relationships
- [`docs/AGENT_STATE.md`](docs/AGENT_STATE.md) — Canonical `AgentState` and LangGraph sequence
- [`docs/ENVIRONMENT.md`](docs/ENVIRONMENT.md) — Environment variable reference
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — Local setup, Ngrok tunnel, and audit exports

# AeroNexus — Airport Operations Command Centre (M2 Contribution)

**Project:** Intelligent Airport Disruption Management and Recovery Using Generative AI and Multi-Agent Systems  
**Airports Covered:** Hyderabad (`HYD`) · Mumbai (`BOM`) · Visakhapatnam (`VTZ`)  
**Assigned Member:** **M2 (`bangarunutana5`)** — Architecture Coordination, Environment Documentation & Frontend/Dashboard  
**Authoritative Spec:** [`ANTIGRAVITY_PROJECT_GUIDE.md`](ANTIGRAVITY_PROJECT_GUIDE.md)

---

## M2 Completed Scope

- **Task 1.3 — System Architecture & Development Environment**
  - [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system architecture, six-member ownership boundaries, folder layout, data flow, integration points, and error handling.
  - [`docs/AGENT_STATE.md`](docs/AGENT_STATE.md) — proposed canonical `AgentState` typed schema and six-agent sequential LangGraph workflow *(open for M4/M5/M6 review)*.
  - [`docs/ENVIRONMENT.md`](docs/ENVIRONMENT.md) — Python setup, venv instructions, `.env.example` variable reference, and development commands.
  - [`docs/API_CONTRACTS.md`](docs/API_CONTRACTS.md) — M2 initial REST & template contract proposals *(M4 owns backend endpoints)*.
  - [`.env.example`](.env.example), [`.gitignore`](.gitignore), and [`requirements.txt`](requirements.txt).
- **Task 4.1 — Airport Operations Interface**
  - Shared responsive Flask Jinja2 layout (`app/templates/base.html`) with reusable components, airport selector (`HYD`, `BOM`, `VTZ`, `ALL`), notifications drawer, and live/mock data-source badges.
  - Leaflet interactive flight map (`app/static/js/map.js`) with airport hubs, flight markers, disruption rings, route lines, popups, legend, and clear `MOCK` labelling.
  - Six-agent LangGraph pipeline visualiser (`/pipeline`) showing all six agents, responsibilities, execution flow, statuses (`pending`, `running`, `completed`, `failed`), and structured findings inspection.
  - Recovery plan display (`/recovery`) detailing disruption summary, affected flights, passenger/gate/crew/baggage impact, proposed actions, and approval/mock status.
- **Task 4.2 — Dynamic Dashboard & Operational Components**
  - Dynamic dashboard (`/`) with async refresh (no full-page reload), KPI cards, Chart.js operational charts, live alert feed, and compact map/pipeline/recovery previews.
  - Non-destructive disruption simulation UI (`/simulation`) with inline validation, loading state, success/error feedback, and clear `SIMULATED` / `MOCK` banners.
  - Separate operational pages: **Flights** (`/flights`), **Passengers & Manifests** (`/passengers`), **Gates** (`/gates`), **Baggage** (`/baggage`), and **Crew** (`/crew`) with search, filters, sorting/badges, and detail modals.
  - Operational reporting interface (`/reports`) with Chart.js visualizations, filters, KPI summaries, and CSV/JSON export entry points.

> **Strict Ownership Boundary:** This M2 contribution intentionally does **not** include M1 provider clients, M3 SQLAlchemy models/OpenSky telemetry, M4 Flask backend routes/auth/disruption engine, M5 LangGraph agents/Twilio/QR messaging, or M6 Ngrok deployment.

---

## Quick Start (M2 Local Preview)

1. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```
2. Copy the environment template (no real secrets required for M2 mock preview):
   ```powershell
   Copy-Item .env.example .env
   ```
3. Run the **temporary M2 UI preview server** *(serves Flask templates + mock JSON fixtures only; NOT M4's production backend)*:
   ```powershell
   python scripts/m2_preview.py
   ```
4. Open `http://127.0.0.1:5000` in your browser.
5. Run M2 validation tests:
   ```powershell
   python -m pytest tests/unit/test_m2_templates.py -v
   ```

---

## Data Truthfulness

All operational figures, telemetry coordinates, agent execution traces, and recovery plans shipped in `app/static/mock/*.json` are **synthetic mock fixtures** matching `docs/API_CONTRACTS.md`. The UI explicitly displays `MOCK` / `SIMULATED` badges and never presents mock fixtures as live flight data or real AI output.

---

## Connecting to M4 Backend Routes

Once M4 implements `app/routes/` and `/api/v1/*`:
1. Set `window.AERONEXUS_CONFIG.preferLiveApi = true` (default) and `mockFallback = false` in `app/static/js/config.js` when testing strict live mode.
2. M4 routes simply render `app/templates/<page>.html` with the standard template context (`active_page`, `page_title`, `airports`, `selected_airport`, `data_mode`).
3. Remove or keep `scripts/m2_preview.py` strictly as a local UI storybook script; do not use it in production or Ngrok demos.

---

## GitHub Integration Notes

This folder is a clean local M2 workspace (no `.git` initialized, no competing repo created). To integrate into the shared team repository:
```powershell
# Inside your cloned team repo
git switch main
git pull origin main
git switch -c feature/m2-architecture-and-dashboard
# Copy M2-owned files (docs/, app/templates/, app/static/, scripts/m2_preview.py, tests/unit/test_m2_templates.py, .env.example, requirements.txt)
git status
git diff
git add docs/ARCHITECTURE.md docs/AGENT_STATE.md docs/ENVIRONMENT.md docs/API_CONTRACTS.md app/templates/ app/static/ scripts/m2_preview.py tests/unit/test_m2_templates.py
git commit -m "feat(frontend): add M2 architecture docs, Flask dashboard templates, and mock adapters"
git push -u origin feature/m2-architecture-and-dashboard
```
Open a Pull Request targeting `main` and request review from M4, M5, and M6.

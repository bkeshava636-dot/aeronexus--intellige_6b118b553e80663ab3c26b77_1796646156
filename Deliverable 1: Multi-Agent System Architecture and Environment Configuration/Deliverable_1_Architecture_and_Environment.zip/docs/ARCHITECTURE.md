# AeroNexus System Architecture

> **Status:** Draft v1.0 — Prepared by **M2 (`bangarunutana5`)** under **Task 1.3.1**.
> **Review Required:** M1, M3, M4, M5, and M6 must review and sign off on shared boundaries and integration points before freezing.
> **Authoritative Source:** `ANTIGRAVITY_PROJECT_GUIDE.md` (Version 1.0).

---

## 1. System Overview

**AeroNexus** is an integrated multi-agent airport operations and disruption recovery platform covering three Indian airports:

| Airport | IATA Code | Timezone (Display) | Coordinates (Ref) |
| --- | --- | --- | --- |
| Rajiv Gandhi International Airport, Hyderabad | `HYD` | `Asia/Kolkata` (UTC+05:30) | `17.2403° N, 78.4294° E` |
| Chhatrapati Shivaji Maharaj International Airport, Mumbai | `BOM` | `Asia/Kolkata` (UTC+05:30) | `19.0896° N, 72.8656° E` |
| Visakhapatnam International Airport | `VTZ` | `Asia/Kolkata` (UTC+05:30) | `17.7212° N, 83.2245° E` |

The system combines live/mock flight and telemetry data, deterministic rule-based disruption detection, a six-agent LangGraph orchestration pipeline (five deterministic specialist agents plus a Groq-powered Resolution Agent), passenger messaging via Twilio WhatsApp with QR check-in/rebooking links, and a centralised Flask-template operations command centre.

### Fixed Technology Stack

| Layer | Technology | Owner |
| --- | --- | --- |
| Language | Python 3.11+ (3.12 verified locally) | All |
| Web Backend & Routing | Flask (Jinja2 templates + JSON REST APIs) | M4 |
| ORM & Database | SQLAlchemy (SQLite local default via `DATABASE_URL`) | M3 |
| Multi-Agent Orchestration | LangGraph (sequential graph, shared `AgentState`) | M5 |
| LLM Provider | Groq (primary + fallback model configuration) | M1 (config), M5 (Resolution Agent) |
| Aircraft Telemetry | OpenSky Network (OAuth2 + mock fallback) | M3 (adapter), M1 (config) |
| Passenger Messaging | Twilio WhatsApp + QR / rebooking links | M5 (service), M1 (config) |
| Frontend UI | HTML5, CSS3, JavaScript (ES6+), Flask templates, Bootstrap 5, Chart.js, Leaflet | M2 |
| Public Tunnel / Demo | Ngrok | M6 |
| Testing | pytest | M6 coordinates; all owners write module tests |

---

## 2. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Frontend Layer (M2 — Browser)"]
        UI["Flask Jinja2 Templates\nBootstrap 5 + Custom Theme"]
        JS["Modular ES6 JS Controllers\nDynamic Refresh, Simulation, Filters"]
        VIZ["Leaflet Map + Chart.js\n6-Agent Pipeline Visualizer"]
        ADAPTER["api-client.js\nContract Adapter + Mock Fallback"]
    end

    subgraph Backend["Flask Application Layer (M4)"]
        AUTH["Auth & Session Guard\n(Password Hashing, Protected Routes)"]
        ROUTES["REST API & Page Blueprints\n(docs/API_CONTRACTS.md)"]
        DISRUPT["Disruption Engine\n(Thresholds, Severity, What-If Simulation)"]
    end

    subgraph Agents["Multi-Agent Layer (M5 — LangGraph)"]
        STATE["Canonical AgentState\n(docs/AGENT_STATE.md)"]
        SP["5 Deterministic Specialist Agents\nFlight Delay | Passenger | Gate | Baggage | Crew"]
        RES["Resolution Agent\n(Groq Primary/Fallback -> Structured Plan)"]
        MSG["Messaging Service\n(Twilio WhatsApp + QR/Rebooking Links)"]
    end

    subgraph Data["Data & Telemetry Layer (M3)"]
        ORM["SQLAlchemy Models\n(Airport, Flight, Passenger, Booking,\nGate, Baggage, Crew, Disruption, Recovery)"]
        DB[("SQLite / DATABASE_URL\n(UTC Timestamps)")]
        TEL["OpenSky Telemetry Adapter\n(Normaliser + Timeout/Fallback)"]
    end

    subgraph Providers["External Provider Layer (M1)"]
        GROQ["Groq Client\n(Primary + Fallback Models)"]
        AV["Aviation & Weather Adapters\n(Mock Fallback)"]
        EXT["External APIs\n(OpenSky, Groq, Twilio, Weather)"]
    end

    subgraph Ops["Integration & Deployment (M6)"]
        QA["pytest Suite + Integration Checks"]
        NGROK["Ngrok Tunnel & Audit Exports"]
    end

    UI --> JS
    JS --> VIZ
    JS --> ADAPTER
    ADAPTER -->|"JSON REST /api/v1/*"| ROUTES
    ROUTES --> AUTH
    ROUTES --> DISRUPT
    DISRUPT --> ORM
    ROUTES --> ORM
    ORM --> DB
    DISRUPT --> STATE
    STATE --> SP
    SP --> RES
    RES -->|"Structured Recovery Plan"| ROUTES
    RES --> GROQ
    ROUTES --> MSG
    MSG --> EXT
    GROQ --> EXT
    TEL --> EXT
    AV --> EXT
    ROUTES --> TEL
    DISRUPT --> AV
    QA -.-> Backend
    QA -.-> Agents
    QA -.-> Data
    QA -.-> Client
    NGROK -.-> Backend
```

---

## 3. Six-Member Ownership Boundaries

Strict ownership prevents conflicting edits and duplicate implementations. Cross-module changes must be coordinated via pull request and reviewed by the owning member and M6.

| Member | GitHub / Handle | Owned Modules & Directories | Explicitly NOT Owned |
| --- | --- | --- | --- |
| **M1** | `gprupikareddy` | `app/services/providers/` (Groq, aviation, weather clients, model selection & fallback config) | Database models, Flask routes, UI templates, LangGraph agent nodes |
| **M2** | `bangarunutana5` | `docs/ARCHITECTURE.md`, `docs/AGENT_STATE.md` (coordinator), `docs/ENVIRONMENT.md`, M2 sections of `docs/API_CONTRACTS.md`, `app/templates/`, `app/static/` | SQLAlchemy models, Flask backend routes/auth, disruption engine, LangGraph agents, provider clients, Twilio, Ngrok |
| **M3** | `sandhyamadhuri09` | `app/models/`, `app/services/telemetry/` (OpenSky adapter), DB init/seed scripts, `docs/DATABASE_SCHEMA.md` | Flask routes/auth, disruption engine, UI, LangGraph agents |
| **M4** | `priyankaenja04` | `app/routes/`, `app/services/disruption/`, auth & Flask app factory/wiring (`app/__init__.py`, `app/config.py`, `app/extensions.py`), authoritative `docs/API_CONTRACTS.md` endpoints | SQLAlchemy schema changes without M3, UI styling/templates, LangGraph node logic, provider client internals |
| **M5** | `bhandarikashif120607` | `app/services/agents/` (6 LangGraph agents + canonical `AgentState` implementation), `app/services/messaging/` (Twilio WhatsApp, QR/rebooking links) | Database models, Flask route definitions, duplicate Groq/Twilio provider clients, UI templates |
| **M6** | `Keshava B` | `.gitignore`, branch/PR workflow, `docs/GIT_WORKFLOW.md`, CI/test plan, `tests/integration/`, Ngrok deployment config, final release/audit report exports | Rewriting other members' modules directly (issues are routed to module owners) |

### Boundary Enforcement Rules
1. **No duplicate clients:** Only M1 constructs Groq/aviation/weather client wrappers; M3 owns OpenSky telemetry normalization; M5 consumes M1's Groq config and Twilio config rather than hardcoding SDK clients.
2. **No silent contract drift:** M2 consumes APIs documented in `docs/API_CONTRACTS.md` and does not invent undocumented backend response shapes.
3. **Simulation isolation:** Manual "what-if" simulations triggered from the M2 UI call M4's simulation endpoint and must never silently overwrite live operational database rows.
4. **Truthful data labeling:** Every API payload and UI view carries and displays one of the five canonical `data_source` tags: `live`, `mock`, `simulated`, `cached`, or `unavailable`.

---

## 4. Agreed Repository Folder Structure

Mapped directly from Section 5 of `ANTIGRAVITY_PROJECT_GUIDE.md`:

```text
aeronexus/
├── app/
│   ├── __init__.py                 # M4: Flask app factory (pending M4)
│   ├── config.py                   # M4: Environment-driven config (pending M4)
│   ├── extensions.py               # M4: SQLAlchemy/Flask extensions (pending M4)
│   ├── models/                     # M3: SQLAlchemy models (NOT created by M2)
│   ├── routes/                     # M4: Flask routes & auth (NOT created by M2)
│   ├── services/
│   │   ├── disruption/             # M4: Detection, severity, simulation (NOT created by M2)
│   │   ├── telemetry/              # M3: OpenSky adapter (NOT created by M2)
│   │   ├── providers/              # M1: Groq/aviation/weather clients (NOT created by M2)
│   │   ├── agents/                 # M5: LangGraph 6-agent pipeline (NOT created by M2)
│   │   └── messaging/              # M5: Twilio WhatsApp / QR links (NOT created by M2)
│   ├── templates/                  # M2: Flask Jinja2 HTML templates
│   │   ├── base.html
│   │   ├── components/             # Reusable Jinja2 macros & partials
│   │   ├── dashboard.html
│   │   ├── flights.html
│   │   ├── passengers.html
│   │   ├── gates.html
│   │   ├── baggage.html
│   │   ├── crew.html
│   │   ├── simulation.html
│   │   ├── pipeline.html
│   │   ├── recovery.html
│   │   └── reports.html
│   └── static/                     # M2: CSS, JS, images, mock JSON fixtures
│       ├── css/
│       │   └── aeronexus.css
│       ├── js/
│       │   ├── config.js           # Frontend runtime config & endpoint map
│       │   ├── api-client.js       # Fetch wrapper + explicit mock fallback adapter
│       │   ├── state.js            # Shared UI state (airport selector, polling, source badge)
│       │   ├── charts.js           # Chart.js builders & updaters
│       │   ├── map.js              # Leaflet airport & flight map module
│       │   ├── components.js       # Reusable UI renderers (badges, pipeline, recovery, toasts)
│       │   ├── pages/              # Page-specific controllers (one per view)
│       │   └── main.js             # Global shell init (sidebar, airport switcher, notifications)
│       └── mock/                   # Contract-compliant mock JSON fixtures (clearly labelled)
├── tests/
│   ├── unit/
│   │   └── test_m2_templates.py    # M2: Template render, nav & fixture contract tests
│   ├── integration/                # M6: Cross-module integration tests
│   └── fixtures/                   # Shared test fixtures
├── docs/
│   ├── ARCHITECTURE.md             # M2 lead (this file)
│   ├── AGENT_STATE.md              # M2 coordinator; M4/M5/M6 review
│   ├── ENVIRONMENT.md              # M2 lead
│   ├── API_CONTRACTS.md            # M2 initial proposals; M4 owns backend contract
│   ├── DATABASE_SCHEMA.md          # M3 owner
│   └── GIT_WORKFLOW.md             # M6 owner
├── scripts/
│   └── m2_preview.py               # M2 local UI preview harness ONLY (not M4 backend)
├── .env.example                    # Variable names only — never real secrets
├── .gitignore
├── requirements.txt
├── README.md
└── ANTIGRAVITY_PROJECT_GUIDE.md
```

---

## 5. Layer Boundaries

### 5.1 Frontend Boundary (M2)
- Renders HTML via Flask Jinja2 templates extending `app/templates/base.html`.
- Uses `app/static/js/api-client.js` as the **single gateway** for HTTP calls to `/api/v1/*`.
- Never contains database queries, secret keys, Groq/Twilio SDK calls, disruption threshold rules, or AI prompt logic.
- Gracefully falls back to `app/static/mock/*.json` **only when** the backend endpoint is unavailable or mock mode is explicitly selected, and visually badges every affected card/table/chart as `MOCK` or `SIMULATED`.
- Stores timestamps internally as ISO-8601 UTC strings and formats them in `Asia/Kolkata` (IST) for HYD, BOM, and VTZ display.

### 5.2 Backend Boundary (M4)
- Exposes HTML page routes (`/`, `/flights`, `/passengers`, `/gates`, `/baggage`, `/crew`, `/simulation`, `/pipeline`, `/recovery`, `/reports`) rendering M2 templates.
- Exposes JSON REST endpoints under `/api/v1/*` conforming to `docs/API_CONTRACTS.md`.
- Enforces authentication/session security and password hashing on protected routes.
- Runs deterministic disruption detection, severity classification, and rollback-safe what-if simulation without mutating live records.
- Invokes M5's LangGraph pipeline asynchronously or synchronously and returns structured execution status + recovery plan JSON.

### 5.3 Database & Telemetry Boundary (M3)
- Owns SQLAlchemy ORM models (`airports`, `flights`, `passengers`, `bookings`, `gates`, `baggage`, `crew`, `disruptions`, `recovery_plans`, `notifications`/`audit_logs`).
- Enforces UTC timezone-aware timestamps, stable IDs, and foreign-key integrity.
- Provides `app/services/telemetry/` to fetch and normalise OpenSky state vectors, returning explicit `data_source` (`live`, `cached`, `mock`, or `unavailable`).

### 5.4 Multi-Agent & Messaging Boundary (M5)
- Consumes and updates the single canonical `AgentState` (`docs/AGENT_STATE.md`).
- Executes five deterministic specialist agents sequentially before invoking the Groq-powered Resolution Agent.
- Returns structured, schema-validated recovery recommendations (never unstructured prose alone).
- Sends WhatsApp messages (sandbox/approved recipients only) and generates QR/rebooking links via valid application routes.

### 5.5 External Provider Boundary (M1)
- Centralises provider clients, timeouts, retries, rate-limit handling, and model fallback (`GROQ_PRIMARY_MODEL` -> `GROQ_FALLBACK_MODEL`).
- Reads secrets exclusively from environment variables via `app/config.py`.

---

## 6. End-to-End Data Flow

### 6.1 Operational Monitoring Flow
```text
OpenSky / Aviation / Weather Providers (M1/M3)
    -> Telemetry & Context Normalisation (UTC timestamps + data_source tag)
    -> SQLAlchemy Persistence (M3)
    -> Disruption Engine Threshold Check & Severity Classification (M4)
    -> Flask JSON REST API /api/v1/* (M4)
    -> api-client.js Fetch / Async Poll (M2)
    -> Dashboard KPIs, Chart.js, Leaflet Map & Operational Tables (M2)
```

### 6.2 Disruption Recovery Flow (Live or What-If Simulation)
```text
Operator Action in UI (e.g., Simulation Form / Trigger Recovery) (M2)
    -> POST /api/v1/simulations or /api/v1/pipeline/run (M4)
    -> Validation + Create Isolated Context (never overwrites live DB in simulation mode)
    -> Initialise Canonical AgentState (request_id, airport_code, flight, disruption)
    -> LangGraph Sequential Pipeline (M5):
         1. Flight Delay Agent  (deterministic)
         2. Passenger Agent     (deterministic)
         3. Gate Agent          (deterministic)
         4. Baggage Agent       (deterministic)
         5. Crew Agent          (deterministic)
         6. Resolution Agent    (Groq primary -> fallback -> structured recovery_plan)
    -> Persist Recovery Record / Audit Entry (M3 via M4) [skipped or tagged simulated for what-if]
    -> Optional Twilio WhatsApp / QR Link Generation (M5, approved test recipients only)
    -> Structured JSON Response -> UI Updates Pipeline Visualizer & Recovery Plan View (M2)
```

---

## 7. Integration Points & Dependencies

| From | To | Contract / Interface | Status |
| --- | --- | --- | --- |
| M2 Frontend | M4 Flask Backend | `docs/API_CONTRACTS.md` (`/api/v1/*` + HTML routes) | **Draft — pending M4 review** |
| M2 UI Templates | M4 Route Context | Jinja2 template variables (`active_page`, `airports`, `selected_airport`, `data_mode`, `current_user`) | **Draft — pending M4 review** |
| M4 Backend | M5 LangGraph | `docs/AGENT_STATE.md` canonical `AgentState` | **Draft — pending M4/M5/M6 review** |
| M5 Resolution Agent | M1 Groq Wrapper | Primary/fallback model invocation interface | Pending M1/M5 |
| M4 Backend | M3 Database & Telemetry | SQLAlchemy models & OpenSky normaliser | Pending M3/M4 |
| M5 Messaging | M4 Routes | Rebooking/QR URL route endpoints | Pending M4/M5 |
| M6 Deployment | Flask App | WSGI entry point + `PUBLIC_BASE_URL` + Ngrok | Pending M6 |

---

## 8. Cross-Cutting Error Handling & Observability

1. **Standard API Error Envelope** (see `docs/API_CONTRACTS.md`):
   ```json
   {
     "error": {
       "code": "FLIGHT_NOT_FOUND",
       "message": "No flight was found for the supplied ID",
       "details": null
     },
     "request_id": "req_01J..."
   }
   ```
2. **Frontend Resilience:**
   - Every async call in `api-client.js` enforces an explicit timeout (`AbortController`), captures HTTP 4xx/5xx and network failures, logs safe diagnostic context (no secrets), and renders inline error states, retry controls, or toast notifications.
   - When an endpoint returns `503`/`404` or is unreachable in preview/demo mode, the UI clearly switches that widget to `MOCK` or `UNAVAILABLE` mode rather than silently displaying stale or invented data as live.
3. **Graceful Degradation Matrix:**

| Failure Condition | Backend / Service Expectation | UI Behaviour (M2) |
| --- | --- | --- |
| OpenSky unreachable / rate-limited | M3 returns cached or mock telemetry with `data_source` set accordingly | Map displays `MOCK` / `CACHED` / `UNAVAILABLE` pill and last-updated IST timestamp |
| Groq primary model fails | M1/M5 falls back to `GROQ_FALLBACK_MODEL`; records `model_used` & warning in `errors` | Recovery panel displays fallback badge and any non-fatal warning |
| Both Groq models unavailable | M5 marks `execution_status: "failed"` or returns deterministic fallback tagged explicitly | Pipeline highlights Resolution Agent as `failed`; operator sees error summary |
| Simulation invalid input | M4 returns `400 VALIDATION_ERROR` | Simulation form highlights offending field(s) with inline validation message |
| Unauthorized session | M4 returns `401 UNAUTHORIZED` | Frontend displays sign-in required banner / redirect hook once M4 auth is live |
| Database / API offline | HTTP 500/503 or network error | Explicit error banner with retry button; optional user-toggleable mock preview |

---

## 9. Security & Data Truthfulness Baseline

- **Zero secrets in code or frontend:** Only `.env.example` variable names are documented in the repository. No API keys, tokens, or passwords may ever appear in HTML, JS, CSS, templates, or JSON fixtures.
- **No PII in mock fixtures:** Passenger manifests use synthetic placeholder names and masked contact strings (e.g., `+91-XXXX-XX0102`).
- **XSS prevention:** Jinja2 auto-escaping remains enabled; dynamic JS DOM rendering uses `textContent` / safe escaping helpers rather than unescaped `innerHTML` with untrusted API data.
- **CORS/CSRF readiness:** `api-client.js` supports attaching a CSRF token meta tag (`<meta name="csrf-token">`) once M4 configures Flask-WTF/session CSRF protection.

---

## 10. Open Architecture Decisions Requiring Team Review

- [ ] **M4:** Confirm final URL prefix (`/api/v1` vs `/api`), session/CSRF strategy, and Flask route names for all 10 M2 templates.
- [ ] **M4 + M5:** Confirm whether `POST /api/v1/pipeline/run` runs synchronously for demo simplicity or returns `202 Accepted` with polling on `GET /api/v1/pipeline/<request_id>`.
- [ ] **M3:** Confirm final database field names for flights, gates, baggage, crew, and passengers match `docs/API_CONTRACTS.md`.
- [ ] **M1:** Confirm selected aviation/weather providers and primary/fallback Groq model IDs.
- [ ] **M6:** Confirm pytest directory layout, CI checks, and Ngrok WSGI startup command.

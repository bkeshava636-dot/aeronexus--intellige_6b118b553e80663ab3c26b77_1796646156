# AeroNexus API Contracts (M2 Initial Proposals)

> **Ownership Notice:**
> - **M4 (`priyankaenja04`)** owns the authoritative Flask backend route and REST API implementation.
> - **M2 (`bangarunutana5`)** authored this initial contract draft as part of **Task 1.3** so the frontend (`api-client.js`), mock fixtures (`app/static/mock/`), and UI pages stay aligned with a single documented JSON schema.
> - **Status:** **PROPOSED — Pending M4, M5, and M6 review.** Do **NOT** assume backend endpoints are implemented until M4 confirms them.

---

## 1. Global API Conventions

- **Base Prefix:** `/api/v1` *(confirm with M4)*
- **Content Type:** `application/json; charset=utf-8`
- **Timestamps:** ISO-8601 UTC strings (e.g., `"2026-12-19T10:30:00Z"`). Display formatted in `Asia/Kolkata` (IST).
- **Airport Codes:** Explicit IATA codes: `HYD`, `BOM`, `VTZ`.
- **Data Source Label:** Every data payload **must** include `data_source` with one of:
  - `live` | `mock` | `simulated` | `cached` | `unavailable`
- **Standard Success Envelope (optional wrapper proposed for M4 review):**
  M2's `api-client.js` expects the exact payload structures below and preserves `request_id` and `data_source` whenever present.
- **Standard Error Envelope** (per `ANTIGRAVITY_PROJECT_GUIDE.md` Section 5):
  ```json
  {
    "error": {
      "code": "FLIGHT_NOT_FOUND",
      "message": "No flight was found for the supplied ID"
    }
  }
  ```

### Standard HTTP Status Codes

| Code | Meaning | Typical `error.code` |
| --- | --- | --- |
| `200` | Request succeeded | — |
| `201` | Simulation / record created | — |
| `400` | Invalid request / validation failure | `VALIDATION_ERROR` |
| `401` | Authentication required (when M4 auth enabled) | `UNAUTHORIZED` |
| `403` | Insufficient role/permission | `FORBIDDEN` |
| `404` | Resource not found | `FLIGHT_NOT_FOUND`, `RESOURCE_NOT_FOUND` |
| `429` | Upstream rate limit exceeded | `RATE_LIMITED` |
| `500` | Unexpected server error | `INTERNAL_ERROR` |
| `503` | Upstream service or DB unavailable | `SERVICE_UNAVAILABLE` |

---

## 2. HTML Page Routes (Flask Template Views)

M4 serves these HTML routes rendering M2-owned Jinja2 templates under `app/templates/`:

| Path | Template | Purpose | Status |
| --- | --- | --- | --- |
| `/` | `dashboard.html` | Main Airport Operations Command Centre | Proposed (M2 UI built) |
| `/flights` | `flights.html` | Flights monitoring table, filters & detail modal | Proposed (M2 UI built) |
| `/passengers` | `passengers.html` | Passengers & manifests view | Proposed (M2 UI built) |
| `/gates` | `gates.html` | Gates & stand allocation view | Proposed (M2 UI built) |
| `/baggage` | `baggage.html` | Baggage tracking & transfer risk view | Proposed (M2 UI built) |
| `/crew` | `crew.html` | Crew rosters & FDTL status view | Proposed (M2 UI built) |
| `/simulation` | `simulation.html` | What-if disruption simulation form & results | Proposed (M2 UI built) |
| `/pipeline` | `pipeline.html` | Six-agent LangGraph execution visualiser | Proposed (M2 UI built) |
| `/recovery` | `recovery.html` | Structured recovery plan viewer | Proposed (M2 UI built) |
| `/reports` | `reports.html` | Operational reports, charts & export entry points | Proposed (M2 UI built) |

> Authentication routes (`/login`, `/logout`, etc.) are owned entirely by **M4 (Task 3.1.2)** and are intentionally not created by M2.

---

## 3. REST API Endpoints (Proposed Contract)

All endpoints accept optional query parameter `?airport=HYD|BOM|VTZ|ALL`.

### 3.1 Health & System Status
- **`GET /api/v1/health`** *(Pending M4/M6)*
  ```json
  {
    "status": "ok",
    "service": "aeronexus",
    "data_mode": "mock",
    "timestamp_utc": "2026-12-19T10:30:00Z",
    "components": {
      "database": "mock",
      "telemetry": "mock",
      "llm_provider": "unavailable",
      "messaging": "not_configured"
    }
  }
  ```

### 3.2 Dashboard Overview
- **`GET /api/v1/dashboard/summary?airport=HYD`** *(Pending M4)*
  ```json
  {
    "airport_code": "HYD",
    "data_source": "mock",
    "updated_at_utc": "2026-12-19T10:30:00Z",
    "kpis": {
      "total_flights": 42,
      "on_time_flights": 31,
      "delayed_flights": 9,
      "cancelled_flights": 2,
      "active_disruptions": 6,
      "critical_disruptions": 1,
      "passengers_impacted": 1140,
      "at_risk_connections": 186,
      "gates_available": 14,
      "gates_total": 36,
      "recovery_progress_pct": 68,
      "avg_delay_minutes": 34
    },
    "operational_status": {
      "overall": "elevated",
      "weather": "Thunderstorm cells NE sector",
      "runway_status": "Normal (2 active)",
      "telemetry_source": "mock",
      "llm_status": "unavailable"
    },
    "charts": {
      "hourly_delays": {
        "labels": ["06:00", "08:00", "10:00", "12:00", "14:00", "16:00"],
        "on_time": [10, 12, 9, 11, 8, 9],
        "delayed": [1, 2, 4, 3, 5, 2],
        "cancelled": [0, 0, 1, 0, 1, 0]
      },
      "severity_breakdown": {
        "low": 2,
        "medium": 2,
        "high": 1,
        "critical": 1
      }
    },
    "alerts": [
      {
        "id": "ALT-001",
        "severity": "critical",
        "airport_code": "HYD",
        "flight_id": "AI202",
        "message": "Flight AI202 delayed 95 min — 42 connecting passengers at risk",
        "timestamp_utc": "2026-12-19T10:22:00Z",
        "data_source": "mock"
      }
    ]
  }
  ```

### 3.3 Airports & Flight Map
- **`GET /api/v1/flights?airport=HYD&status=&severity=&search=`** *(Pending M4/M3)*
  Response:
  ```json
  {
    "airport_code": "HYD",
    "data_source": "mock",
    "updated_at_utc": "2026-12-19T10:30:00Z",
    "airports": [
      { "code": "HYD", "name": "Hyderabad (RGIA)", "lat": 17.2403, "lng": 78.4294 }
    ],
    "items": [
      {
        "flight_id": "AI202",
        "airline": "Air India",
        "airport_code": "HYD",
        "origin": "HYD",
        "destination": "BOM",
        "status": "delayed",
        "delay_minutes": 95,
        "severity": "critical",
        "reason": "Weather disruption — convective activity",
        "gate": "A12",
        "terminal": "T1",
        "aircraft_type": "A320neo",
        "scheduled_departure_utc": "2026-12-19T10:45:00Z",
        "estimated_departure_utc": "2026-12-19T12:20:00Z",
        "passenger_count": 174,
        "connecting_passengers": 42,
        "lat": 17.62,
        "lng": 77.25,
        "heading": 292,
        "altitude_ft": 28000,
        "data_source": "mock"
      }
    ]
  }
  ```

### 3.4 Operational Resource Endpoints
All return `{ "airport_code": "...", "data_source": "...", "updated_at_utc": "...", "items": [...] }`:

- **`GET /api/v1/passengers?airport=&flight_id=&status=&search=`** *(Pending M4/M3)*
  Item fields: `passenger_id`, `pnr`, `name` (synthetic/masked), `flight_id`, `airport_code`, `seat`, `cabin_class`, `booking_status`, `connection_flight_id`, `connection_risk` (`none|low|medium|high`), `special_assistance`, `baggage_count`, `notification_status`, `contact_masked`, `data_source`.
- **`GET /api/v1/gates?airport=&terminal=&status=&search=`** *(Pending M4/M3)*
  Item fields: `gate_id`, `airport_code`, `terminal`, `stand_type`, `status` (`available|occupied|conflict|maintenance`), `assigned_flight_id`, `next_flight_id`, `turnaround_window`, `conflict_note`, `aircraft_capacity`, `data_source`.
- **`GET /api/v1/baggage?airport=&flight_id=&status=&search=`** *(Pending M4/M3)*
  Item fields: `bag_tag`, `passenger_id`, `pnr`, `flight_id`, `airport_code`, `weight_kg`, `bag_type` (`standard|transfer|priority|fragile`), `status` (`checked_in|sorted|loaded|at_risk|rerouted|hold|delayed`), `origin_belt`, `carousel`, `transfer_flight_id`, `last_scan_utc`, `data_source`.
- **`GET /api/v1/crew?airport=&role=&status=&search=`** *(Pending M4/M3)*
  Item fields: `crew_id`, `name`, `role` (`captain|first_officer|cabin_lead|cabin_crew|ground_ops`), `airport_code`, `assigned_flight_id`, `status` (`on_duty|standby|at_risk|rest_required|unavailable`), `duty_hours_used`, `duty_limit_hours`, `fdtl_risk` (`low|medium|high`), `qualification`, `base_airport`, `data_source`.

### 3.5 Disruption Simulation (What-If — Non-Destructive)
- **`POST /api/v1/simulations`** *(Pending M4 Task 2.2.3)*
  Request payload:
  ```json
  {
    "airport_code": "HYD",
    "flight_id": "AI202",
    "disruption_type": "delay",
    "delay_minutes": 90,
    "severity_override": null,
    "reason": "Simulated monsoon thunderstorm holding pattern",
    "include_agent_pipeline": true,
    "is_simulation": true
  }
  ```
  Response (`201 Created`):
  ```json
  {
    "simulation_id": "SIM-20261219-001",
    "is_simulation": true,
    "persisted_to_live_db": false,
    "data_source": "simulated",
    "flight_id": "AI202",
    "airport_code": "HYD",
    "classified_severity": "critical",
    "rule_triggered": "RULE_DELAY_GT_90_OR_CONN_RISK",
    "impact_summary": {
      "affected_passengers": 174,
      "at_risk_connections": 42,
      "knock_on_flights": ["AI205", "6E418"],
      "gate_conflict": true,
      "bags_at_risk": 58,
      "crew_fdtl_risk": true
    },
    "pipeline_request_id": "REQ-SIM-001",
    "created_at_utc": "2026-12-19T10:35:00Z"
  }
  ```
- **`POST /api/v1/simulations/reset`** *(Optional — pending M4)*: Clears active simulation view state without touching live records.

### 3.6 Six-Agent Pipeline Status
- **`GET /api/v1/pipeline/latest?airport=HYD`** *(Pending M4/M5)*
- **`GET /api/v1/pipeline/<request_id>`** *(Pending M4/M5)*
- **`POST /api/v1/pipeline/run`** *(Pending M4/M5)*
  Response mirrors the canonical `AgentState` documented in `docs/AGENT_STATE.md`.

### 3.7 Recovery Plan Display
- **`GET /api/v1/recovery/latest?airport=HYD`** *(Pending M4/M5)*
- **`GET /api/v1/recovery/<plan_id>`** *(Pending M4/M5)*
  Returns `{ "data_source": "...", "is_simulation": false, "flight": {...}, "disruption": {...}, "recovery_plan": {...}, "notifications": [...], "errors": [...] }` conforming to `docs/AGENT_STATE.md`.

### 3.8 Operational Reporting & Exports
- **`GET /api/v1/reports/summary?airport=ALL&range=24h`** *(Pending M4/M6)*
  Returns KPI rollups, disruption trends, airline/airport performance breakdown, passenger impact metrics, and recovery performance series.
- **`GET /api/v1/reports/export?format=csv|json&airport=ALL&range=24h`** *(Pending M4/M6 Task 5.3.4)*
  Streams downloadable CSV or JSON audit export. While unimplemented on the backend, M2's Reports page offers a clearly labelled **Client-Side Mock Export** fallback.

---

## 4. Integration Review Checklist

- [ ] **M4:** Approve/adjust endpoint paths, HTTP methods, and query parameters.
- [ ] **M4:** Confirm exact severity threshold rules for `low` / `medium` / `high` / `critical`.
- [ ] **M3:** Verify operational resource field names align with SQLAlchemy models in `docs/DATABASE_SCHEMA.md`.
- [ ] **M5:** Confirm `pipeline` and `recovery` payloads match the approved `AgentState`.
- [ ] **M6:** Confirm export formats and fields required for Deliverable 5 audit reporting.

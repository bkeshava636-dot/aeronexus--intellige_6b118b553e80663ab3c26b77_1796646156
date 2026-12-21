# AeroNexus Disruption Engine (Deliverable D2.2)

> **Owner:** **M4 (`priyankaenja04`)** — Subtasks `2.2.1`, `2.2.2`, `2.2.3`  
> **Module Package:** `app/services/disruption/`  
> **Unit Tests:** `tests/unit/test_disruption_engine.py`

---

## 1. Overview

The disruption engine implements deterministic, configurable Python logic to:

1. **Detect disruptions (`2.2.1`):** evaluate flight records (dict snapshots or M3 SQLAlchemy `Flight` models) against configurable thresholds and operational flags.
2. **Classify severity (`2.2.2`):** assign one of `none | low | medium | high | critical` with explicit rule IDs and human-readable rationale.
3. **Simulate what-if scenarios (`2.2.3`):** run isolated, non-destructive disruption simulations without overwriting live operational records.

All outputs preserve UTC timezone-aware timestamps (serialised as ISO-8601 `...Z`) and truthful `data_source` tags (`live | mock | simulated | cached | unavailable`).

---

## 2. Configurable Thresholds (Task 2.2.1)

Configured via `DisruptionThresholds` (`app/services/disruption/config.py`) or optional environment variables (all positive integers except ratio):

| Variable | Default | Meaning |
| --- | --- | --- |
| `DISRUPTION_DELAY_LOW_MINUTES` | `15` | Minimum delay to trigger a `low` disruption |
| `DISRUPTION_DELAY_MEDIUM_MINUTES` | `30` | Minimum delay for `medium` severity |
| `DISRUPTION_DELAY_HIGH_MINUTES` | `60` | Minimum delay for `high` severity |
| `DISRUPTION_DELAY_CRITICAL_MINUTES` | `90` | Minimum delay for `critical` severity |
| `DISRUPTION_CONNECTION_RISK_DELAY_MINUTES` | `45` | Delay threshold for connection-risk escalation |
| `DISRUPTION_CONNECTION_RISK_PAX_THRESHOLD` | `20` | Minimum connecting passengers for escalation |
| `DISRUPTION_GATE_CONFLICT_DELAY_MINUTES` | `60` | Simulation delay threshold flagging gate conflict |
| `DISRUPTION_CREW_FDTL_DELAY_MINUTES` | `75` | Simulation delay threshold flagging crew FDTL risk |
| `DISRUPTION_CREW_FDTL_WARNING_RATIO` | `0.85` | Duty-hours used/limit ratio triggering FDTL warning |
| `DISRUPTION_TURNAROUND_BUFFER_MINUTES` | `45` | Buffer added when identifying knock-on flights |
| `DISRUPTION_MAX_SIMULATION_DELAY_MINUTES` | `720` | Maximum allowed simulated delay |

Validation enforces `0 < low < medium < high < critical`, `0 < crew_fdtl_warning_ratio <= 1.0`, and `max_simulation_delay_minutes >= delay_critical_minutes`.

---

## 3. Severity Classification Rules (Task 2.2.2)

Evaluated deterministically in `app/services/disruption/severity.py`:

| Rule Triggered | Condition | Severity |
| --- | --- | --- |
| `MANUAL_SEVERITY_OVERRIDE` | Caller supplies valid `severity_override` | Override value |
| `RULE_FLIGHT_CANCELLED` | `disruption_type == "cancellation"` | `critical` |
| `RULE_FLIGHT_DIVERTED` | `disruption_type == "diversion"` | `critical` |
| `RULE_DELAY_GT_90_OR_CONN_RISK` | `delay >= 90` OR (`delay >= 60` + connection risk) OR (`delay >= 60` + FDTL risk) | `critical` |
| `RULE_DELAY_GTE_60` | `60 <= delay < 90` | `high` |
| `RULE_DELAY_GTE_30` | `30 <= delay < 60` | `medium` |
| `RULE_DELAY_GTE_15` | `15 <= delay < 30` | `low` |
| `RULE_CREW_SHORTAGE` / `RULE_TECHNICAL_ISSUE` | Non-delay type with delay `< 15` | `high` |
| `RULE_GATE_CONFLICT` / `RULE_WEATHER_DISRUPTION` | Non-delay type with delay `< 15` | `medium` |
| `RULE_ATC_HOLD` / `RULE_BAGGAGE_ISSUE` | Non-delay type with delay `< 15` | `low` |
| `RULE_WITHIN_THRESHOLD` | Delay `< 15` and no active operational flags | `none` |

Escalations:
- For `low` or `medium` base severity, active connection risk or gate conflict escalates severity by one tier (`*_ESCALATED`).
- Active `crew_fdtl_risk` or (`gate_conflict` + severe weather) escalates severity by one tier.

---

## 4. Non-Destructive What-If Simulation (Task 2.2.3)

`simulate_disruption(...)` in `app/services/disruption/simulator.py`:

- Accepts validated payloads matching `POST /api/v1/simulations` in `docs/API_CONTRACTS.md`.
- Rejects `is_simulation=False`, unsupported airports (only `HYD`, `BOM`, `VTZ`), unknown disruption types, out-of-range delays, and invalid overrides via `SimulationValidationError`.
- Always returns `is_simulation: true`, `persisted_to_live_db: false`, and `data_source: "simulated"`.
- Works in two modes:
  1. **Snapshot / mock mode:** supply a `flight` dict snapshot (no database required).
  2. **Read-only DB mode:** supply a SQLAlchemy `session` to inspect live/seeded `Flight`, `Gate`, `Baggage`, and `CrewMember` records without mutating them.
- Optional isolated persistence helpers (`persist_simulation_record` and `reset_simulations`) operate strictly on `is_simulation=True` rows in `disruptions` and `operational_history`, never modifying `flights` or live rows.

---

## 5. Integration Points

- **M1 (`app/services/providers/`):** Weather and aviation adapters are mounted on `create_app()` and consumed via `GET /api/v1/weather`, `GET /api/v1/schedules`, `GET /api/v1/providers/status`, `/api/v1/dashboard/summary`, and `POST /api/v1/disruptions/detect`. `derive_weather_severity()` maps weather snapshots deterministically into `low | medium | high | critical | None` for optional `weather_by_airport` input on `detect_disruptions_from_db()`.
- **M3 (`app/models/`):** Reads `Flight`, `Gate`, `Baggage`, `CrewMember`, and reuses `DATA_SOURCES`, `DISRUPTION_TYPES`, `DISRUPTION_SEVERITIES`, and UTC helpers directly (no duplicate models).
- **M4 Flask routes (D3.1):** Wired to `GET /api/v1/dashboard/summary`, `GET /api/v1/disruptions`, `POST /api/v1/disruptions/detect`, `POST /api/v1/simulations`, `POST /api/v1/simulations/reset`, `GET /api/v1/recovery/latest`, and `GET /api/v1/recovery/<plan_id>`.
- **M5 LangGraph pipeline (D3.2):** Both `DetectedDisruption.to_disruption_context()` and `SimulationResult.to_disruption_context()` emit the canonical `DisruptionContext` shape documented in `docs/AGENT_STATE.md`.

# AeroNexus Canonical `AgentState` & Six-Agent Workflow

> **Status:** **PROPOSED DRAFT v1.0** — Coordinated by **M2 (`bangarunutana5`)** under **Task 1.3.2**.
> **IMPORTANT:** Do **NOT** freeze or independently implement incompatible copies. Requires formal sign-off from:
> - **M4 (`priyankaenja04`)** — backend inputs, API serialization & simulation isolation
> - **M5 (`bhandarikashif120607`)** — LangGraph `TypedDict`/Pydantic implementation & node return shapes
> - **M6 (`Keshava B`)** — QA test assertions & audit export compatibility

---

## 1. Design Principles

1. **Single Canonical Schema:** All six LangGraph nodes read from and return partial updates to **one shared `AgentState`**. Specialist agents must not invent private state objects.
2. **Deterministic Specialists, LLM Resolution:**
   - Agents 1–5 (`Flight Delay`, `Passenger`, `Gate`, `Baggage`, `Crew`) use **deterministic Python rules**.
   - Agent 6 (`Resolution`) uses the **Groq primary/fallback LLM** (via M1's wrapper) to synthesise findings into a **structured, validated `recovery_plan`**.
3. **JSON-Serialisable:** Every field in `AgentState` must serialise cleanly to JSON so M4 can expose it via REST API, M6 can export it for audit records, and M2 can render it directly in the dashboard.
4. **Timezone Discipline:** All timestamps use timezone-aware **ISO-8601 UTC strings** (e.g., `2026-12-19T10:30:00Z`). The frontend converts display timestamps to `Asia/Kolkata` (IST).
5. **Truthful Source Attribution:** `data_sources` explicitly records whether each input/output came from `live`, `mock`, `simulated`, `cached`, or `unavailable`.

---

## 2. Six-Agent Sequential Execution Graph

```mermaid
flowchart LR
    INIT["Backend Trigger (M4)\nInitialise AgentState"] --> A1["1. Flight Delay Agent\n(Deterministic Python)"]
    A1 --> A2["2. Passenger Agent\n(Deterministic Python)"]
    A2 --> A3["3. Gate Agent\n(Deterministic Python)"]
    A3 --> A4["4. Baggage Agent\n(Deterministic Python)"]
    A4 --> A5["5. Crew Agent\n(Deterministic Python)"]
    A5 --> A6["6. Resolution Agent\n(Groq Primary/Fallback)"]
    A6 --> DONE["Structured Recovery Plan\n+ Execution Audit"]
```

### Agent Responsibilities Matrix

| Order | Agent Key | Display Name | Mode | Reads | Writes |
| --- | --- | --- | --- | --- | --- |
| 1 | `flight_delay_agent` | Flight Delay Agent | Deterministic Python | `flight`, `airport_context`, `disruption` | `flight_delay_findings`, `agent_statuses.flight_delay_agent`, `errors` |
| 2 | `passenger_agent` | Passenger Agent | Deterministic Python | `flight`, `disruption`, `flight_delay_findings` | `passenger_findings`, `agent_statuses.passenger_agent`, `errors` |
| 3 | `gate_agent` | Gate Agent | Deterministic Python | `flight`, `airport_context`, `disruption`, `flight_delay_findings` | `gate_findings`, `agent_statuses.gate_agent`, `errors` |
| 4 | `baggage_agent` | Baggage Agent | Deterministic Python | `flight`, `disruption`, `passenger_findings`, `gate_findings` | `baggage_findings`, `agent_statuses.baggage_agent`, `errors` |
| 5 | `crew_agent` | Crew Agent | Deterministic Python | `flight`, `airport_context`, `disruption`, `flight_delay_findings` | `crew_findings`, `agent_statuses.crew_agent`, `errors` |
| 6 | `resolution_agent` | Resolution Agent | Groq LLM (Primary + Fallback) | All 5 specialist findings + `disruption` + `airport_context` | `recovery_plan`, `notifications`, `agent_statuses.resolution_agent`, `errors` |

---

## 3. Canonical Typed Schema Proposal (Python Reference — NOT Implementation)

> This snippet is a **specification reference** for `docs/AGENT_STATE.md`. M5 will implement the executable module in `app/services/agents/state.py` after M4, M5, and M6 approve the field names below.

```python
from typing import Literal, Optional, TypedDict, List, Dict, Any

DataSource = Literal["live", "mock", "simulated", "cached", "unavailable"]
AirportCode = Literal["HYD", "BOM", "VTZ"]
SeverityLevel = Literal["low", "medium", "high", "critical"]
ExecutionStatus = Literal["pending", "running", "completed", "failed", "partial"]
AgentRunStatus = Literal["pending", "running", "completed", "failed", "skipped"]


class ErrorEntry(TypedDict):
    agent: str                      # e.g., "resolution_agent" or "gate_agent"
    code: str                       # e.g., "GROQ_PRIMARY_TIMEOUT", "GATE_DATA_MISSING"
    message: str
    severity: Literal["warning", "error", "critical"]
    recoverable: bool
    timestamp_utc: str              # ISO-8601 UTC


class AgentExecutionMeta(TypedDict):
    agent_id: str
    display_name: str
    status: AgentRunStatus
    started_at_utc: Optional[str]
    completed_at_utc: Optional[str]
    duration_ms: Optional[int]
    mode: Literal["deterministic", "llm"]
    summary: Optional[str]
    error_message: Optional[str]


class FlightSnapshot(TypedDict):
    flight_id: str                  # Stable ID, e.g. "AI202"
    airline: str                    # e.g. "Air India"
    origin: AirportCode | str
    destination: AirportCode | str
    aircraft_type: str              # e.g. "A320neo"
    icao24: Optional[str]           # OpenSky identifier if available
    gate_current: Optional[str]     # e.g. "A12"
    terminal: Optional[str]         # e.g. "T1"
    scheduled_departure_utc: str
    estimated_departure_utc: Optional[str]
    scheduled_arrival_utc: Optional[str]
    status: str                     # scheduled | boarding | delayed | cancelled | departed | landed
    delay_minutes: int
    passenger_count: int
    data_source: DataSource


class DisruptionContext(TypedDict):
    disruption_id: str
    flight_id: str
    airport_code: AirportCode
    disruption_type: str            # delay | cancellation | gate_conflict | weather | crew_shortage | technical
    severity: SeverityLevel
    delay_minutes: int
    reason: str
    is_simulation: bool             # True for manual what-if runs; never overwrites live DB
    detected_at_utc: str
    rule_triggered: Optional[str]   # Deterministic rule identifier from M4
    data_source: DataSource


class AirportContext(TypedDict):
    airport_code: AirportCode
    airport_name: str
    timezone: str                   # "Asia/Kolkata"
    weather_summary: Optional[str]
    weather_severity: Optional[SeverityLevel]
    active_runways: Optional[int]
    available_gates: List[str]
    standby_crew_count: int
    congestion_level: Literal["low", "moderate", "high"]
    data_source: DataSource


class FlightDelayFindings(TypedDict):
    delay_minutes: int
    delay_category: str             # minor | moderate | major | cancellation
    knock_on_flight_ids: List[str]
    turnaround_breach: bool
    curfew_risk: bool
    recommended_buffer_minutes: int
    rationale: str


class PassengerFindings(TypedDict):
    total_passengers: int
    connecting_passengers: int
    at_risk_connections: int
    priority_passengers: int        # PRM, unaccompanied minors, VIP, medical
    rebooking_required_count: int
    meal_voucher_eligible: int
    hotel_eligible: int
    notification_candidates: int
    rationale: str


class GateFindings(TypedDict):
    current_gate: Optional[str]
    gate_conflict_detected: bool
    conflicting_flight_ids: List[str]
    recommended_gate: Optional[str]
    alternative_gates: List[str]
    gate_compatibility_notes: str
    rationale: str


class BaggageFindings(TypedDict):
    total_bags: int
    transfer_bags: int
    at_risk_bags: int
    reroute_required_count: int
    hold_action_required: bool
    carousel_impact: Optional[str]
    rationale: str


class CrewFindings(TypedDict):
    crew_flight_duty_risk: bool     # FDTL / max duty limit risk
    affected_crew_ids: List[str]
    standby_crew_available: bool
    proposed_replacement_crew_ids: List[str]
    estimated_crew_ready_minutes: int
    rationale: str


class RecoveryAction(TypedDict):
    action_id: str
    category: Literal["flight", "passenger", "gate", "baggage", "crew", "communication"]
    priority: Literal["P1", "P2", "P3"]
    title: str
    description: str
    owner_team: str
    target_resource: Optional[str]  # e.g., "Gate B04", "Crew Set C-12"
    eta_minutes: Optional[int]
    status: Literal["proposed", "approved", "in_progress", "completed", "rejected"]


class RecoveryPlan(TypedDict):
    plan_id: str
    summary: str
    severity: SeverityLevel
    estimated_recovery_minutes: int
    confidence_score: Optional[float]  # 0.0–1.0; None if unavailable
    actions: List[RecoveryAction]
    gate_change: Optional[Dict[str, Optional[str]]]   # {"from": "A12", "to": "B04"}
    passenger_impact_summary: str
    crew_impact_summary: str
    baggage_impact_summary: str
    model_used: Optional[str]       # e.g. Groq primary or fallback model ID
    fallback_triggered: bool
    is_mock: bool                   # Must be True for UI mock fixtures
    generated_at_utc: str
    approval_status: Literal["pending_review", "approved", "executed", "rejected"]


class NotificationRecord(TypedDict):
    notification_id: str
    channel: Literal["whatsapp", "dashboard", "email_placeholder"]
    recipient_masked: str           # Never store raw PII in logs/UI mocks
    template_type: str              # delay_alert | gate_change | rebooking_link | qr_checkin
    status: Literal["queued", "sent", "failed", "simulated", "not_configured"]
    rebooking_url: Optional[str]
    qr_checkin_url: Optional[str]
    timestamp_utc: str


class AgentState(TypedDict):
    # Identity & context (required from M4)
    request_id: str
    airport_code: AirportCode
    flight: FlightSnapshot
    airport_context: AirportContext
    disruption: DisruptionContext

    # Specialist agent deterministic outputs (M5)
    flight_delay_findings: Optional[FlightDelayFindings]
    passenger_findings: Optional[PassengerFindings]
    gate_findings: Optional[GateFindings]
    baggage_findings: Optional[BaggageFindings]
    crew_findings: Optional[CrewFindings]

    # Synthesis & communication (M5)
    recovery_plan: Optional[RecoveryPlan]
    notifications: List[NotificationRecord]

    # Execution tracking, truthfulness & errors (shared)
    execution_status: ExecutionStatus
    agent_statuses: Dict[str, AgentExecutionMeta]
    errors: List[ErrorEntry]
    data_sources: Dict[str, DataSource]
    started_at_utc: str
    updated_at_utc: str
    completed_at_utc: Optional[str]
```

---

## 4. Mapping to Minimum Guide Fields

Verifies every conceptual field required by Section 5 of `ANTIGRAVITY_PROJECT_GUIDE.md`:

- [x] `request_id`
- [x] `airport_code`
- [x] `flight`
- [x] `airport_context`
- [x] `disruption`
- [x] `flight_delay_findings`
- [x] `passenger_findings`
- [x] `gate_findings`
- [x] `baggage_findings`
- [x] `crew_findings`
- [x] `recovery_plan`
- [x] `notifications`
- [x] `errors`
- [x] `data_sources`
- [x] `execution_status`
- [x] Extended metadata for M2 visualization & M6 audit: `agent_statuses`, `started_at_utc`, `updated_at_utc`, `completed_at_utc`

---

## 5. How the M2 Frontend Visualises `AgentState`

- **Pipeline View (`/pipeline`)** reads `execution_status`, `agent_statuses`, `started_at_utc`, `completed_at_utc`, and each `*_findings` object to display node status (`pending`, `running`, `completed`, `failed`), duration in `ms`, mode badge (`Deterministic` vs `Groq LLM`), and structured JSON/card inspection drawers.
- **Recovery Plan View (`/recovery`)** reads `recovery_plan`, `disruption`, `flight`, `passenger_findings`, `gate_findings`, `baggage_findings`, `crew_findings`, `notifications`, and `errors` — rendering a clear `MOCK` or `SIMULATED` banner whenever `recovery_plan.is_mock` or `disruption.is_simulation` is `true`.

---

## 6. Decisions Requiring M4, M5 & M6 Review (Do NOT Freeze Yet)

| Decision ID | Question | Reviewers Required | Status |
| --- | --- | --- | --- |
| `AS-01` | Should `AgentState` be implemented with `TypedDict` (LangGraph native) or Pydantic v2 `BaseModel` with `model_dump()`? | M5, M4 | **Open** |
| `AS-02` | Confirm exact enum strings for `delay_category`, `disruption_type`, and `severity` (align with M4 Task 2.2.2 rules). | M4, M5, M6 | **Open** |
| `AS-03` | Confirm `recovery_plan.confidence_score` calculation rules — should it be omitted (`None`) if Groq cannot justify a calibrated score? | M5, M6 | **Open** |
| `AS-04` | Confirm what `notifications` stores when Twilio is in sandbox/unconfigured mode (`simulated` vs `not_configured`). | M5, M1, M6 | **Open** |
| `AS-05` | Confirm whether partial specialist failure halts the graph or lets Resolution Agent proceed with `execution_status: "partial"`. | M5, M4 | **Open** |
| `AS-06` | Confirm audit export schema fields required by M6 under Task 5.3.4. | M6, M4 | **Open** |

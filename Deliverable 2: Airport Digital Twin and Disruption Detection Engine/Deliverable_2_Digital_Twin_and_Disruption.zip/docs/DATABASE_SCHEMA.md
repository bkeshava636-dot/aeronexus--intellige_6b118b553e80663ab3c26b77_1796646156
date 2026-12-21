# AeroNexus Operational Database Schema

> **Owner:** **M3 (`sandhyamadhuri09`)** — Deliverable **D2.1** (Subtasks `2.1.1`–`2.1.4`)  
> **ORM:** SQLAlchemy 2.x (`app/models/`)  
> **Default Local Database:** `sqlite:///aeronexus_local.db` (configurable via `DATABASE_URL`)  
> **Timestamps:** Stored in **UTC** via custom `UTCDateTime` type; returned as timezone-aware UTC `datetime` objects and serialized as ISO-8601 `...Z` strings.

---

## 1. Entity-Relationship Overview

```mermaid
erDiagram
    airports ||--o{ flights : "airport / origin / destination"
    airports ||--o{ gates : "hosts"
    airports ||--o{ baggage : "handles"
    airports ||--o{ crew_members : "station / base"
    airports ||--o{ disruptions : "experiences"
    airports ||--o{ recovery_plans : "owns"
    airports ||--o{ operational_history : "logs"

    gates ||--o{ flights : "assigned_to"

    passengers ||--o{ bookings : "holds"
    passengers ||--o{ baggage : "checks"
    passengers ||--o{ notification_records : "receives"

    flights ||--o{ bookings : "primary / connection"
    flights ||--o{ baggage : "primary / transfer"
    flights ||--o{ crew_members : "staffed_by"
    flights ||--o{ disruptions : "affected_by"
    flights ||--o{ operational_history : "references"

    bookings ||--o{ baggage : "links"
    bookings ||--o{ notification_records : "triggers"

    disruptions ||--o{ recovery_plans : "generates"
    disruptions ||--o{ notification_records : "notifies"
    disruptions ||--o{ operational_history : "records"

    recovery_plans ||--o{ operational_history : "tracks"
```

---

## 2. Subtask-to-Model Mapping

| Subtask | Module | Tables / Models |
| --- | --- | --- |
| **2.1.1** Airport & Flight | `app/models/airport.py` | `airports` (`Airport`), `flights` (`Flight`) |
| **2.1.2** Passenger & Booking | `app/models/passenger.py` | `passengers` (`Passenger`), `bookings` (`Booking`), `notification_records` (`NotificationRecord`) |
| **2.1.3** Gate, Baggage & Crew | `app/models/operations.py` | `gates` (`Gate`), `baggage` (`Baggage`), `crew_members` (`CrewMember`) |
| **2.1.4** Disruption & Recovery | `app/models/disruption.py` | `disruptions` (`Disruption`), `recovery_plans` (`RecoveryPlan`), `operational_history` (`OperationalHistory`) |
| Shared Base | `app/models/base.py` | `Base`, `UTCDateTime`, `DATA_SOURCES`, `create_db_engine`, `create_session_factory`, `init_db` |

---

## 3. Shared Data Integrity & Safety Rules

1. **Foreign Keys Enforced on SQLite:** `create_db_engine()` enables `PRAGMA foreign_keys=ON` on every SQLite connection.
2. **Explicit `data_source` Labeling:** All operational tables enforce:
   ```text
   data_source IN ('live', 'mock', 'simulated', 'cached', 'unavailable')
   ```
3. **Simulation Isolation:** `disruptions`, `recovery_plans`, `notification_records`, and `operational_history` carry an indexed `is_simulation` boolean flag (default `False`). What-if simulations must never silently overwrite live operational rows.
4. **No Real PII:** `passengers.contact_masked` and `notification_records.recipient_masked` store masked synthetic contact values only (e.g., `+91-XXXX-XX0102`).
5. **UTC Consistency:** All `*_utc` columns use `UTCDateTime` so SQLite round-trips always return timezone-aware UTC `datetime` objects.
6. **API Contract Alignment:** Every model exposes `.to_dict()` outputting field names aligned with `docs/API_CONTRACTS.md` (e.g., `flight_id`, `airport_code`, `origin`, `destination`, `pnr`, `gate_id`, `bag_tag`, `crew_id`, `data_source`).

---

## 4. Table Definitions

### 4.1 `airports` (`Airport`)
- `code` (`VARCHAR(3)`, PK): IATA code (`HYD`, `BOM`, `VTZ`).
- `icao_code` (`VARCHAR(4)`, UNIQUE, NOT NULL): `VOHS`, `VABB`, `VOVZ`.
- `name`, `city`, `country` (default `'India'`), `timezone` (default `'Asia/Kolkata'`).
- `latitude`, `longitude` (`FLOAT`, NOT NULL).
- `runway_count` (`INTEGER`, default `1`), `runway_status` (`VARCHAR(80)`, default `'normal'`).
- `created_at_utc`, `updated_at_utc` (`UTCDateTime`).

### 4.2 `flights` (`Flight`)
- `id` (`INTEGER`, PK), `flight_id` (`VARCHAR(20)`, UNIQUE, INDEX), `flight_number` (`VARCHAR(20)`, INDEX), `airline`.
- `airport_code`, `origin_code`, `destination_code` (FK → `airports.code`).
- `aircraft_type`, `aircraft_registration`, `icao24` (INDEX — links to OpenSky telemetry).
- `terminal`, `gate_id` (FK → `gates.id`, `ON DELETE SET NULL`).
- `scheduled_departure_utc`, `estimated_departure_utc`, `actual_departure_utc`.
- `scheduled_arrival_utc`, `estimated_arrival_utc`, `actual_arrival_utc`.
- `status`: CHECK `scheduled | on_time | boarding | departed | in_air | landed | delayed | cancelled | diverted`.
- `delay_minutes` (CHECK `>= 0`), `severity`: CHECK `none | low | medium | high | critical`, `reason`.
- `passenger_count` (CHECK `>= 0`), `connecting_passengers` (CHECK `>= 0`).
- Telemetry fields: `latitude`, `longitude`, `heading`, `altitude_ft`.
- `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.3 `passengers` (`Passenger`)
- `id` (`INTEGER`, PK), `passenger_id` (`VARCHAR(32)`, UNIQUE, INDEX).
- `full_name`, `contact_masked`, `preferred_channel` (CHECK `whatsapp | sms | email | app | none`).
- `whatsapp_opt_in` (`BOOLEAN`, default `False`), `special_assistance`, `loyalty_tier`.
- `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.4 `bookings` (`Booking`)
- `id` (`INTEGER`, PK), `pnr` (`VARCHAR(12)`, UNIQUE, INDEX).
- `passenger_id` (FK → `passengers.id`, `ON DELETE CASCADE`).
- `flight_id` (FK → `flights.id`, NOT NULL).
- `connection_flight_id` (FK → `flights.id`, nullable).
- `seat`, `cabin_class` (CHECK `economy | premium_economy | business | first`).
- `booking_status` (CHECK `confirmed | checked_in | boarded | completed | rebooked | standby | missed_connection | cancelled`).
- `travel_status` (CHECK `booked | at_airport | in_transit | arrived | delayed | disrupted | rebooked | cancelled`).
- `connection_risk` (CHECK `none | low | medium | high`).
- `qr_checkin_token` (UNIQUE, nullable), `rebooking_token` (UNIQUE, nullable).
- `notification_status` (CHECK `not_sent | queued | sent | delivered | failed | skipped | mock_sent`).
- `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.5 `notification_records` (`NotificationRecord`)
- `id` (`INTEGER`, PK), `notification_id` (`VARCHAR(40)`, UNIQUE, INDEX).
- `passenger_id` (FK → `passengers.id`, `ON DELETE CASCADE`).
- `booking_id` (FK → `bookings.id`, `ON DELETE SET NULL`), `disruption_id` (FK → `disruptions.id`, `ON DELETE SET NULL`).
- `channel`, `recipient_masked`, `template_name`, `message_preview`, `status`.
- `provider_message_id`, `qr_url`, `rebooking_url`, `error_message`.
- `is_simulation` (`BOOLEAN`, INDEX), `sent_at_utc`, `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.6 `gates` (`Gate`)
- `id` (`INTEGER`, PK), `gate_code` (`VARCHAR(16)`), `airport_code` (FK → `airports.code`).
- UNIQUE(`airport_code`, `gate_code`).
- `terminal`, `stand_type` (CHECK `contact | remote | domestic | international | widebody`).
- `aircraft_capacity` (CHECK `> 0`), `status` (CHECK `available | occupied | conflict | maintenance`).
- `next_flight_code`, `turnaround_window`, `conflict_note`.
- `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.7 `baggage` (`Baggage`)
- `id` (`INTEGER`, PK), `bag_tag` (`VARCHAR(24)`, UNIQUE, INDEX).
- `passenger_id` (FK → `passengers.id`), `booking_id` (FK → `bookings.id`, `ON DELETE SET NULL`).
- `flight_id` (FK → `flights.id`), `transfer_flight_id` (FK → `flights.id`, nullable).
- `airport_code` (FK → `airports.code`).
- `weight_kg` (CHECK `>= 0`), `bag_type` (CHECK `standard | transfer | priority | fragile`).
- `status` (CHECK `checked_in | sorted | loaded | at_risk | rerouted | hold | delayed`).
- `origin_belt`, `carousel`, `last_scan_utc`.
- `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.8 `crew_members` (`CrewMember`)
- `id` (`INTEGER`, PK), `crew_id` (`VARCHAR(24)`, UNIQUE, INDEX), `name`.
- `role` (CHECK `captain | first_officer | cabin_lead | cabin_crew | ground_ops`).
- `airport_code`, `base_airport_code` (FK → `airports.code`).
- `assigned_flight_id` (FK → `flights.id`, `ON DELETE SET NULL`).
- `status` (CHECK `on_duty | standby | at_risk | rest_required | unavailable`).
- `duty_hours_used` (CHECK `>= 0`), `duty_limit_hours` (CHECK `> 0`), `fdtl_risk` (CHECK `low | medium | high`).
- `qualification`, `roster_shift_start_utc`, `roster_shift_end_utc`, `is_available`.
- `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.9 `disruptions` (`Disruption`)
- `id` (`INTEGER`, PK), `disruption_id` (`VARCHAR(40)`, UNIQUE, INDEX).
- `airport_code` (FK → `airports.code`), `flight_id` (FK → `flights.id`).
- `disruption_type` (CHECK `delay | cancellation | gate_conflict | baggage_issue | crew_shortage | weather | atc_hold | technical | diversion`).
- `severity` (CHECK `low | medium | high | critical`), `delay_minutes` (CHECK `>= 0`).
- `root_cause`, `rule_triggered`, `status` (CHECK `detected | analyzing | plan_ready | in_progress | resolved | dismissed`).
- `is_simulation` (`BOOLEAN`, INDEX), `detected_at_utc`, `resolved_at_utc`.
- `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.10 `recovery_plans` (`RecoveryPlan`)
- `id` (`INTEGER`, PK), `plan_id` (`VARCHAR(40)`, UNIQUE, INDEX), `request_id` (INDEX, nullable).
- `disruption_id` (FK → `disruptions.id`, `ON DELETE CASCADE`), `airport_code` (FK → `airports.code`).
- `status` (CHECK `proposed | approved | executing | completed | rejected | failed`).
- `summary` (`TEXT`), `priority_actions` (`JSON`), `agent_findings` (`JSON`).
- `model_used`, `used_fallback_model`, `estimated_recovery_minutes`.
- `passengers_impacted` (CHECK `>= 0`), `at_risk_connections` (CHECK `>= 0`).
- `is_simulation` (`BOOLEAN`, INDEX), `approved_by`, `approved_at_utc`.
- `data_source`, `created_at_utc`, `updated_at_utc`.

### 4.11 `operational_history` (`OperationalHistory`)
- `id` (`INTEGER`, PK), `event_id` (`VARCHAR(40)`, UNIQUE, INDEX).
- `airport_code` (FK → `airports.code`).
- `flight_id` (FK → `flights.id`, `ON DELETE SET NULL`), `disruption_id` (FK → `disruptions.id`, `ON DELETE SET NULL`), `recovery_plan_id` (FK → `recovery_plans.id`, `ON DELETE SET NULL`).
- `event_type` (INDEX), `actor`, `description`, `details_json` (`JSON`).
- `is_simulation` (`BOOLEAN`, INDEX), `occurred_at_utc` (INDEX), `data_source`, `created_at_utc`.

---

## 5. Initialisation & Seeding

Run from the repository root:

```powershell
python scripts/init_db.py
```

The script reads `DATABASE_URL` via `app/config.py`, creates all tables, and idempotently seeds **synthetic mock** records (`data_source='mock'`) for `HYD`, `BOM`, and `VTZ`.

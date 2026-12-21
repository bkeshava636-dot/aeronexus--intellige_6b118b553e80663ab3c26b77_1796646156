"""Unit tests for the AeroNexus Airport Disruption Engine (Deliverable D2.2 — M4)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.models import (
    Disruption,
    Flight,
    OperationalHistory,
    create_db_engine,
    create_session_factory,
    init_db,
)
from app.services.disruption import (
    DisruptionThresholds,
    SimulationValidationError,
    classify_severity,
    compute_delay_minutes,
    detect_disruptions,
    detect_disruptions_from_db,
    detect_flight_disruption,
    load_disruption_thresholds,
    parse_simulation_request,
    persist_simulation_record,
    reset_simulations,
    simulate_disruption,
)
from scripts.init_db import seed_database


@pytest.fixture()
def seeded_session():
    """Provide an isolated in-memory SQLite database seeded with HYD/BOM/VTZ mock data."""
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    factory = create_session_factory(engine)
    with factory() as session:
        seed_database(session)
        yield session
    engine.dispose()


def _sample_flight(**overrides):
    sched = datetime(2026, 12, 20, 10, 45, 0, tzinfo=timezone.utc)
    base = {
        "flight_id": "AI202",
        "airline": "Air India",
        "airport_code": "HYD",
        "origin": "HYD",
        "destination": "BOM",
        "status": "delayed",
        "delay_minutes": 0,
        "scheduled_departure_utc": sched.isoformat().replace("+00:00", "Z"),
        "estimated_departure_utc": sched.isoformat().replace("+00:00", "Z"),
        "passenger_count": 174,
        "connecting_passengers": 42,
        "data_source": "mock",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Task 2.2.1 — Configurable thresholds & detection
# ---------------------------------------------------------------------------


def test_load_disruption_thresholds_from_env():
    cfg = load_disruption_thresholds(
        {
            "DISRUPTION_DELAY_LOW_MINUTES": "20",
            "DISRUPTION_DELAY_MEDIUM_MINUTES": "40",
            "DISRUPTION_DELAY_HIGH_MINUTES": "70",
            "DISRUPTION_DELAY_CRITICAL_MINUTES": "100",
            "DISRUPTION_CREW_FDTL_WARNING_RATIO": "0.9",
        }
    )
    assert cfg.delay_low_minutes == 20
    assert cfg.delay_medium_minutes == 40
    assert cfg.delay_high_minutes == 70
    assert cfg.delay_critical_minutes == 100
    assert cfg.crew_fdtl_warning_ratio == 0.9


def test_invalid_threshold_order_raises():
    with pytest.raises(ValueError):
        DisruptionThresholds(
            delay_low_minutes=30,
            delay_medium_minutes=25,
            delay_high_minutes=60,
            delay_critical_minutes=90,
        )


def test_invalid_env_threshold_raises():
    with pytest.raises(ValueError, match="DISRUPTION_DELAY_LOW_MINUTES"):
        load_disruption_thresholds({"DISRUPTION_DELAY_LOW_MINUTES": "not-a-number"})


def test_compute_delay_minutes_handles_explicit_and_utc_timestamps():
    sched = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    est = sched + timedelta(minutes=52)
    assert (
        compute_delay_minutes(
            _sample_flight(
                delay_minutes=0,
                scheduled_departure_utc=sched.isoformat().replace("+00:00", "Z"),
                estimated_departure_utc=est.isoformat().replace("+00:00", "Z"),
            )
        )
        == 52
    )
    assert compute_delay_minutes(_sample_flight(delay_minutes=-5)) == 0
    assert compute_delay_minutes(_sample_flight(delay_minutes=75)) == 75


def test_detect_flight_disruption_respects_threshold_and_preserves_source():
    on_time = _sample_flight(status="on_time", delay_minutes=14, data_source="live")
    assert detect_flight_disruption(on_time) is None

    minor = _sample_flight(status="delayed", delay_minutes=15, data_source="live")
    result = detect_flight_disruption(minor)
    assert result is not None
    assert result.disruption_type == "delay"
    assert result.severity == "low"
    assert result.data_source == "live"
    assert result.rule_triggered == "RULE_DELAY_GTE_15"

    ctx = result.to_disruption_context()
    for key in (
        "disruption_id",
        "flight_id",
        "airport_code",
        "disruption_type",
        "severity",
        "delay_minutes",
        "reason",
        "is_simulation",
        "detected_at_utc",
        "rule_triggered",
        "data_source",
    ):
        assert key in ctx


def test_detect_flight_disruption_custom_threshold():
    custom = DisruptionThresholds(
        delay_low_minutes=25,
        delay_medium_minutes=50,
        delay_high_minutes=80,
        delay_critical_minutes=120,
    )
    assert detect_flight_disruption(_sample_flight(delay_minutes=20), thresholds=custom) is None
    detected = detect_flight_disruption(_sample_flight(delay_minutes=25), thresholds=custom)
    assert detected is not None
    assert detected.severity == "low"


def test_detect_flight_disruption_cancellation_and_diversion():
    cancelled = detect_flight_disruption(
        _sample_flight(status="cancelled", delay_minutes=0, reason="Runway closure")
    )
    assert cancelled is not None
    assert cancelled.disruption_type == "cancellation"
    assert cancelled.severity == "critical"
    assert cancelled.rule_triggered == "RULE_FLIGHT_CANCELLED"

    diverted = detect_flight_disruption(_sample_flight(status="diverted", delay_minutes=40))
    assert diverted is not None
    assert diverted.disruption_type == "diversion"
    assert diverted.severity == "critical"
    assert diverted.rule_triggered == "RULE_FLIGHT_DIVERTED"


def test_detect_flight_disruption_operational_flags_without_delay():
    gate_hit = detect_flight_disruption(
        _sample_flight(status="on_time", delay_minutes=0),
        context={"gate_conflict": True},
    )
    assert gate_hit is not None
    assert gate_hit.disruption_type == "gate_conflict"
    assert gate_hit.severity == "medium"

    crew_hit = detect_flight_disruption(
        _sample_flight(status="on_time", delay_minutes=0),
        context={"crew_fdtl_risk": True},
    )
    assert crew_hit is not None
    assert crew_hit.disruption_type == "crew_shortage"
    assert crew_hit.severity == "high"


def test_detect_disruptions_sorts_by_severity_then_delay():
    flights = [
        _sample_flight(flight_id="UK512", airport_code="VTZ", delay_minutes=20, connecting_passengers=5),
        _sample_flight(flight_id="6E418", airport_code="BOM", status="on_time", delay_minutes=0),
        _sample_flight(flight_id="AI202", airport_code="HYD", delay_minutes=95, connecting_passengers=42),
        _sample_flight(flight_id="6E615", airport_code="BOM", delay_minutes=65, connecting_passengers=5),
    ]
    results = detect_disruptions(flights)
    assert [r.flight_id for r in results] == ["AI202", "6E615", "UK512"]
    assert [r.severity for r in results] == ["critical", "high", "low"]


def test_detect_disruptions_from_db_is_read_only(seeded_session):
    before_count = seeded_session.query(Disruption).count()
    results = detect_disruptions_from_db(seeded_session)
    after_count = seeded_session.query(Disruption).count()

    assert before_count == after_count == 1
    assert [r.flight_id for r in results] == ["AI202", "UK512"]
    ai202 = results[0]
    assert ai202.severity == "critical"
    assert ai202.context_flags["gate_conflict"] is True
    assert ai202.context_flags["crew_fdtl_risk"] is True
    assert ai202.context_flags["bags_at_risk"] == 1
    assert ai202.data_source == "mock"

    hyd_only = detect_disruptions_from_db(seeded_session, airport_code="HYD")
    assert [r.flight_id for r in hyd_only] == ["AI202"]


# ---------------------------------------------------------------------------
# Task 2.2.2 — Severity classification rules
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("disruption_type", "delay", "conn_pax", "expected_severity", "expected_rule"),
    [
        ("delay", 0, 0, "none", "RULE_WITHIN_THRESHOLD"),
        ("delay", 14, 0, "none", "RULE_WITHIN_THRESHOLD"),
        ("delay", 15, 0, "low", "RULE_DELAY_GTE_15"),
        ("delay", 30, 0, "medium", "RULE_DELAY_GTE_30"),
        ("delay", 60, 0, "high", "RULE_DELAY_GTE_60"),
        ("delay", 60, 25, "critical", "RULE_DELAY_GT_90_OR_CONN_RISK"),
        ("delay", 90, 0, "critical", "RULE_DELAY_GT_90_OR_CONN_RISK"),
        ("cancellation", 0, 0, "critical", "RULE_FLIGHT_CANCELLED"),
        ("diversion", 0, 0, "critical", "RULE_FLIGHT_DIVERTED"),
        ("crew_shortage", 0, 0, "high", "RULE_CREW_SHORTAGE"),
        ("gate_conflict", 0, 0, "medium", "RULE_GATE_CONFLICT"),
        ("baggage_issue", 0, 0, "low", "RULE_BAGGAGE_ISSUE"),
        ("weather", 0, 0, "medium", "RULE_WEATHER_DISRUPTION"),
        ("technical", 0, 0, "high", "RULE_TECHNICAL_ISSUE"),
        ("atc_hold", 0, 0, "low", "RULE_ATC_HOLD"),
    ],
)
def test_classify_severity_matrix(
    disruption_type, delay, conn_pax, expected_severity, expected_rule
):
    result = classify_severity(
        disruption_type=disruption_type,
        delay_minutes=delay,
        connecting_passengers=conn_pax,
    )
    assert result.severity == expected_severity
    assert result.rule_triggered == expected_rule


def test_classify_severity_escalates_on_compound_risks():
    escalated = classify_severity(
        disruption_type="delay",
        delay_minutes=35,
        gate_conflict=True,
    )
    assert escalated.severity == "high"
    assert escalated.rule_triggered == "RULE_DELAY_GTE_30_ESCALATED"

    fdtl_escalated = classify_severity(
        disruption_type="delay",
        delay_minutes=65,
        crew_fdtl_risk=True,
    )
    assert fdtl_escalated.severity == "critical"
    assert fdtl_escalated.rule_triggered == "RULE_DELAY_GT_90_OR_CONN_RISK"


def test_classify_severity_manual_override_and_validation():
    override = classify_severity(
        disruption_type="delay",
        delay_minutes=20,
        severity_override="high",
    )
    assert override.severity == "high"
    assert override.is_override is True
    assert override.rule_triggered == "MANUAL_SEVERITY_OVERRIDE"

    with pytest.raises(ValueError):
        classify_severity(delay_minutes=-1)
    with pytest.raises(ValueError):
        classify_severity(delay_minutes=20, severity_override="extreme")


# ---------------------------------------------------------------------------
# Task 2.2.3 — Non-destructive what-if disruption simulation
# ---------------------------------------------------------------------------


def test_parse_simulation_request_validation():
    req = parse_simulation_request(
        {
            "airport_code": "hyd",
            "flight_id": "ai202",
            "disruption_type": "cancellation",
            "delay_minutes": 180,
            "reason": "Monsoon closure",
            "include_agent_pipeline": True,
            "is_simulation": True,
        }
    )
    assert req.airport_code == "HYD"
    assert req.flight_id == "AI202"
    assert req.delay_minutes == 0

    with pytest.raises(SimulationValidationError) as exc_live:
        parse_simulation_request({"airport_code": "HYD", "flight_id": "AI202", "is_simulation": False})
    assert exc_live.value.field == "is_simulation"

    with pytest.raises(SimulationValidationError) as exc_apt:
        parse_simulation_request({"airport_code": "DEL", "flight_id": "AI202", "delay_minutes": 45})
    assert exc_apt.value.field == "airport_code"

    with pytest.raises(SimulationValidationError) as exc_delay:
        parse_simulation_request({"airport_code": "HYD", "flight_id": "AI202", "delay_minutes": 10})
    assert exc_delay.value.field == "delay_minutes"

    with pytest.raises(SimulationValidationError) as exc_type:
        parse_simulation_request(
            {"airport_code": "HYD", "flight_id": "AI202", "disruption_type": "volcano", "delay_minutes": 60}
        )
    assert exc_type.value.field == "disruption_type"


def test_simulate_disruption_mock_snapshot_contract():
    sched = datetime(2026, 12, 20, 10, 45, 0, tzinfo=timezone.utc)
    flight = _sample_flight(scheduled_departure_utc=sched.isoformat().replace("+00:00", "Z"))
    sibling = _sample_flight(
        flight_id="AI205",
        airport_code="HYD",
        scheduled_departure_utc=(sched + timedelta(minutes=60)).isoformat().replace("+00:00", "Z"),
    )

    result = simulate_disruption(
        {
            "airport_code": "HYD",
            "flight_id": "AI202",
            "disruption_type": "delay",
            "delay_minutes": 90,
            "reason": "Simulated monsoon holding pattern",
            "include_agent_pipeline": True,
            "is_simulation": True,
        },
        flight=flight,
        knock_on_candidates=[sibling],
    )

    payload = result.to_dict()
    assert payload["is_simulation"] is True
    assert payload["persisted_to_live_db"] is False
    assert payload["data_source"] == "simulated"
    assert payload["classified_severity"] == "critical"
    assert payload["pipeline_request_id"] == f"REQ-{result.simulation_id}"
    assert payload["impact_summary"]["affected_passengers"] == 174
    assert payload["impact_summary"]["at_risk_connections"] == 42
    assert payload["impact_summary"]["knock_on_flights"] == ["AI205"]
    assert payload["impact_summary"]["gate_conflict"] is True
    assert payload["impact_summary"]["crew_fdtl_risk"] is True
    # Original input dict must remain untouched.
    assert flight["delay_minutes"] == 0
    assert flight["data_source"] == "mock"


def test_simulate_disruption_with_db_never_overwrites_live_records(seeded_session):
    before_flight = seeded_session.query(Flight).filter_by(flight_id="6E418").one()
    before_status = before_flight.status
    before_delay = before_flight.delay_minutes
    before_source = before_flight.data_source
    before_disruptions = seeded_session.query(Disruption).count()
    before_history = seeded_session.query(OperationalHistory).count()

    result = simulate_disruption(
        {
            "airport_code": "BOM",
            "flight_id": "6E418",
            "disruption_type": "delay",
            "delay_minutes": 80,
            "reason": "What-if ATC flow restriction",
        },
        session=seeded_session,
    )

    seeded_session.expire_all()
    after_flight = seeded_session.query(Flight).filter_by(flight_id="6E418").one()
    assert after_flight.status == before_status == "on_time"
    assert after_flight.delay_minutes == before_delay == 0
    assert after_flight.data_source == before_source == "mock"
    assert seeded_session.query(Disruption).count() == before_disruptions
    assert seeded_session.query(OperationalHistory).count() == before_history
    assert result.persisted_to_live_db is False
    # 80 min crosses both high delay (60) and crew FDTL delay (75) -> escalated to critical.
    assert result.classified_severity == "critical"
    assert result.impact_summary["crew_fdtl_risk"] is True
    assert result.data_source == "simulated"

    # Below FDTL threshold (65 min) with <20 connecting pax remains 'high'.
    high_result = simulate_disruption(
        {
            "airport_code": "BOM",
            "flight_id": "6E418",
            "disruption_type": "delay",
            "delay_minutes": 65,
            "reason": "What-if minor ATC hold",
        },
        session=seeded_session,
    )
    assert high_result.classified_severity == "high"
    assert high_result.impact_summary["crew_fdtl_risk"] is False


def test_simulate_disruption_unknown_flight_and_airport_mismatch(seeded_session):
    with pytest.raises(SimulationValidationError) as exc_missing:
        simulate_disruption(
            {"airport_code": "HYD", "flight_id": "NO999", "delay_minutes": 45},
            session=seeded_session,
        )
    assert exc_missing.value.code == "FLIGHT_NOT_FOUND"

    with pytest.raises(SimulationValidationError) as exc_mismatch:
        simulate_disruption(
            {"airport_code": "VTZ", "flight_id": "AI202", "delay_minutes": 45},
            session=seeded_session,
        )
    assert exc_mismatch.value.field == "airport_code"


def test_persist_and_reset_simulations_preserve_live_rows(seeded_session):
    result = simulate_disruption(
        {
            "airport_code": "BOM",
            "flight_id": "6E418",
            "disruption_type": "delay",
            "delay_minutes": 95,
            "reason": "Isolated simulation test",
        },
        session=seeded_session,
    )
    record = persist_simulation_record(seeded_session, result)
    seeded_session.commit()

    assert record.is_simulation is True
    assert record.data_source == "simulated"
    assert seeded_session.query(Disruption).filter_by(is_simulation=False).count() == 1
    assert seeded_session.query(Disruption).filter_by(is_simulation=True).count() == 1

    # Live Flight record remains untouched.
    flight_6e = seeded_session.query(Flight).filter_by(flight_id="6E418").one()
    assert flight_6e.status == "on_time"
    assert flight_6e.delay_minutes == 0

    deleted = reset_simulations(seeded_session, simulation_id=result.simulation_id)
    seeded_session.commit()
    assert deleted == 1
    assert seeded_session.query(Disruption).filter_by(is_simulation=True).count() == 0
    assert seeded_session.query(Disruption).filter_by(is_simulation=False).count() == 1
    assert seeded_session.query(OperationalHistory).filter_by(is_simulation=False).count() == 1

"""Unit tests for AeroNexus SQLAlchemy operational database models (D2.1)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.models import (
    Airport,
    Baggage,
    Booking,
    CrewMember,
    Disruption,
    Flight,
    Gate,
    NotificationRecord,
    OperationalHistory,
    Passenger,
    RecoveryPlan,
    create_db_engine,
    create_session_factory,
    init_db,
)
from scripts.init_db import seed_database


@pytest.fixture()
def session():
    """Provide an isolated in-memory SQLite session with foreign keys enabled."""
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    factory = create_session_factory(engine)
    with factory() as db:
        yield db
    engine.dispose()


def _create_hyd_bom_airports(session) -> tuple[Airport, Airport]:
    hyd = Airport(
        code="HYD",
        icao_code="VOHS",
        name="Rajiv Gandhi International Airport",
        city="Hyderabad",
        latitude=17.2403,
        longitude=78.4294,
        runway_count=2,
    )
    bom = Airport(
        code="BOM",
        icao_code="VABB",
        name="Chhatrapati Shivaji Maharaj International Airport",
        city="Mumbai",
        latitude=19.0896,
        longitude=72.8656,
        runway_count=2,
    )
    session.add_all([hyd, bom])
    session.flush()
    return hyd, bom


def test_all_operational_tables_created(session):
    inspector = inspect(session.bind)
    tables = set(inspector.get_table_names())
    expected = {
        "airports",
        "flights",
        "passengers",
        "bookings",
        "notification_records",
        "gates",
        "baggage",
        "crew_members",
        "disruptions",
        "recovery_plans",
        "operational_history",
    }
    assert expected.issubset(tables)


def test_airport_and_flight_roundtrip_and_utc_timestamps(session):
    _create_hyd_bom_airports(session)
    sched_dep = datetime(2026, 12, 20, 10, 45, 0, tzinfo=timezone.utc)
    est_dep = sched_dep + timedelta(minutes=60)
    sched_arr = sched_dep + timedelta(minutes=90)

    flight = Flight(
        flight_id="AI202",
        flight_number="AI202",
        airline="Air India",
        airport_code="HYD",
        origin_code="HYD",
        destination_code="BOM",
        scheduled_departure_utc=sched_dep,
        estimated_departure_utc=est_dep,
        scheduled_arrival_utc=sched_arr,
        status="delayed",
        delay_minutes=60,
        severity="high",
        data_source="mock",
    )
    session.add(flight)
    session.commit()
    session.expire_all()

    loaded = session.query(Flight).filter_by(flight_id="AI202").one()
    assert loaded.scheduled_departure_utc.tzinfo == timezone.utc
    assert loaded.scheduled_departure_utc == sched_dep
    payload = loaded.to_dict()
    assert payload["flight_id"] == "AI202"
    assert payload["origin"] == "HYD"
    assert payload["destination"] == "BOM"
    assert payload["scheduled_departure_utc"].endswith("Z")
    assert payload["data_source"] == "mock"


def test_flight_rejects_invalid_status_and_negative_delay(session):
    _create_hyd_bom_airports(session)
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    bad = Flight(
        flight_id="BAD1",
        flight_number="BAD1",
        airline="Test Air",
        airport_code="HYD",
        origin_code="HYD",
        destination_code="BOM",
        scheduled_departure_utc=now,
        scheduled_arrival_utc=now + timedelta(hours=1),
        status="unknown_status",
    )
    session.add(bad)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()

    _create_hyd_bom_airports(session)
    neg_delay = Flight(
        flight_id="BAD2",
        flight_number="BAD2",
        airline="Test Air",
        airport_code="HYD",
        origin_code="HYD",
        destination_code="BOM",
        scheduled_departure_utc=now,
        scheduled_arrival_utc=now + timedelta(hours=1),
        status="delayed",
        delay_minutes=-10,
    )
    session.add(neg_delay)
    with pytest.raises(IntegrityError):
        session.flush()


def test_passenger_booking_connection_and_notification_relationships(session):
    _create_hyd_bom_airports(session)
    vtz = Airport(
        code="VTZ",
        icao_code="VOVZ",
        name="Visakhapatnam International Airport",
        city="Visakhapatnam",
        latitude=17.7212,
        longitude=83.2245,
    )
    session.add(vtz)
    session.flush()

    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    f1 = Flight(
        flight_id="AI202",
        flight_number="AI202",
        airline="Air India",
        airport_code="HYD",
        origin_code="HYD",
        destination_code="BOM",
        scheduled_departure_utc=now,
        scheduled_arrival_utc=now + timedelta(minutes=90),
        status="delayed",
        delay_minutes=95,
        severity="critical",
    )
    f2 = Flight(
        flight_id="6E418",
        flight_number="6E418",
        airline="IndiGo",
        airport_code="BOM",
        origin_code="BOM",
        destination_code="VTZ",
        scheduled_departure_utc=now + timedelta(minutes=120),
        scheduled_arrival_utc=now + timedelta(minutes=220),
        status="on_time",
    )
    pax = Passenger(
        passenger_id="PAX-100",
        full_name="Test Passenger",
        contact_masked="+91-XXXX-XX1234",
        preferred_channel="whatsapp",
        whatsapp_opt_in=True,
    )
    session.add_all([f1, f2, pax])
    session.flush()

    booking = Booking(
        pnr="PNR100",
        passenger=pax,
        flight=f1,
        connection_flight=f2,
        seat="10F",
        booking_status="checked_in",
        travel_status="delayed",
        connection_risk="high",
        notification_status="mock_sent",
    )
    notif = NotificationRecord(
        notification_id="NTF-100",
        passenger=pax,
        booking=booking,
        channel="whatsapp",
        recipient_masked="+91-XXXX-XX1234",
        status="mock_sent",
        qr_url="/checkin/qr-100",
        rebooking_url="/rebook/rbk-100",
    )
    session.add_all([booking, notif])
    session.commit()

    payload = booking.to_dict()
    assert payload["pnr"] == "PNR100"
    assert payload["flight_id"] == "AI202"
    assert payload["connection_flight_id"] == "6E418"
    assert payload["travel_status"] == "delayed"
    assert len(pax.notifications) == 1
    assert notif.to_dict()["status"] == "mock_sent"


def test_gate_unique_per_airport_and_baggage_crew_links(session):
    _create_hyd_bom_airports(session)
    g1 = Gate(gate_code="A12", airport_code="HYD", terminal="T1", status="occupied")
    g_dup = Gate(gate_code="A12", airport_code="HYD", terminal="T2", status="available")
    session.add(g1)
    session.flush()
    session.add(g_dup)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()

    _create_hyd_bom_airports(session)
    gate = Gate(gate_code="A12", airport_code="HYD", terminal="T1", status="occupied")
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    flight = Flight(
        flight_id="AI202",
        flight_number="AI202",
        airline="Air India",
        airport_code="HYD",
        origin_code="HYD",
        destination_code="BOM",
        gate=gate,
        scheduled_departure_utc=now,
        scheduled_arrival_utc=now + timedelta(minutes=90),
    )
    pax = Passenger(passenger_id="PAX-200", full_name="Bag Holder")
    bag = Baggage(
        bag_tag="TAG-200",
        passenger=pax,
        flight=flight,
        airport_code="HYD",
        weight_kg=15.0,
        bag_type="transfer",
        status="at_risk",
        carousel="C3",
    )
    crew = CrewMember(
        crew_id="CRW-200",
        name="Capt. Test",
        role="captain",
        airport_code="HYD",
        base_airport_code="HYD",
        assigned_flight=flight,
        status="on_duty",
        duty_hours_used=6.0,
        duty_limit_hours=10.0,
        fdtl_risk="medium",
    )
    session.add_all([gate, flight, pax, bag, crew])
    session.commit()

    assert gate.to_dict()["assigned_flight_id"] == "AI202"
    assert bag.to_dict()["carousel"] == "C3"
    assert crew.to_dict()["assigned_flight_id"] == "AI202"


def test_disruption_recovery_and_simulation_isolation(session):
    _create_hyd_bom_airports(session)
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    flight = Flight(
        flight_id="AI202",
        flight_number="AI202",
        airline="Air India",
        airport_code="HYD",
        origin_code="HYD",
        destination_code="BOM",
        scheduled_departure_utc=now,
        scheduled_arrival_utc=now + timedelta(minutes=90),
        status="delayed",
        delay_minutes=95,
    )
    live_dis = Disruption(
        disruption_id="DIS-LIVE-1",
        airport_code="HYD",
        flight=flight,
        disruption_type="delay",
        severity="high",
        delay_minutes=95,
        root_cause="Weather",
        is_simulation=False,
        data_source="live",
    )
    sim_dis = Disruption(
        disruption_id="DIS-SIM-1",
        airport_code="HYD",
        flight=flight,
        disruption_type="cancellation",
        severity="critical",
        delay_minutes=0,
        root_cause="What-if monsoon shutdown",
        is_simulation=True,
        data_source="simulated",
    )
    plan = RecoveryPlan(
        plan_id="REC-SIM-1",
        disruption=sim_dis,
        airport_code="HYD",
        status="proposed",
        summary="Rebook all passengers onto backup flights.",
        priority_actions=[{"step": 1, "action": "Rebook"}],
        is_simulation=True,
        data_source="simulated",
    )
    history = OperationalHistory(
        event_id="EVT-SIM-1",
        airport_code="HYD",
        flight=flight,
        disruption=sim_dis,
        recovery_plan=plan,
        event_type="simulation_run",
        description="Ran what-if cancellation simulation.",
        is_simulation=True,
        data_source="simulated",
    )
    session.add_all([flight, live_dis, sim_dis, plan, history])
    session.commit()

    live_only = session.query(Disruption).filter_by(is_simulation=False).all()
    assert [d.disruption_id for d in live_only] == ["DIS-LIVE-1"]
    assert plan.to_dict()["disruption_id"] == "DIS-SIM-1"
    assert history.to_dict()["recovery_plan_id"] == "REC-SIM-1"


def test_seed_database_is_idempotent(session):
    first = seed_database(session)
    second = seed_database(session)
    assert first == second
    assert session.query(Airport).count() == 3
    assert {a.code for a in session.query(Airport).all()} == {"HYD", "BOM", "VTZ"}
    assert session.query(Flight).count() == 3
    assert session.query(Disruption).count() == 1
    assert session.query(RecoveryPlan).count() == 1
    assert session.query(OperationalHistory).count() == 1

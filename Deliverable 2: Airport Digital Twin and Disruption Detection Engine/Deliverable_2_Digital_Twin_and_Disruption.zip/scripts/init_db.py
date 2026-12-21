"""Initialise the AeroNexus SQLite/SQLAlchemy database and seed mock demo data."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy.orm import Session

from app.config import SUPPORTED_AIRPORTS, load_config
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


def seed_database(session: Session) -> dict[str, int]:
    """Idempotently seed HYD, BOM, VTZ airports and synthetic mock records."""
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    counts: dict[str, int] = {}

    # 1. Airports (HYD, BOM, VTZ)
    runways = {"HYD": 2, "BOM": 2, "VTZ": 1}
    airports: dict[str, Airport] = {}
    for code, info in SUPPORTED_AIRPORTS.items():
        airport = session.get(Airport, code)
        if airport is None:
            airport = Airport(
                code=code,
                icao_code=str(info["icao"]),
                name=str(info["name"]),
                city=str(info["city"]),
                country="India",
                timezone=str(info["timezone"]),
                latitude=float(info["lat"]),
                longitude=float(info["lon"]),
                runway_count=runways.get(code, 1),
                runway_status="normal",
            )
            session.add(airport)
        airports[code] = airport
    session.flush()
    counts["airports"] = len(airports)

    # 2. Gates
    gate_specs = [
        ("HYD", "A12", "T1", "contact", 186, "conflict", "AI205"),
        ("HYD", "A14", "T1", "contact", 186, "available", None),
        ("BOM", "B04", "T2", "domestic", 180, "occupied", "6E418"),
        ("BOM", "B08", "T2", "widebody", 300, "available", None),
        ("VTZ", "G02", "T1", "domestic", 180, "occupied", None),
    ]
    gates: dict[tuple[str, str], Gate] = {}
    for airport_code, gate_code, terminal, stand_type, cap, status, next_fl in gate_specs:
        gate = (
            session.query(Gate)
            .filter_by(airport_code=airport_code, gate_code=gate_code)
            .one_or_none()
        )
        if gate is None:
            gate = Gate(
                gate_code=gate_code,
                airport_code=airport_code,
                terminal=terminal,
                stand_type=stand_type,
                aircraft_capacity=cap,
                status=status,
                next_flight_code=next_fl,
                turnaround_window="45 min",
                conflict_note="Overlap due to AI202 delay" if status == "conflict" else None,
                data_source="mock",
            )
            session.add(gate)
        gates[(airport_code, gate_code)] = gate
    session.flush()
    counts["gates"] = len(gates)

    # 3. Flights
    flight_specs = [
        {
            "flight_id": "AI202",
            "flight_number": "AI202",
            "airline": "Air India",
            "airport_code": "HYD",
            "origin_code": "HYD",
            "destination_code": "BOM",
            "aircraft_type": "A320neo",
            "aircraft_registration": "VT-CIN",
            "icao24": "800abc",
            "terminal": "T1",
            "gate": gates[("HYD", "A12")],
            "scheduled_departure_utc": now + timedelta(minutes=45),
            "estimated_departure_utc": now + timedelta(minutes=140),
            "scheduled_arrival_utc": now + timedelta(minutes=135),
            "estimated_arrival_utc": now + timedelta(minutes=230),
            "status": "delayed",
            "delay_minutes": 95,
            "severity": "critical",
            "reason": "Simulated convective weather holding pattern",
            "passenger_count": 174,
            "connecting_passengers": 42,
            "latitude": 17.62,
            "longitude": 77.25,
            "heading": 292.0,
            "altitude_ft": 28000.0,
        },
        {
            "flight_id": "6E418",
            "flight_number": "6E418",
            "airline": "IndiGo",
            "airport_code": "BOM",
            "origin_code": "BOM",
            "destination_code": "VTZ",
            "aircraft_type": "A321neo",
            "aircraft_registration": "VT-IUA",
            "icao24": "800def",
            "terminal": "T2",
            "gate": gates[("BOM", "B04")],
            "scheduled_departure_utc": now + timedelta(minutes=175),
            "estimated_departure_utc": now + timedelta(minutes=175),
            "scheduled_arrival_utc": now + timedelta(minutes=285),
            "estimated_arrival_utc": now + timedelta(minutes=285),
            "status": "on_time",
            "delay_minutes": 0,
            "severity": "none",
            "reason": None,
            "passenger_count": 162,
            "connecting_passengers": 18,
            "latitude": 19.09,
            "longitude": 72.87,
            "heading": 108.0,
            "altitude_ft": 0.0,
        },
        {
            "flight_id": "UK512",
            "flight_number": "UK512",
            "airline": "Vistara",
            "airport_code": "VTZ",
            "origin_code": "VTZ",
            "destination_code": "HYD",
            "aircraft_type": "A320neo",
            "aircraft_registration": "VT-TQA",
            "icao24": "800ghi",
            "terminal": "T1",
            "gate": gates[("VTZ", "G02")],
            "scheduled_departure_utc": now + timedelta(minutes=90),
            "estimated_departure_utc": now + timedelta(minutes=110),
            "scheduled_arrival_utc": now + timedelta(minutes=160),
            "estimated_arrival_utc": now + timedelta(minutes=180),
            "status": "delayed",
            "delay_minutes": 20,
            "severity": "low",
            "reason": "Late inbound aircraft turnaround",
            "passenger_count": 140,
            "connecting_passengers": 12,
            "latitude": 17.72,
            "longitude": 83.22,
            "heading": 265.0,
            "altitude_ft": 0.0,
        },
    ]
    flights: dict[str, Flight] = {}
    for spec in flight_specs:
        flight = session.query(Flight).filter_by(flight_id=spec["flight_id"]).one_or_none()
        if flight is None:
            flight = Flight(**spec, data_source="mock")
            session.add(flight)
        flights[spec["flight_id"]] = flight
    session.flush()
    counts["flights"] = len(flights)

    # 4. Passengers (synthetic only)
    passenger_specs = [
        ("PAX-001", "Aarav Demo", "+91-XXXX-XX0101", "whatsapp", True, None, "silver"),
        (
            "PAX-002",
            "Meera Sample",
            "+91-XXXX-XX0102",
            "whatsapp",
            True,
            "wheelchair",
            "gold",
        ),
    ]
    passengers: dict[str, Passenger] = {}
    for pid, name, contact, channel, opt_in, assist, tier in passenger_specs:
        pax = session.query(Passenger).filter_by(passenger_id=pid).one_or_none()
        if pax is None:
            pax = Passenger(
                passenger_id=pid,
                full_name=name,
                contact_masked=contact,
                preferred_channel=channel,
                whatsapp_opt_in=opt_in,
                special_assistance=assist,
                loyalty_tier=tier,
                data_source="mock",
            )
            session.add(pax)
        passengers[pid] = pax
    session.flush()
    counts["passengers"] = len(passengers)

    # 5. Bookings
    booking_specs = [
        (
            "ANX101",
            passengers["PAX-001"],
            flights["AI202"],
            flights["6E418"],
            "12A",
            "economy",
            "checked_in",
            "delayed",
            "high",
            "mock_sent",
        ),
        (
            "ANX102",
            passengers["PAX-002"],
            flights["UK512"],
            None,
            "4C",
            "business",
            "confirmed",
            "at_airport",
            "low",
            "not_sent",
        ),
    ]
    bookings: dict[str, Booking] = {}
    for (
        pnr,
        pax,
        flight,
        conn,
        seat,
        cabin,
        b_status,
        t_status,
        conn_risk,
        n_status,
    ) in booking_specs:
        booking = session.query(Booking).filter_by(pnr=pnr).one_or_none()
        if booking is None:
            booking = Booking(
                pnr=pnr,
                passenger=pax,
                flight=flight,
                connection_flight=conn,
                seat=seat,
                cabin_class=cabin,
                booking_status=b_status,
                travel_status=t_status,
                connection_risk=conn_risk,
                qr_checkin_token=f"qr-{pnr.lower()}-mock",
                rebooking_token=f"rbk-{pnr.lower()}-mock",
                notification_status=n_status,
                data_source="mock",
            )
            session.add(booking)
        bookings[pnr] = booking
    session.flush()
    counts["bookings"] = len(bookings)

    # 6. Baggage
    bag = session.query(Baggage).filter_by(bag_tag="HYD-BAG-9001").one_or_none()
    if bag is None:
        bag = Baggage(
            bag_tag="HYD-BAG-9001",
            passenger=passengers["PAX-001"],
            booking=bookings["ANX101"],
            flight=flights["AI202"],
            transfer_flight=flights["6E418"],
            airport_code="HYD",
            weight_kg=18.5,
            bag_type="transfer",
            status="at_risk",
            origin_belt="B2",
            carousel="C4",
            last_scan_utc=now - timedelta(minutes=10),
            data_source="mock",
        )
        session.add(bag)
    counts["baggage"] = 1

    # 7. Crew
    crew_specs = [
        ("CRW-001", "Capt. R. Mock", "captain", "HYD", "HYD", flights["AI202"], "at_risk", 8.5, 10.0, "high", True),
        ("CRW-002", "FO S. Sample", "first_officer", "BOM", "BOM", flights["6E418"], "on_duty", 4.0, 10.0, "low", True),
        ("CRW-003", "CC K. Demo", "cabin_lead", "VTZ", "HYD", None, "standby", 2.0, 12.0, "low", True),
    ]
    for cid, name, role, apt, base, fl, status, used, limit, risk, avail in crew_specs:
        if session.query(CrewMember).filter_by(crew_id=cid).one_or_none() is None:
            session.add(
                CrewMember(
                    crew_id=cid,
                    name=name,
                    role=role,
                    airport_code=apt,
                    base_airport_code=base,
                    assigned_flight=fl,
                    status=status,
                    duty_hours_used=used,
                    duty_limit_hours=limit,
                    fdtl_risk=risk,
                    qualification="A320/A321",
                    is_available=avail,
                    data_source="mock",
                )
            )
    counts["crew_members"] = len(crew_specs)

    # 8. Disruption, RecoveryPlan, NotificationRecord, OperationalHistory
    disruption = (
        session.query(Disruption).filter_by(disruption_id="DIS-HYD-20261220-001").one_or_none()
    )
    if disruption is None:
        disruption = Disruption(
            disruption_id="DIS-HYD-20261220-001",
            airport_code="HYD",
            flight=flights["AI202"],
            disruption_type="delay",
            severity="critical",
            delay_minutes=95,
            root_cause="Simulated convective weather holding pattern",
            rule_triggered="RULE_DELAY_GT_90_OR_CONN_RISK",
            status="plan_ready",
            is_simulation=False,
            detected_at_utc=now - timedelta(minutes=15),
            data_source="mock",
        )
        session.add(disruption)
        session.flush()
    counts["disruptions"] = 1

    plan = session.query(RecoveryPlan).filter_by(plan_id="REC-HYD-20261220-001").one_or_none()
    if plan is None:
        plan = RecoveryPlan(
            plan_id="REC-HYD-20261220-001",
            request_id="REQ-MOCK-001",
            disruption=disruption,
            airport_code="HYD",
            status="proposed",
            summary="Reassign AI202 to Gate A14, flag 42 connecting passengers, and prep standby crew.",
            priority_actions=[
                {"step": 1, "owner": "gate_ops", "action": "Move AI202 from A12 to A14"},
                {"step": 2, "owner": "passenger_ops", "action": "Issue rebooking options for ANX101"},
            ],
            agent_findings={"flight_delay": {"delay_minutes": 95, "severity": "critical"}},
            model_used="mock-no-llm",
            used_fallback_model=False,
            estimated_recovery_minutes=45,
            passengers_impacted=174,
            at_risk_connections=42,
            is_simulation=False,
            data_source="mock",
        )
        session.add(plan)
        session.flush()
    counts["recovery_plans"] = 1

    if (
        session.query(NotificationRecord)
        .filter_by(notification_id="NTF-MOCK-001")
        .one_or_none()
        is None
    ):
        session.add(
            NotificationRecord(
                notification_id="NTF-MOCK-001",
                passenger=passengers["PAX-001"],
                booking=bookings["ANX101"],
                disruption=disruption,
                channel="whatsapp",
                recipient_masked="+91-XXXX-XX0101",
                template_name="flight_delay_alert",
                message_preview="Mock alert: Flight AI202 delayed 95 min. View rebooking options.",
                status="mock_sent",
                qr_url="/checkin/qr-anx101-mock",
                rebooking_url="/rebook/rbk-anx101-mock",
                is_simulation=False,
                sent_at_utc=now - timedelta(minutes=5),
                data_source="mock",
            )
        )
    counts["notification_records"] = 1

    if (
        session.query(OperationalHistory)
        .filter_by(event_id="EVT-MOCK-001")
        .one_or_none()
        is None
    ):
        session.add(
            OperationalHistory(
                event_id="EVT-MOCK-001",
                airport_code="HYD",
                flight=flights["AI202"],
                disruption=disruption,
                recovery_plan=plan,
                event_type="disruption_detected",
                actor="disruption_engine",
                description="Mock seed: AI202 flagged for 95-minute weather delay.",
                details_json={"delay_minutes": 95, "severity": "critical"},
                is_simulation=False,
                occurred_at_utc=now - timedelta(minutes=15),
                data_source="mock",
            )
        )
    counts["operational_history"] = 1

    session.commit()
    return counts


def main() -> None:
    config = load_config()
    engine = create_db_engine(config.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        counts = seed_database(session)
    print(f"AeroNexus database initialised at {config.database_url} (data_source='mock'):")
    for table_name, count in counts.items():
        print(f"  - {table_name}: {count}")


if __name__ == "__main__":
    main()

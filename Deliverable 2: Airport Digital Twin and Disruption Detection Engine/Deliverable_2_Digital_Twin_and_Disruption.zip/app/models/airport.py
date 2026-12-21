"""Airport and Flight database models (Task 2.1.1)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import DATA_SOURCES, Base, UTCDateTime, format_utc_iso, utc_now

if TYPE_CHECKING:
    from app.models.disruption import Disruption, OperationalHistory, RecoveryPlan
    from app.models.operations import Baggage, CrewMember, Gate
    from app.models.passenger import Booking

FLIGHT_STATUSES: tuple[str, ...] = (
    "scheduled",
    "on_time",
    "boarding",
    "departed",
    "in_air",
    "landed",
    "delayed",
    "cancelled",
    "diverted",
)

SEVERITY_LEVELS: tuple[str, ...] = (
    "none",
    "low",
    "medium",
    "high",
    "critical",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class Airport(Base):
    """Supported AeroNexus operational airport (HYD, BOM, VTZ)."""

    __tablename__ = "airports"

    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    icao_code: Mapped[str] = mapped_column(String(4), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    country: Mapped[str] = mapped_column(String(80), nullable=False, default="India")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    runway_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    runway_status: Mapped[str] = mapped_column(String(80), nullable=False, default="normal")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    flights: Mapped[list[Flight]] = relationship(
        "Flight",
        foreign_keys="Flight.airport_code",
        back_populates="airport",
    )
    departing_flights: Mapped[list[Flight]] = relationship(
        "Flight",
        foreign_keys="Flight.origin_code",
        back_populates="origin_airport",
    )
    arriving_flights: Mapped[list[Flight]] = relationship(
        "Flight",
        foreign_keys="Flight.destination_code",
        back_populates="destination_airport",
    )
    gates: Mapped[list[Gate]] = relationship("Gate", back_populates="airport")
    baggage_items: Mapped[list[Baggage]] = relationship("Baggage", back_populates="airport")
    crew_members: Mapped[list[CrewMember]] = relationship(
        "CrewMember",
        foreign_keys="CrewMember.airport_code",
        back_populates="airport",
    )
    disruptions: Mapped[list[Disruption]] = relationship(
        "Disruption", back_populates="airport"
    )
    recovery_plans: Mapped[list[RecoveryPlan]] = relationship(
        "RecoveryPlan", back_populates="airport"
    )
    history_entries: Mapped[list[OperationalHistory]] = relationship(
        "OperationalHistory", back_populates="airport"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "icao_code": self.icao_code,
            "name": self.name,
            "city": self.city,
            "country": self.country,
            "timezone": self.timezone,
            "lat": self.latitude,
            "lng": self.longitude,
            "runway_count": self.runway_count,
            "runway_status": self.runway_status,
            "created_at_utc": format_utc_iso(self.created_at_utc),
            "updated_at_utc": format_utc_iso(self.updated_at_utc),
        }

    def __repr__(self) -> str:
        return f"<Airport code={self.code!r} city={self.city!r}>"


class Flight(Base):
    """Scheduled or live flight monitored by AeroNexus."""

    __tablename__ = "flights"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_sql_in(FLIGHT_STATUSES)})",
            name="ck_flights_status",
        ),
        CheckConstraint(
            f"severity IN ({_sql_in(SEVERITY_LEVELS)})",
            name="ck_flights_severity",
        ),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_flights_data_source",
        ),
        CheckConstraint("delay_minutes >= 0", name="ck_flights_delay_non_negative"),
        CheckConstraint(
            "passenger_count >= 0", name="ck_flights_passenger_count_non_negative"
        ),
        CheckConstraint(
            "connecting_passengers >= 0",
            name="ck_flights_connecting_passengers_non_negative",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    flight_id: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    flight_number: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    airline: Mapped[str] = mapped_column(String(80), nullable=False)
    airport_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    origin_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    destination_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    aircraft_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    aircraft_registration: Mapped[str | None] = mapped_column(String(20), nullable=True)
    icao24: Mapped[str | None] = mapped_column(String(12), index=True, nullable=True)
    terminal: Mapped[str | None] = mapped_column(String(20), nullable=True)
    gate_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("gates.id", ondelete="SET NULL"), index=True, nullable=True
    )
    scheduled_departure_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, index=True, nullable=False
    )
    estimated_departure_utc: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True
    )
    actual_departure_utc: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True
    )
    scheduled_arrival_utc: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    estimated_arrival_utc: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True
    )
    actual_arrival_utc: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="scheduled")
    delay_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    passenger_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    connecting_passengers: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    heading: Mapped[float | None] = mapped_column(Float, nullable=True)
    altitude_ft: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    airport: Mapped[Airport] = relationship(
        "Airport", foreign_keys=[airport_code], back_populates="flights"
    )
    origin_airport: Mapped[Airport] = relationship(
        "Airport", foreign_keys=[origin_code], back_populates="departing_flights"
    )
    destination_airport: Mapped[Airport] = relationship(
        "Airport", foreign_keys=[destination_code], back_populates="arriving_flights"
    )
    gate: Mapped[Gate | None] = relationship("Gate", back_populates="assigned_flights")
    bookings: Mapped[list[Booking]] = relationship(
        "Booking",
        foreign_keys="Booking.flight_id",
        back_populates="flight",
    )
    connecting_bookings: Mapped[list[Booking]] = relationship(
        "Booking",
        foreign_keys="Booking.connection_flight_id",
        back_populates="connection_flight",
    )
    baggage_items: Mapped[list[Baggage]] = relationship(
        "Baggage",
        foreign_keys="Baggage.flight_id",
        back_populates="flight",
    )
    transfer_baggage_items: Mapped[list[Baggage]] = relationship(
        "Baggage",
        foreign_keys="Baggage.transfer_flight_id",
        back_populates="transfer_flight",
    )
    crew_members: Mapped[list[CrewMember]] = relationship(
        "CrewMember", back_populates="assigned_flight"
    )
    disruptions: Mapped[list[Disruption]] = relationship(
        "Disruption", back_populates="flight"
    )
    history_entries: Mapped[list[OperationalHistory]] = relationship(
        "OperationalHistory", back_populates="flight"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "flight_id": self.flight_id,
            "flight_number": self.flight_number,
            "airline": self.airline,
            "airport_code": self.airport_code,
            "origin": self.origin_code,
            "destination": self.destination_code,
            "aircraft_type": self.aircraft_type,
            "aircraft_registration": self.aircraft_registration,
            "icao24": self.icao24,
            "terminal": self.terminal,
            "gate": self.gate.gate_code if self.gate else None,
            "scheduled_departure_utc": format_utc_iso(self.scheduled_departure_utc),
            "estimated_departure_utc": format_utc_iso(self.estimated_departure_utc),
            "actual_departure_utc": format_utc_iso(self.actual_departure_utc),
            "scheduled_arrival_utc": format_utc_iso(self.scheduled_arrival_utc),
            "estimated_arrival_utc": format_utc_iso(self.estimated_arrival_utc),
            "actual_arrival_utc": format_utc_iso(self.actual_arrival_utc),
            "status": self.status,
            "delay_minutes": self.delay_minutes,
            "severity": self.severity,
            "reason": self.reason,
            "passenger_count": self.passenger_count,
            "connecting_passengers": self.connecting_passengers,
            "lat": self.latitude,
            "lng": self.longitude,
            "heading": self.heading,
            "altitude_ft": self.altitude_ft,
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return (
            f"<Flight flight_id={self.flight_id!r} "
            f"{self.origin_code}->{self.destination_code} status={self.status!r}>"
        )

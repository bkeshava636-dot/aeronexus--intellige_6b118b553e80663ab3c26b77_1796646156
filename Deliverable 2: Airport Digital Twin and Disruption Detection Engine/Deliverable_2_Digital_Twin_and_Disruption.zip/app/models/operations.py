"""Gate, Baggage, and CrewMember database models (Task 2.1.3)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import DATA_SOURCES, Base, UTCDateTime, format_utc_iso, utc_now

if TYPE_CHECKING:
    from app.models.airport import Airport, Flight
    from app.models.passenger import Booking, Passenger

GATE_STAND_TYPES: tuple[str, ...] = (
    "contact",
    "remote",
    "domestic",
    "international",
    "widebody",
)

GATE_STATUSES: tuple[str, ...] = (
    "available",
    "occupied",
    "conflict",
    "maintenance",
)

BAG_TYPES: tuple[str, ...] = (
    "standard",
    "transfer",
    "priority",
    "fragile",
)

BAG_STATUSES: tuple[str, ...] = (
    "checked_in",
    "sorted",
    "loaded",
    "at_risk",
    "rerouted",
    "hold",
    "delayed",
)

CREW_ROLES: tuple[str, ...] = (
    "captain",
    "first_officer",
    "cabin_lead",
    "cabin_crew",
    "ground_ops",
)

CREW_STATUSES: tuple[str, ...] = (
    "on_duty",
    "standby",
    "at_risk",
    "rest_required",
    "unavailable",
)

FDTL_RISK_LEVELS: tuple[str, ...] = ("low", "medium", "high")


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class Gate(Base):
    """Terminal gate/stand allocation record for an airport."""

    __tablename__ = "gates"
    __table_args__ = (
        UniqueConstraint("airport_code", "gate_code", name="uq_gates_airport_gate_code"),
        CheckConstraint(
            f"stand_type IN ({_sql_in(GATE_STAND_TYPES)})",
            name="ck_gates_stand_type",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(GATE_STATUSES)})",
            name="ck_gates_status",
        ),
        CheckConstraint(
            "aircraft_capacity > 0",
            name="ck_gates_capacity_positive",
        ),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_gates_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    gate_code: Mapped[str] = mapped_column(String(16), nullable=False)
    airport_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    terminal: Mapped[str] = mapped_column(String(20), nullable=False)
    stand_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="contact"
    )
    aircraft_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="available")
    next_flight_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    turnaround_window: Mapped[str | None] = mapped_column(String(40), nullable=True)
    conflict_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    airport: Mapped[Airport] = relationship("Airport", back_populates="gates")
    assigned_flights: Mapped[list[Flight]] = relationship("Flight", back_populates="gate")

    def to_dict(self) -> dict[str, Any]:
        assigned_flight_id = (
            self.assigned_flights[0].flight_id if self.assigned_flights else None
        )
        return {
            "gate_id": self.gate_code,
            "airport_code": self.airport_code,
            "terminal": self.terminal,
            "stand_type": self.stand_type,
            "status": self.status,
            "assigned_flight_id": assigned_flight_id,
            "next_flight_id": self.next_flight_code,
            "turnaround_window": self.turnaround_window,
            "conflict_note": self.conflict_note,
            "aircraft_capacity": self.aircraft_capacity,
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return (
            f"<Gate airport={self.airport_code!r} gate={self.gate_code!r} "
            f"status={self.status!r}>"
        )


class Baggage(Base):
    """Checked baggage and carousel tracking record."""

    __tablename__ = "baggage"
    __table_args__ = (
        CheckConstraint(
            f"bag_type IN ({_sql_in(BAG_TYPES)})",
            name="ck_baggage_bag_type",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(BAG_STATUSES)})",
            name="ck_baggage_status",
        ),
        CheckConstraint("weight_kg >= 0", name="ck_baggage_weight_non_negative"),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_baggage_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bag_tag: Mapped[str] = mapped_column(
        String(24), unique=True, index=True, nullable=False
    )
    passenger_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("passengers.id"), index=True, nullable=False
    )
    booking_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("bookings.id", ondelete="SET NULL"), index=True, nullable=True
    )
    flight_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("flights.id"), index=True, nullable=False
    )
    transfer_flight_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("flights.id"), index=True, nullable=True
    )
    airport_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    bag_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="standard"
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="checked_in"
    )
    origin_belt: Mapped[str | None] = mapped_column(String(20), nullable=True)
    carousel: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_scan_utc: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    passenger: Mapped[Passenger] = relationship("Passenger", back_populates="baggage_items")
    booking: Mapped[Booking | None] = relationship(
        "Booking", back_populates="baggage_items"
    )
    flight: Mapped[Flight] = relationship(
        "Flight", foreign_keys=[flight_id], back_populates="baggage_items"
    )
    transfer_flight: Mapped[Flight | None] = relationship(
        "Flight",
        foreign_keys=[transfer_flight_id],
        back_populates="transfer_baggage_items",
    )
    airport: Mapped[Airport] = relationship("Airport", back_populates="baggage_items")

    def to_dict(self) -> dict[str, Any]:
        return {
            "bag_tag": self.bag_tag,
            "passenger_id": self.passenger.passenger_id if self.passenger else None,
            "pnr": self.booking.pnr if self.booking else None,
            "flight_id": self.flight.flight_id if self.flight else None,
            "airport_code": self.airport_code,
            "weight_kg": self.weight_kg,
            "bag_type": self.bag_type,
            "status": self.status,
            "origin_belt": self.origin_belt,
            "carousel": self.carousel,
            "transfer_flight_id": (
                self.transfer_flight.flight_id if self.transfer_flight else None
            ),
            "last_scan_utc": format_utc_iso(self.last_scan_utc),
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return f"<Baggage bag_tag={self.bag_tag!r} status={self.status!r}>"


class CrewMember(Base):
    """Flight/ground crew roster and FDTL operational availability record."""

    __tablename__ = "crew_members"
    __table_args__ = (
        CheckConstraint(
            f"role IN ({_sql_in(CREW_ROLES)})",
            name="ck_crew_members_role",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(CREW_STATUSES)})",
            name="ck_crew_members_status",
        ),
        CheckConstraint(
            f"fdtl_risk IN ({_sql_in(FDTL_RISK_LEVELS)})",
            name="ck_crew_members_fdtl_risk",
        ),
        CheckConstraint(
            "duty_hours_used >= 0",
            name="ck_crew_members_duty_hours_non_negative",
        ),
        CheckConstraint(
            "duty_limit_hours > 0",
            name="ck_crew_members_duty_limit_positive",
        ),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_crew_members_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    crew_id: Mapped[str] = mapped_column(
        String(24), unique=True, index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    airport_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    base_airport_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), nullable=False
    )
    assigned_flight_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("flights.id", ondelete="SET NULL"), index=True, nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="standby")
    duty_hours_used: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    duty_limit_hours: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    fdtl_risk: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    qualification: Mapped[str | None] = mapped_column(String(80), nullable=True)
    roster_shift_start_utc: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True
    )
    roster_shift_end_utc: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True
    )
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    airport: Mapped[Airport] = relationship(
        "Airport", foreign_keys=[airport_code], back_populates="crew_members"
    )
    base_airport: Mapped[Airport] = relationship(
        "Airport", foreign_keys=[base_airport_code]
    )
    assigned_flight: Mapped[Flight | None] = relationship(
        "Flight", back_populates="crew_members"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "crew_id": self.crew_id,
            "name": self.name,
            "role": self.role,
            "airport_code": self.airport_code,
            "base_airport": self.base_airport_code,
            "assigned_flight_id": (
                self.assigned_flight.flight_id if self.assigned_flight else None
            ),
            "status": self.status,
            "duty_hours_used": self.duty_hours_used,
            "duty_limit_hours": self.duty_limit_hours,
            "fdtl_risk": self.fdtl_risk,
            "qualification": self.qualification,
            "roster_shift_start_utc": format_utc_iso(self.roster_shift_start_utc),
            "roster_shift_end_utc": format_utc_iso(self.roster_shift_end_utc),
            "is_available": self.is_available,
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return (
            f"<CrewMember crew_id={self.crew_id!r} role={self.role!r} "
            f"status={self.status!r}>"
        )

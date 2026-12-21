"""Passenger, Booking, and NotificationRecord models (Task 2.1.2)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import DATA_SOURCES, Base, UTCDateTime, format_utc_iso, utc_now

if TYPE_CHECKING:
    from app.models.airport import Flight
    from app.models.disruption import Disruption
    from app.models.operations import Baggage

CABIN_CLASSES: tuple[str, ...] = (
    "economy",
    "premium_economy",
    "business",
    "first",
)

BOOKING_STATUSES: tuple[str, ...] = (
    "confirmed",
    "checked_in",
    "boarded",
    "completed",
    "rebooked",
    "standby",
    "missed_connection",
    "cancelled",
)

TRAVEL_STATUSES: tuple[str, ...] = (
    "booked",
    "at_airport",
    "in_transit",
    "arrived",
    "delayed",
    "disrupted",
    "rebooked",
    "cancelled",
)

CONNECTION_RISK_LEVELS: tuple[str, ...] = (
    "none",
    "low",
    "medium",
    "high",
)

NOTIFICATION_CHANNELS: tuple[str, ...] = (
    "whatsapp",
    "sms",
    "email",
    "app",
    "none",
)

NOTIFICATION_STATUSES: tuple[str, ...] = (
    "not_sent",
    "queued",
    "sent",
    "delivered",
    "failed",
    "skipped",
    "mock_sent",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class Passenger(Base):
    """Passenger profile using synthetic/masked contact fields only."""

    __tablename__ = "passengers"
    __table_args__ = (
        CheckConstraint(
            f"preferred_channel IN ({_sql_in(NOTIFICATION_CHANNELS)})",
            name="ck_passengers_preferred_channel",
        ),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_passengers_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    passenger_id: Mapped[str] = mapped_column(
        String(32), unique=True, index=True, nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_masked: Mapped[str | None] = mapped_column(String(40), nullable=True)
    preferred_channel: Mapped[str] = mapped_column(
        String(20), nullable=False, default="whatsapp"
    )
    whatsapp_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    special_assistance: Mapped[str | None] = mapped_column(String(120), nullable=True)
    loyalty_tier: Mapped[str | None] = mapped_column(String(24), nullable=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    bookings: Mapped[list[Booking]] = relationship(
        "Booking", back_populates="passenger", cascade="all, delete-orphan"
    )
    baggage_items: Mapped[list[Baggage]] = relationship(
        "Baggage", back_populates="passenger"
    )
    notifications: Mapped[list[NotificationRecord]] = relationship(
        "NotificationRecord", back_populates="passenger", cascade="all, delete-orphan"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "passenger_id": self.passenger_id,
            "name": self.full_name,
            "contact_masked": self.contact_masked,
            "preferred_channel": self.preferred_channel,
            "whatsapp_opt_in": self.whatsapp_opt_in,
            "special_assistance": self.special_assistance,
            "loyalty_tier": self.loyalty_tier,
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return f"<Passenger passenger_id={self.passenger_id!r} name={self.full_name!r}>"


class Booking(Base):
    """Flight booking with optional connecting flight and travel/notification status."""

    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint(
            f"cabin_class IN ({_sql_in(CABIN_CLASSES)})",
            name="ck_bookings_cabin_class",
        ),
        CheckConstraint(
            f"booking_status IN ({_sql_in(BOOKING_STATUSES)})",
            name="ck_bookings_booking_status",
        ),
        CheckConstraint(
            f"travel_status IN ({_sql_in(TRAVEL_STATUSES)})",
            name="ck_bookings_travel_status",
        ),
        CheckConstraint(
            f"connection_risk IN ({_sql_in(CONNECTION_RISK_LEVELS)})",
            name="ck_bookings_connection_risk",
        ),
        CheckConstraint(
            f"notification_status IN ({_sql_in(NOTIFICATION_STATUSES)})",
            name="ck_bookings_notification_status",
        ),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_bookings_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pnr: Mapped[str] = mapped_column(String(12), unique=True, index=True, nullable=False)
    passenger_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("passengers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    flight_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("flights.id"), index=True, nullable=False
    )
    connection_flight_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("flights.id"), index=True, nullable=True
    )
    seat: Mapped[str | None] = mapped_column(String(8), nullable=True)
    cabin_class: Mapped[str] = mapped_column(
        String(20), nullable=False, default="economy"
    )
    booking_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="confirmed"
    )
    travel_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="booked"
    )
    connection_risk: Mapped[str] = mapped_column(
        String(16), nullable=False, default="none"
    )
    qr_checkin_token: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True
    )
    rebooking_token: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True
    )
    notification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="not_sent"
    )
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    passenger: Mapped[Passenger] = relationship("Passenger", back_populates="bookings")
    flight: Mapped[Flight] = relationship(
        "Flight", foreign_keys=[flight_id], back_populates="bookings"
    )
    connection_flight: Mapped[Flight | None] = relationship(
        "Flight", foreign_keys=[connection_flight_id], back_populates="connecting_bookings"
    )
    baggage_items: Mapped[list[Baggage]] = relationship(
        "Baggage", back_populates="booking"
    )
    notifications: Mapped[list[NotificationRecord]] = relationship(
        "NotificationRecord", back_populates="booking"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "passenger_id": self.passenger.passenger_id if self.passenger else None,
            "pnr": self.pnr,
            "name": self.passenger.full_name if self.passenger else None,
            "flight_id": self.flight.flight_id if self.flight else None,
            "airport_code": self.flight.airport_code if self.flight else None,
            "seat": self.seat,
            "cabin_class": self.cabin_class,
            "booking_status": self.booking_status,
            "travel_status": self.travel_status,
            "connection_flight_id": (
                self.connection_flight.flight_id if self.connection_flight else None
            ),
            "connection_risk": self.connection_risk,
            "special_assistance": (
                self.passenger.special_assistance if self.passenger else None
            ),
            "baggage_count": len(self.baggage_items),
            "notification_status": self.notification_status,
            "contact_masked": self.passenger.contact_masked if self.passenger else None,
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return (
            f"<Booking pnr={self.pnr!r} status={self.booking_status!r} "
            f"travel_status={self.travel_status!r}>"
        )


class NotificationRecord(Base):
    """Audit record for outbound passenger notifications (WhatsApp/SMS/email)."""

    __tablename__ = "notification_records"
    __table_args__ = (
        CheckConstraint(
            f"channel IN ({_sql_in(NOTIFICATION_CHANNELS)})",
            name="ck_notifications_channel",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(NOTIFICATION_STATUSES)})",
            name="ck_notifications_status",
        ),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_notifications_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    notification_id: Mapped[str] = mapped_column(
        String(40), unique=True, index=True, nullable=False
    )
    passenger_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("passengers.id", ondelete="CASCADE"), index=True, nullable=False
    )
    booking_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("bookings.id", ondelete="SET NULL"), index=True, nullable=True
    )
    disruption_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("disruptions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="whatsapp")
    recipient_masked: Mapped[str | None] = mapped_column(String(40), nullable=True)
    template_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    provider_message_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    qr_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    rebooking_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_simulation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    sent_at_utc: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    passenger: Mapped[Passenger] = relationship("Passenger", back_populates="notifications")
    booking: Mapped[Booking | None] = relationship(
        "Booking", back_populates="notifications"
    )
    disruption: Mapped[Disruption | None] = relationship(
        "Disruption", back_populates="notifications"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "notification_id": self.notification_id,
            "passenger_id": self.passenger.passenger_id if self.passenger else None,
            "pnr": self.booking.pnr if self.booking else None,
            "channel": self.channel,
            "recipient_masked": self.recipient_masked,
            "template_name": self.template_name,
            "message_preview": self.message_preview,
            "status": self.status,
            "provider_message_id": self.provider_message_id,
            "qr_url": self.qr_url,
            "rebooking_url": self.rebooking_url,
            "error_message": self.error_message,
            "is_simulation": self.is_simulation,
            "sent_at_utc": format_utc_iso(self.sent_at_utc),
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return (
            f"<NotificationRecord id={self.notification_id!r} "
            f"channel={self.channel!r} status={self.status!r}>"
        )

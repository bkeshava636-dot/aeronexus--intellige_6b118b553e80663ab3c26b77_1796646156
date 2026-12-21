"""Disruption, RecoveryPlan, and OperationalHistory models (Task 2.1.4)."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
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
    from app.models.airport import Airport, Flight
    from app.models.passenger import NotificationRecord

DISRUPTION_TYPES: tuple[str, ...] = (
    "delay",
    "cancellation",
    "gate_conflict",
    "baggage_issue",
    "crew_shortage",
    "weather",
    "atc_hold",
    "technical",
    "diversion",
)

DISRUPTION_SEVERITIES: tuple[str, ...] = (
    "low",
    "medium",
    "high",
    "critical",
)

DISRUPTION_STATUSES: tuple[str, ...] = (
    "detected",
    "analyzing",
    "plan_ready",
    "in_progress",
    "resolved",
    "dismissed",
)

RECOVERY_STATUSES: tuple[str, ...] = (
    "proposed",
    "approved",
    "executing",
    "completed",
    "rejected",
    "failed",
)


def _sql_in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class Disruption(Base):
    """Detected or simulated flight disruption event."""

    __tablename__ = "disruptions"
    __table_args__ = (
        CheckConstraint(
            f"disruption_type IN ({_sql_in(DISRUPTION_TYPES)})",
            name="ck_disruptions_type",
        ),
        CheckConstraint(
            f"severity IN ({_sql_in(DISRUPTION_SEVERITIES)})",
            name="ck_disruptions_severity",
        ),
        CheckConstraint(
            f"status IN ({_sql_in(DISRUPTION_STATUSES)})",
            name="ck_disruptions_status",
        ),
        CheckConstraint(
            "delay_minutes >= 0",
            name="ck_disruptions_delay_non_negative",
        ),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_disruptions_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    disruption_id: Mapped[str] = mapped_column(
        String(40), unique=True, index=True, nullable=False
    )
    airport_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    flight_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("flights.id"), index=True, nullable=False
    )
    disruption_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    delay_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    root_cause: Mapped[str] = mapped_column(String(255), nullable=False)
    rule_triggered: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="detected")
    is_simulation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    detected_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    resolved_at_utc: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    airport: Mapped[Airport] = relationship("Airport", back_populates="disruptions")
    flight: Mapped[Flight] = relationship("Flight", back_populates="disruptions")
    recovery_plans: Mapped[list[RecoveryPlan]] = relationship(
        "RecoveryPlan", back_populates="disruption", cascade="all, delete-orphan"
    )
    history_entries: Mapped[list[OperationalHistory]] = relationship(
        "OperationalHistory", back_populates="disruption"
    )
    notifications: Mapped[list[NotificationRecord]] = relationship(
        "NotificationRecord", back_populates="disruption"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "disruption_id": self.disruption_id,
            "airport_code": self.airport_code,
            "flight_id": self.flight.flight_id if self.flight else None,
            "disruption_type": self.disruption_type,
            "severity": self.severity,
            "delay_minutes": self.delay_minutes,
            "root_cause": self.root_cause,
            "rule_triggered": self.rule_triggered,
            "status": self.status,
            "is_simulation": self.is_simulation,
            "detected_at_utc": format_utc_iso(self.detected_at_utc),
            "resolved_at_utc": format_utc_iso(self.resolved_at_utc),
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return (
            f"<Disruption id={self.disruption_id!r} type={self.disruption_type!r} "
            f"severity={self.severity!r} status={self.status!r}>"
        )


class RecoveryPlan(Base):
    """Structured recovery plan generated by the six-agent pipeline."""

    __tablename__ = "recovery_plans"
    __table_args__ = (
        CheckConstraint(
            f"status IN ({_sql_in(RECOVERY_STATUSES)})",
            name="ck_recovery_plans_status",
        ),
        CheckConstraint(
            "passengers_impacted >= 0",
            name="ck_recovery_plans_passengers_non_negative",
        ),
        CheckConstraint(
            "at_risk_connections >= 0",
            name="ck_recovery_plans_connections_non_negative",
        ),
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_recovery_plans_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plan_id: Mapped[str] = mapped_column(
        String(40), unique=True, index=True, nullable=False
    )
    request_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    disruption_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("disruptions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    airport_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="proposed")
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    priority_actions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    agent_findings: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(80), nullable=True)
    used_fallback_model: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    estimated_recovery_minutes: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )
    passengers_impacted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    at_risk_connections: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_simulation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    approved_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    approved_at_utc: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )
    updated_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    disruption: Mapped[Disruption] = relationship(
        "Disruption", back_populates="recovery_plans"
    )
    airport: Mapped[Airport] = relationship("Airport", back_populates="recovery_plans")
    history_entries: Mapped[list[OperationalHistory]] = relationship(
        "OperationalHistory", back_populates="recovery_plan"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "request_id": self.request_id,
            "disruption_id": self.disruption.disruption_id if self.disruption else None,
            "airport_code": self.airport_code,
            "status": self.status,
            "summary": self.summary,
            "priority_actions": self.priority_actions,
            "agent_findings": self.agent_findings,
            "model_used": self.model_used,
            "used_fallback_model": self.used_fallback_model,
            "estimated_recovery_minutes": self.estimated_recovery_minutes,
            "passengers_impacted": self.passengers_impacted,
            "at_risk_connections": self.at_risk_connections,
            "is_simulation": self.is_simulation,
            "approved_by": self.approved_by,
            "approved_at_utc": format_utc_iso(self.approved_at_utc),
            "data_source": self.data_source,
            "created_at_utc": format_utc_iso(self.created_at_utc),
        }

    def __repr__(self) -> str:
        return (
            f"<RecoveryPlan plan_id={self.plan_id!r} "
            f"status={self.status!r} sim={self.is_simulation}>"
        )


class OperationalHistory(Base):
    """Immutable operational audit trail for flights, disruptions, and recovery actions."""

    __tablename__ = "operational_history"
    __table_args__ = (
        CheckConstraint(
            f"data_source IN ({_sql_in(DATA_SOURCES)})",
            name="ck_operational_history_data_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(
        String(40), unique=True, index=True, nullable=False
    )
    airport_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("airports.code"), index=True, nullable=False
    )
    flight_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("flights.id", ondelete="SET NULL"), index=True, nullable=True
    )
    disruption_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("disruptions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    recovery_plan_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("recovery_plans.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    actor: Mapped[str] = mapped_column(String(80), nullable=False, default="system")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    is_simulation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    occurred_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now, index=True
    )
    data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="mock")
    created_at_utc: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=utc_now
    )

    airport: Mapped[Airport] = relationship("Airport", back_populates="history_entries")
    flight: Mapped[Flight | None] = relationship(
        "Flight", back_populates="history_entries"
    )
    disruption: Mapped[Disruption | None] = relationship(
        "Disruption", back_populates="history_entries"
    )
    recovery_plan: Mapped[RecoveryPlan | None] = relationship(
        "RecoveryPlan", back_populates="history_entries"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "airport_code": self.airport_code,
            "flight_id": self.flight.flight_id if self.flight else None,
            "disruption_id": self.disruption.disruption_id if self.disruption else None,
            "recovery_plan_id": (
                self.recovery_plan.plan_id if self.recovery_plan else None
            ),
            "event_type": self.event_type,
            "actor": self.actor,
            "description": self.description,
            "details_json": self.details_json,
            "is_simulation": self.is_simulation,
            "occurred_at_utc": format_utc_iso(self.occurred_at_utc),
            "data_source": self.data_source,
        }

    def __repr__(self) -> str:
        return (
            f"<OperationalHistory event_id={self.event_id!r} "
            f"type={self.event_type!r}>"
        )

"""Equipment maintenance: preventive plans, calibrations, corrective tickets, sensors."""

from datetime import datetime

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..equipment.models import Equipment
from ..labs.models import Lab  # noqa: F401 (relationship target)

PLAN_KINDS = ("preventive", "calibration")
RECORD_KINDS = ("preventive", "calibration", "corrective", "other")
SEVERITIES = ("low", "medium", "high", "critical")
TICKET_STATUS = ("open", "in_progress", "waiting_parts", "resolved", "closed")
OPEN_TICKET_STATUS = ("open", "in_progress", "waiting_parts")


class MaintenancePlan(Base):
    """Recurring job: due every N days and/or every N hours of machine time."""

    __tablename__ = "maintenance_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="preventive")
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    checklist: Mapped[list] = mapped_column(JSON, default=list)  # list[str]
    interval_days: Mapped[int | None] = mapped_column(Integer)
    interval_hours: Mapped[float | None] = mapped_column(Float)  # machine-time hours
    warn_days: Mapped[int] = mapped_column(Integer, default=14)  # "due soon" window
    assigned_to_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    active: Mapped[bool] = mapped_column(default=True)
    # baseline the next due date/usage is counted from
    last_done_at: Mapped[datetime | None]
    last_done_usage: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # last state we notified about ("due_soon"/"overdue"), so reminders aren't repeated
    notified_state: Mapped[str] = mapped_column(String(16), default="")

    equipment: Mapped[Equipment] = relationship()
    assigned_to: Mapped[User | None] = relationship()


class MaintenanceTicket(Base):
    """Corrective maintenance: a problem someone reported."""

    __tablename__ = "maintenance_tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    status: Mapped[str] = mapped_column(String(16), default="open")
    reported_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    assigned_to_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    opened_at: Mapped[datetime] = mapped_column(default=utcnow)
    resolved_at: Mapped[datetime | None]
    resolution: Mapped[str] = mapped_column(Text, default="")
    # did this ticket take the equipment out of service? (to restore it on resolve)
    took_offline: Mapped[bool] = mapped_column(default=False)
    sensor_channel_id: Mapped[int | None] = mapped_column(ForeignKey("sensor_channels.id", ondelete="SET NULL"))

    equipment: Mapped[Equipment] = relationship()
    reported_by: Mapped[User | None] = relationship(foreign_keys=[reported_by_id])
    assigned_to: Mapped[User | None] = relationship(foreign_keys=[assigned_to_id])
    comments: Mapped[list["TicketComment"]] = relationship(
        back_populates="ticket", order_by="TicketComment.id", cascade="all, delete-orphan"
    )


class TicketComment(Base):
    __tablename__ = "ticket_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("maintenance_tickets.id", ondelete="CASCADE"))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text)
    # status change recorded with the comment, if any
    status_change: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    ticket: Mapped[MaintenanceTicket] = relationship(back_populates="comments")
    author: Mapped[User | None] = relationship()


class MaintenanceRecord(Base):
    """History: one row per maintenance actually performed."""

    __tablename__ = "maintenance_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("maintenance_plans.id", ondelete="SET NULL"))
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("maintenance_tickets.id", ondelete="SET NULL"))
    performed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    performed_at: Mapped[datetime] = mapped_column(default=utcnow)
    usage_hours_at: Mapped[float] = mapped_column(Float, default=0)
    downtime_hours: Mapped[float | None] = mapped_column(Float)
    cost: Mapped[float | None] = mapped_column(Float)
    provider: Mapped[str] = mapped_column(String(200), default="")  # company / technician
    certificate: Mapped[str] = mapped_column(String(200), default="")  # calibrations
    valid_until: Mapped[datetime | None]
    checklist: Mapped[list] = mapped_column(JSON, default=list)  # [{"item": str, "done": bool}]
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    performed_by: Mapped[User | None] = relationship()


class SensorChannel(Base):
    """A measured quantity: vacuum, temperature, He level, cylinder pressure…

    It belongs to an instrument *or* to a gas container, and accepts readings both from an
    automatic source (token) and typed in by a person (manual) — labs have either or both.
    """

    __tablename__ = "sensor_channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id", ondelete="CASCADE", name="fk_sensor_channels_lab"), index=True)
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"), index=True)
    container_id: Mapped[int | None] = mapped_column(
        ForeignKey("gas_containers.id", ondelete="CASCADE", name="fk_sensor_channels_container"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(30), default="")
    warn_low: Mapped[float | None] = mapped_column(Float)
    warn_high: Mapped[float | None] = mapped_column(Float)
    alarm_low: Mapped[float | None] = mapped_column(Float)
    alarm_high: Mapped[float | None] = mapped_column(Float)
    log_scale: Mapped[bool] = mapped_column(default=False)  # e.g. vacuum pressure
    axis_label: Mapped[str] = mapped_column(String(100), default="")
    y_min: Mapped[float | None] = mapped_column(Float)  # fixed axis range (else automatic)
    y_max: Mapped[float | None] = mapped_column(Float)
    read_every_hours: Mapped[float | None] = mapped_column(Float)  # manual routine: remind if late
    late_notified_at: Mapped[datetime | None]
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    state: Mapped[str] = mapped_column(String(8), default="ok")  # ok | warn | alarm | nodata
    last_value: Mapped[float | None] = mapped_column(Float)
    last_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    equipment: Mapped[Equipment | None] = relationship()
    container: Mapped["GasContainer | None"] = relationship()  # noqa: F821 (gases.models)
    lab: Mapped["Lab"] = relationship()  # noqa: F821


class SensorReading(Base):
    __tablename__ = "sensor_readings"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("sensor_channels.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(index=True)
    value: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(8), default="auto")  # auto | manual
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL", name="fk_sensor_readings_user"))
    note: Mapped[str] = mapped_column(String(300), default="")

    user: Mapped[User | None] = relationship()

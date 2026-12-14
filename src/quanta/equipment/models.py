from datetime import date, datetime

from sqlalchemy import Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..labs.models import Lab

EQUIPMENT_STATUS = ("available", "maintenance", "out_of_service")
# none: bookings are confirmed immediately; technician: a lab technician must approve
APPROVAL_POLICIES = ("none", "technician")
BOOKING_STATUS = ("pending", "approved", "rejected", "cancelled")


class Equipment(Base):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"))
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(100), default="")
    manufacturer: Mapped[str] = mapped_column(String(100), default="")
    model: Mapped[str] = mapped_column(String(100), default="")
    serial_number: Mapped[str] = mapped_column(String(100), default="")
    asset_tag: Mapped[str] = mapped_column(String(100), default="")  # patrimônio
    location: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="available")
    status_note: Mapped[str] = mapped_column(String(300), default="")
    responsible_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    # booking rules
    approval_policy: Mapped[str] = mapped_column(String(16), default="technician")
    requires_training: Mapped[bool] = mapped_column(default=False)
    max_booking_hours: Mapped[float | None] = mapped_column(Float)
    min_notice_hours: Mapped[float] = mapped_column(Float, default=0)
    # visible to (and bookable by) partner servers
    shared_with_partners: Mapped[bool] = mapped_column(default=False)

    # machine time (hours), accumulated from check-in/check-out
    usage_hours: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    responsible: Mapped[User | None] = relationship()
    trained: Mapped[list["EquipmentTraining"]] = relationship(
        back_populates="equipment", cascade="all, delete-orphan"
    )


class EquipmentTraining(Base):
    """User is trained/authorized to operate the equipment."""

    __tablename__ = "equipment_training"
    __table_args__ = (UniqueConstraint("equipment_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    granted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    granted_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires: Mapped[date | None] = mapped_column(Date)  # None: doesn't expire
    note: Mapped[str] = mapped_column(String(300), default="")
    # certificate
    filename: Mapped[str] = mapped_column(String(255), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    media_type: Mapped[str] = mapped_column(String(100), default="")

    equipment: Mapped[Equipment] = relationship(back_populates="trained")
    user: Mapped[User] = relationship(foreign_keys=[user_id])

    @property
    def valid(self) -> bool:
        return self.expires is None or self.expires >= date.today()


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    start: Mapped[datetime] = mapped_column(index=True)
    end: Mapped[datetime]
    purpose: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None]
    decision_note: Mapped[str] = mapped_column(String(500), default="")
    # actual machine time
    checkin_at: Mapped[datetime | None]
    checkout_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    series: Mapped[str | None] = mapped_column(String(32), index=True)  # bookings made together, repeating
    sequence: Mapped[int] = mapped_column(Integer, default=0)  # iCal SEQUENCE, bumped on change
    # booking requested from a partner server: where to send status updates
    origin_peer_id: Mapped[int | None] = mapped_column(ForeignKey("peers.id", ondelete="SET NULL"))
    origin_ref: Mapped[int | None] = mapped_column(Integer)  # RemoteBooking.id on that server

    equipment: Mapped[Equipment] = relationship()
    user: Mapped[User] = relationship(foreign_keys=[user_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])

    @property
    def used_hours(self) -> float | None:
        if self.checkin_at and self.checkout_at:
            return (self.checkout_at - self.checkin_at).total_seconds() / 3600
        return None


class BookingWait(Base):
    """Somebody who wanted this time and found it taken: told when it is free again."""

    __tablename__ = "booking_waits"

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE", name="fk_booking_waits_equipment"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE", name="fk_booking_waits_user"))
    start: Mapped[datetime]
    end: Mapped[datetime]
    told_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    equipment: Mapped[Equipment] = relationship()
    user: Mapped[User] = relationship()

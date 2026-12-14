"""Gases and cryogenics: cylinders, dewars, tanks and liquid-nitrogen/helium requests."""

from datetime import date, datetime

from sqlalchemy import JSON, Date, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..equipment.models import Equipment
from ..inventory.models import Location
from ..labs.models import Lab

CONTAINER_KINDS = ("cylinder", "dewar", "tank", "line", "generator")
CONTAINER_STATUS = ("in_use", "full", "empty", "ordered", "returned")
EVENT_KINDS = ("delivered", "connected", "refill", "exchange", "returned", "ordered", "note")
REQUEST_STATUS = ("requested", "delivered", "cancelled")


class GasContainer(Base):
    __tablename__ = "gas_containers"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), index=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)  # LMM-G003
    kind: Mapped[str] = mapped_column(String(12), default="cylinder")
    gas: Mapped[str] = mapped_column(String(80))  # N2, He, Ar, LN2, LHe, Ar/H2 5%…
    purity: Mapped[str] = mapped_column(String(40), default="")  # 5.0, 99.999 %
    supplier: Mapped[str] = mapped_column(String(120), default="")
    serial_number: Mapped[str] = mapped_column(String(80), default="")
    capacity: Mapped[float | None] = mapped_column(Float)
    capacity_unit: Mapped[str] = mapped_column(String(12), default="L")  # L, m³, kg
    rented: Mapped[bool] = mapped_column(default=False)
    return_by: Mapped[date | None] = mapped_column(Date)  # rented cylinders
    test_due: Mapped[date | None] = mapped_column(Date)  # hydrostatic test / inspection
    location_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_locations.id", ondelete="SET NULL"))
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="SET NULL"))  # connected to
    hazards: Mapped[list] = mapped_column(JSON, default=list)  # GHS codes
    status: Mapped[str] = mapped_column(String(12), default="in_use")
    notes: Mapped[str] = mapped_column(Text, default="")
    alert_state: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    location: Mapped[Location | None] = relationship()
    equipment: Mapped[Equipment | None] = relationship()


class GasEvent(Base):
    __tablename__ = "gas_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    container_id: Mapped[int] = mapped_column(ForeignKey("gas_containers.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    amount: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(12), default="")
    cost: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str] = mapped_column(String(500), default="")
    supplier: Mapped[str] = mapped_column(String(120), default="")  # company the gas was ordered from / came from
    order_number: Mapped[str] = mapped_column(String(80), default="")  # purchase order / invoice, when there is one
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    user: Mapped[User | None] = relationship()


class CryoRequest(Base):
    """'I need 10 L of liquid nitrogen on Thursday' — the technician fills and marks it delivered."""

    __tablename__ = "cryo_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), index=True)
    gas: Mapped[str] = mapped_column(String(40), default="LN2")
    amount: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(12), default="L")
    needed_by: Mapped[datetime | None]
    purpose: Mapped[str] = mapped_column(String(300), default="")
    source_id: Mapped[int | None] = mapped_column(ForeignKey("gas_containers.id", ondelete="SET NULL"))  # tank it came from
    status: Mapped[str] = mapped_column(String(12), default="requested")
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    handled_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    delivered_amount: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    handled_at: Mapped[datetime | None]

    lab: Mapped[Lab] = relationship()
    requested_by: Mapped[User | None] = relationship(foreign_keys=[requested_by_id])
    handled_by: Mapped[User | None] = relationship(foreign_keys=[handled_by_id])
    source: Mapped[GasContainer | None] = relationship()

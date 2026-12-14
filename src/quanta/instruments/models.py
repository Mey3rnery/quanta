from datetime import datetime

from sqlalchemy import JSON, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow


class Instrument(Base):
    """A balance, a multimeter, a controller: something that answers with a number."""

    __tablename__ = "instruments"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id", ondelete="CASCADE", name="fk_instruments_lab"), index=True)
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="SET NULL", name="fk_instruments_equipment"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    dialect: Mapped[str] = mapped_column(String(20))
    where: Mapped[str] = mapped_column(String(8), default="server")  # server: wired to this computer or on its network | here: to whoever clicks
    conn: Mapped[dict] = mapped_column(JSON, default=dict)
    quantities: Mapped[list] = mapped_column(JSON, default=list)  # [{name, command, unit}]; a balance has none
    identity: Mapped[str] = mapped_column(String(120), default="")  # what it said it is
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped["Lab"] = relationship()  # noqa: F821
    equipment: Mapped["Equipment | None"] = relationship()  # noqa: F821
    feeds: Mapped[list["Feed"]] = relationship(cascade="all, delete-orphan", order_by="Feed.id")


class Feed(Base):
    """From time to time, a quantity of the instrument goes into a meter (maintenance.SensorChannel), with its limits and alarms."""

    __tablename__ = "instrument_feeds"

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE", name="fk_instrument_feeds_instrument"), index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("sensor_channels.id", ondelete="CASCADE", name="fk_instrument_feeds_channel"), index=True)
    quantity: Mapped[str] = mapped_column(String(100), default="")
    every: Mapped[int] = mapped_column(default=60)  # s
    last_at: Mapped[datetime | None]
    error: Mapped[str] = mapped_column(String(300), default="")


class Measure(Base):
    """A reading somebody took, exactly as the instrument sent it. Never edited: pages point at it."""

    __tablename__ = "measures"

    id: Mapped[int] = mapped_column(primary_key=True)
    instrument_id: Mapped[int | None] = mapped_column(ForeignKey("instruments.id", ondelete="SET NULL", name="fk_measures_instrument"), index=True)
    lab_id: Mapped[int | None] = mapped_column(ForeignKey("labs.id", ondelete="SET NULL", name="fk_measures_lab"), index=True)
    instrument: Mapped[str] = mapped_column(String(100))  # the name then
    identity: Mapped[str] = mapped_column(String(120), default="")
    quantity: Mapped[str] = mapped_column(String(100), default="")
    text: Mapped[str] = mapped_column(String(40))  # the digits as shown
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20), default="")
    stable: Mapped[bool | None]
    raw: Mapped[str] = mapped_column(Text)
    via: Mapped[str] = mapped_column(String(8))  # server | here | demo
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL", name="fk_measures_user"), index=True)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    user: Mapped[User | None] = relationship()

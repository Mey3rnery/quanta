"""Measured and simulated data files, parsed into columns for plotting and analysis."""

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..labs.models import Lab


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    lab_id: Mapped[int | None] = mapped_column(ForeignKey("labs.id", ondelete="SET NULL"), index=True)  # None = private
    title: Mapped[str] = mapped_column(String(300))
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    reader: Mapped[str] = mapped_column(String(40), default="")
    kind: Mapped[str] = mapped_column(String(20), default="table")
    columns: Mapped[list] = mapped_column(JSON, default=list)  # [{"name", "unit", "values"}]
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    plot: Mapped[dict] = mapped_column(JSON, default=dict)  # {"x": 0, "y": [1], "log_x": false, "log_y": false}
    error: Mapped[str] = mapped_column(String(300), default="")  # unreadable format → kept as a plain file
    notes: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_items.id", ondelete="SET NULL"))  # sample
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="SET NULL"))
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id", ondelete="SET NULL"))  # notebook
    booking_id: Mapped[int | None] = mapped_column(ForeignKey("bookings.id", ondelete="SET NULL"))  # measured in it
    measured_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    owner: Mapped[User | None] = relationship()
    lab: Mapped[Lab | None] = relationship()

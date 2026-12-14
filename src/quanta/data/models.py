"""Measured and simulated data files, parsed into columns for plotting and analysis."""

from datetime import datetime

from sqlalchemy import JSON, BigInteger, ForeignKey, Integer, String, Text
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


class WatchedFolder(Base):
    """A folder where an instrument saves its files. Read by this server (`server`) or by a small program on the instrument's
    computer that only sends (`bridge`). Nothing in the folder is ever moved, renamed or erased."""

    __tablename__ = "watched_folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id", ondelete="CASCADE"), index=True)
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="SET NULL"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))  # owner of what nobody claims
    mode: Mapped[str] = mapped_column(String(10), default="bridge")
    path: Mapped[str] = mapped_column(String(1000), default="")  # server mode
    token_hash: Mapped[str] = mapped_column(String(64), default="", index=True)  # bridge mode
    pattern: Mapped[str] = mapped_column(String(300), default="")  # "*.csv, *.xy"; empty = everything
    quiet: Mapped[int] = mapped_column(Integer, default=30)  # seconds without changing before a file counts as finished
    share: Mapped[bool] = mapped_column(default=True)  # False: only whoever measured sees it
    take_old: Mapped[bool] = mapped_column(default=False)  # also what was already there on the first look
    active: Mapped[bool] = mapped_column(default=True)
    started: Mapped[bool] = mapped_column(default=False)
    last_seen: Mapped[datetime | None]
    error: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    user: Mapped[User | None] = relationship()


class WatchedFile(Base):
    """What is known of each file of a folder. `state`: old | waiting | received | done | error."""

    __tablename__ = "watched_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    folder_id: Mapped[int] = mapped_column(ForeignKey("watched_folders.id", ondelete="CASCADE"), index=True)
    path: Mapped[str] = mapped_column(String(1000))  # inside the folder, with "/"
    size: Mapped[int] = mapped_column(BigInteger)
    mtime: Mapped[int] = mapped_column(BigInteger)  # clock of the computer that has the file: only compared with itself
    skew: Mapped[int] = mapped_column(BigInteger, default=0)  # seconds to add to get this server's time
    since: Mapped[datetime]  # seen like this since
    state: Mapped[str] = mapped_column(String(10))
    sha256: Mapped[str] = mapped_column(String(64), default="")
    error: Mapped[str] = mapped_column(String(300), default="")
    dataset_id: Mapped[int | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

"""Two-way sync with people's own calendars (CalDAV, Google, Microsoft)."""

from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base, utcnow

PROVIDERS = ("caldav", "google", "microsoft")


class CalendarLink(Base):
    __tablename__ = "calendar_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(200), default="")  # account shown to the user
    url: Mapped[str] = mapped_column(String(500), default="")  # CalDAV server
    username: Mapped[str] = mapped_column(String(254), default="")
    secret_enc: Mapped[str] = mapped_column(Text)  # password or OAuth tokens (encrypted JSON)
    calendar_id: Mapped[str] = mapped_column(String(500), default="")
    calendar_name: Mapped[str] = mapped_column(String(200), default="")
    push: Mapped[bool] = mapped_column(default=True)  # Quanta → my calendar
    pull: Mapped[bool] = mapped_column(default=True)  # my calendar → Quanta
    color: Mapped[str] = mapped_column(String(16), default="grape")
    last_sync_at: Mapped[datetime | None]
    last_error: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    items: Mapped[list["SyncedItem"]] = relationship(cascade="all, delete-orphan")
    external: Mapped[list["ExternalEvent"]] = relationship(cascade="all, delete-orphan")


class SyncedItem(Base):
    """Something Quanta put in an external calendar (to update/delete it later)."""

    __tablename__ = "synced_items"
    __table_args__ = (UniqueConstraint("link_id", "quanta_uid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("calendar_links.id", ondelete="CASCADE"), index=True)
    quanta_uid: Mapped[str] = mapped_column(String(100))
    remote_id: Mapped[str] = mapped_column(String(500))
    fingerprint: Mapped[str] = mapped_column(String(64))


class ExternalEvent(Base):
    """Copy of an event from someone's own calendar, shown in "Minha agenda"."""

    __tablename__ = "external_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("calendar_links.id", ondelete="CASCADE"), index=True)
    remote_id: Mapped[str] = mapped_column(String(500))
    title: Mapped[str] = mapped_column(String(300), default="")
    start: Mapped[datetime] = mapped_column(index=True)
    end: Mapped[datetime]
    all_day: Mapped[bool] = mapped_column(default=False)
    location: Mapped[str] = mapped_column(String(300), default="")

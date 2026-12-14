"""Lab seminars, journal clubs, group meetings, defenses."""

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..labs.models import Lab

SEMINAR_KINDS = ("seminar", "journal_club", "group_meeting", "defense", "qualifying", "course", "colloquium", "other")


class Seminar(Base):
    __tablename__ = "seminars"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="seminar")
    title: Mapped[str] = mapped_column(String(300))
    speaker_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    speaker_name: Mapped[str] = mapped_column(String(200), default="")  # guests from elsewhere
    speaker_affiliation: Mapped[str] = mapped_column(String(200), default="")
    start: Mapped[datetime] = mapped_column(index=True)
    end: Mapped[datetime]
    location: Mapped[str] = mapped_column(String(200), default="")
    online_url: Mapped[str] = mapped_column(String(500), default="")
    abstract: Mapped[str] = mapped_column(Text, default="")  # Markdown + LaTeX
    open: Mapped[bool] = mapped_column(default=False)  # everyone on the server is invited (colloquia)
    status: Mapped[str] = mapped_column(String(12), default="scheduled")  # scheduled | cancelled
    reminded_at: Mapped[datetime | None]
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    speaker: Mapped[User | None] = relationship(foreign_keys=[speaker_id])
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])
    files: Mapped[list["SeminarFile"]] = relationship(cascade="all, delete-orphan", order_by="SeminarFile.id")


class SeminarAttendance(Base):
    """yes / no — lab members are expected by default; for open seminars it's opt-in."""

    __tablename__ = "seminar_attendance"
    __table_args__ = (UniqueConstraint("seminar_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    seminar_id: Mapped[int] = mapped_column(ForeignKey("seminars.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(4))


class SeminarFile(Base):
    __tablename__ = "seminar_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    seminar_id: Mapped[int] = mapped_column(ForeignKey("seminars.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12), default="slides")  # slides | paper | other
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(100))
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

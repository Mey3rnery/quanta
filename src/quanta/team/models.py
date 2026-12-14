"""Running the group: trainings, arrivals and departures, notice board, loans, safety and research funds."""

from datetime import date as Day
from datetime import datetime

from sqlalchemy import JSON, Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..labs.models import Lab


class WithFile:
    """One optional file (certificate, invoice, document), kept in the attachments folder by its SHA-256."""

    filename: Mapped[str] = mapped_column(String(255), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    media_type: Mapped[str] = mapped_column(String(100), default="")


def _lab():
    return mapped_column(ForeignKey("labs.id", ondelete="CASCADE"), index=True)


def _user(**kw):
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, **kw)


def _by():
    return mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ---------------------------------------------------------------- trainings


class Course(Base):
    """A training that isn't about one instrument: radiation protection, cryogenics, chemical waste…
    Instruments have their own (equipment/models.py: EquipmentTraining)."""

    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    valid_months: Mapped[int | None] = mapped_column(Integer)  # None: forever
    everyone: Mapped[bool] = mapped_column(default=False)  # every member of the laboratory needs it
    archived: Mapped[bool] = mapped_column(default=False)

    lab: Mapped[Lab] = relationship()


class CourseRecord(WithFile, Base):
    __tablename__ = "course_records"
    __table_args__ = (UniqueConstraint("course_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = _user()
    date: Mapped[Day] = mapped_column(Date)
    expires: Mapped[Day | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(300), default="")
    granted_by_id: Mapped[int | None] = _by()

    course: Mapped[Course] = relationship()
    user: Mapped[User] = relationship(foreign_keys=[user_id])


class TrainingRequest(Base):
    __tablename__ = "training_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"))
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"))
    user_id: Mapped[int] = _user()
    note: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | granted | refused
    reply: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()


# ---------------------------------------------------------------- arrivals and departures


class ChecklistTemplate(Base):
    __tablename__ = "checklist_templates"
    __table_args__ = (UniqueConstraint("lab_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    kind: Mapped[str] = mapped_column(String(4))  # in | out
    items: Mapped[list] = mapped_column(JSON, default=list)  # [{"text", "who": "person"|"staff"}]


class Checklist(Base):
    """What has to happen when someone arrives at, or leaves, the laboratory."""

    __tablename__ = "checklists"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    user_id: Mapped[int] = _user()
    kind: Mapped[str] = mapped_column(String(4))
    items: Mapped[list] = mapped_column(JSON, default=list)  # [{"text", "who", "at", "by"}]
    due: Mapped[Day | None] = mapped_column(Date)
    closed_at: Mapped[datetime | None]
    created_by_id: Mapped[int | None] = _by()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    user: Mapped[User] = relationship(foreign_keys=[user_id])


# ---------------------------------------------------------------- notice board and loans


class Notice(Base):
    __tablename__ = "notices"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int | None] = mapped_column(ForeignKey("labs.id", ondelete="CASCADE"), index=True)  # None: everyone on the server
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")  # Markdown
    level: Mapped[str] = mapped_column(String(8), default="info")  # info | warn | urgent
    pinned: Mapped[bool] = mapped_column(default=False)
    must_read: Mapped[bool] = mapped_column(default=False)
    until: Mapped[Day | None] = mapped_column(Date)
    created_by_id: Mapped[int | None] = _by()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab | None] = relationship()
    created_by: Mapped[User | None] = relationship()


class NoticeRead(Base):
    __tablename__ = "notice_reads"

    notice_id: Mapped[int] = mapped_column(ForeignKey("notices.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)


class Loan(Base):
    """Something that left the laboratory (or came from another one) and has to go back."""

    __tablename__ = "loans"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    way: Mapped[str] = mapped_column(String(3), default="out")  # out: ours, with someone | in: theirs, with us
    what: Mapped[str] = mapped_column(String(300))
    item_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_items.id", ondelete="SET NULL"))
    equipment_id: Mapped[int | None] = mapped_column(ForeignKey("equipment.id", ondelete="SET NULL"))
    person_id: Mapped[int | None] = _by()  # who has it (out) or who is answerable for it here (in)
    outside: Mapped[str] = mapped_column(String(200), default="")  # person or institution from elsewhere
    contact: Mapped[str] = mapped_column(String(200), default="")
    taken: Mapped[Day] = mapped_column(Date)
    due: Mapped[Day | None] = mapped_column(Date)
    returned: Mapped[Day | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(1000), default="")
    created_by_id: Mapped[int | None] = _by()

    lab: Mapped[Lab] = relationship()
    person: Mapped[User | None] = relationship(foreign_keys=[person_id])


# ---------------------------------------------------------------- safety


class Incident(WithFile, Base):
    __tablename__ = "incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    kind: Mapped[str] = mapped_column(String(12), default="near_miss")  # accident | near_miss | exposure | spill | fire | other
    severity: Mapped[int] = mapped_column(Integer, default=1)  # 1 light, 2 moderate, 3 serious
    at: Mapped[datetime]
    place: Mapped[str] = mapped_column(String(200), default="")
    people: Mapped[str] = mapped_column(String(500), default="")
    description: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text, default="")  # what was done, and what will avoid the next one
    status: Mapped[str] = mapped_column(String(8), default="open")  # open | closed
    reported_by_id: Mapped[int | None] = _by()
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    reported_by: Mapped[User | None] = relationship()


class Ppe(Base):
    """Protective equipment handed to someone."""

    __tablename__ = "ppe_deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    user_id: Mapped[int] = _user()
    item: Mapped[str] = mapped_column(String(200))
    ca: Mapped[str] = mapped_column(String(40), default="")  # "Certificado de Aprovação" number
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    date: Mapped[Day] = mapped_column(Date)
    expires: Mapped[Day | None] = mapped_column(Date)

    user: Mapped[User] = relationship()


class Dose(Base):
    """Monthly reading of someone's dosimeter, in mSv."""

    __tablename__ = "dose_readings"
    __table_args__ = (UniqueConstraint("lab_id", "user_id", "month"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    user_id: Mapped[int] = _user()
    month: Mapped[Day] = mapped_column(Date)  # first day of the month
    body: Mapped[float] = mapped_column(Float)  # effective dose / Hp(10)
    hands: Mapped[float | None] = mapped_column(Float)  # extremities / Hp(0.07)
    dosimeter: Mapped[str] = mapped_column(String(60), default="")
    note: Mapped[str] = mapped_column(String(300), default="")

    user: Mapped[User] = relationship()


class Document(WithFile, Base):
    """Licences, procedures, certificates… with expiry, and a record of who read the current version."""

    __tablename__ = "lab_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    kind: Mapped[str] = mapped_column(String(12), default="pop")  # pop | license | certificate | insurance | fds | other
    title: Mapped[str] = mapped_column(String(300))
    number: Mapped[str] = mapped_column(String(120), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    expires: Mapped[Day | None] = mapped_column(Date)
    must_read: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)  # goes up with a new file
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()


class DocumentRead(Base):
    __tablename__ = "lab_document_reads"

    document_id: Mapped[int] = mapped_column(ForeignKey("lab_documents.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()


# ---------------------------------------------------------------- funds


class Grant(Base):
    """Money for research: purchases charged to it (inventory/orders) and the other expenses."""

    __tablename__ = "grants"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = _lab()
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    holder_id: Mapped[int | None] = _by()
    name: Mapped[str] = mapped_column(String(200))
    agency: Mapped[str] = mapped_column(String(120), default="")
    number: Mapped[str] = mapped_column(String(80), default="")
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    budgets: Mapped[dict] = mapped_column(JSON, default=dict)  # {category: value}
    start: Mapped[Day | None] = mapped_column(Date)
    end: Mapped[Day | None] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, default="")
    closed: Mapped[bool] = mapped_column(default=False)

    lab: Mapped[Lab] = relationship()
    holder: Mapped[User | None] = relationship()


class Expense(WithFile, Base):
    __tablename__ = "grant_expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    grant_id: Mapped[int] = mapped_column(ForeignKey("grants.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(12), default="material")
    date: Mapped[Day] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(300))
    value: Mapped[float] = mapped_column(Float)
    reference: Mapped[str] = mapped_column(String(120), default="")
    created_by_id: Mapped[int | None] = _by()

    grant: Mapped[Grant] = relationship()

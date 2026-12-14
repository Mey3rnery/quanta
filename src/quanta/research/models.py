"""Managing research: tasks and the PERT/CPM plan of a project, who advises whom, deadlines, meetings.

A project is still a notebook page (notebook/models.py: Project); its team is ProjectMember."""

from datetime import date as Day
from datetime import datetime

from sqlalchemy import JSON, Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..notebook.models import Entry, Project


class Task(Base):
    """One thing to do: on its own, agreed in an advising meeting, or an activity of a project's plan."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    mentorship_id: Mapped[int | None] = mapped_column(ForeignKey("mentorships.id", ondelete="SET NULL"), index=True)
    meeting_id: Mapped[int | None] = mapped_column(ForeignKey("advising_meetings.id", ondelete="SET NULL"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("tasks.id", ondelete="SET NULL"))  # the phase it is in
    kind: Mapped[str] = mapped_column(String(10), default="task")  # task | milestone | phase
    position: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(300))
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(8), default="todo")  # todo | doing | review | done
    priority: Mapped[int] = mapped_column(Integer, default=1)  # 0 low, 1 normal, 2 high
    progress: Mapped[float] = mapped_column(Float, default=0)  # 0..100
    due: Mapped[Day | None] = mapped_column(Date)
    checklist: Mapped[list] = mapped_column(JSON, default=list)  # [{"text", "done"}]
    # the plan: working days; the three PERT estimates, or only the most likely one
    days: Mapped[float] = mapped_column(Float, default=1)
    best: Mapped[float | None] = mapped_column(Float)
    worst: Mapped[float | None] = mapped_column(Float)
    not_before: Mapped[Day | None] = mapped_column(Date)
    started: Mapped[Day | None] = mapped_column(Date)
    finished: Mapped[Day | None] = mapped_column(Date)
    cost: Mapped[float | None] = mapped_column(Float)
    color: Mapped[str] = mapped_column(String(20), default="")
    x: Mapped[float | None] = mapped_column(Float)  # where the person put it in the network diagram
    y: Mapped[float | None] = mapped_column(Float)
    custom: Mapped[dict] = mapped_column(JSON, default=dict)  # fields the team created: {field id: value}
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    project: Mapped[Project | None] = relationship()
    created_by: Mapped[User | None] = relationship()
    people: Mapped[list["TaskPerson"]] = relationship(cascade="all, delete-orphan", order_by="TaskPerson.user_id")
    pages: Mapped[list["TaskPage"]] = relationship(cascade="all, delete-orphan", order_by="TaskPage.entry_id")


class TaskPerson(Base):
    __tablename__ = "task_people"

    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)

    user: Mapped[User] = relationship()


class TaskPage(Base):
    """A notebook page about the task."""

    __tablename__ = "task_pages"

    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True, index=True)

    entry: Mapped[Entry] = relationship()


class TaskLink(Base):
    """`after_id` depends on `before_id`. FS: starts after it ends; SS: starts together; FF: end together; SF."""

    __tablename__ = "task_links"
    __table_args__ = (UniqueConstraint("before_id", "after_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    before_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    after_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(2), default="FS")
    lag: Mapped[float] = mapped_column(Float, default=0)  # working days; negative = overlap


class Mentorship(Base):
    """Who advises whom. It opens no page by itself: pages come from a project both are in, or from the student sharing."""

    __tablename__ = "mentorships"

    id: Mapped[int] = mapped_column(primary_key=True)
    advisor_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10), default="advisor")  # advisor | coadvisor
    level: Mapped[str] = mapped_column(String(12), default="masters")  # undergrad | masters | phd | postdoc | staff | other
    topic: Mapped[str] = mapped_column(String(300), default="")
    scholarship: Mapped[str] = mapped_column(String(120), default="")  # e.g. "CAPES", "CNPq 130123/2026-1"
    start: Mapped[Day | None] = mapped_column(Date)
    end: Mapped[Day | None] = mapped_column(Date)  # expected
    status: Mapped[str] = mapped_column(String(8), default="pending")  # pending | active | ended
    asked_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    advisor: Mapped[User] = relationship(foreign_keys=[advisor_id])
    student: Mapped[User] = relationship(foreign_keys=[student_id])


class Deadline(Base):
    """Qualification, defense, report, end of the scholarship… of a student."""

    __tablename__ = "academic_deadlines"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="other")  # qualifying | defense | report | scholarship | credits | paper | other
    title: Mapped[str] = mapped_column(String(200), default="")
    date: Mapped[Day] = mapped_column(Date)
    done: Mapped[bool] = mapped_column(default=False)

    student: Mapped[User] = relationship()


class Meeting(Base):
    __tablename__ = "advising_meetings"

    id: Mapped[int] = mapped_column(primary_key=True)
    mentorship_id: Mapped[int] = mapped_column(ForeignKey("mentorships.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime]
    notes: Mapped[str] = mapped_column(Text, default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    mentorship: Mapped[Mentorship] = relationship()


class Reminder(Base):
    """Reminders already sent, so that each goes out once. The key carries the date: if the date changes, it warns again."""

    __tablename__ = "reminders"

    key: Mapped[str] = mapped_column(String(160), primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow)

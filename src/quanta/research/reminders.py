"""Reminders that depend on the date: academic deadlines, tasks, trainings, documents, loans and funds. Each goes out once
(table `reminders`); changing the date makes a new one."""

import logging
import threading
from datetime import date as Day
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..budgets.models import QuoteRequest
from ..core.models import User
from ..core.notify import deliver_pending_emails, notify
from ..db import utcnow
from ..equipment.models import EquipmentTraining
from ..notebook.models import Project
from ..team.common import staff_of, today_in
from ..team.models import CourseRecord, Document, Grant, Loan
from .agenda import KINDS
from .models import Deadline, Mentorship, Reminder, Task
from .projects import compute, tasks_of

log = logging.getLogger("uvicorn.error")


def _stage(left: int, stages: tuple[int, ...]) -> str | None:
    """The reminder that applies `left` days before: the closest stage reached, 'late' once past. None: too early."""
    if left < 0:
        return "late"
    return next((str(s) for s in sorted(stages) if left <= s), None)


def run(db: Session, today: Day) -> int:
    sent = set(db.scalars(select(Reminder.key)))
    n = 0

    def warn(ref: str, when: Day, stages: tuple[int, ...], people: list[User], kind: str, link: str, **params) -> None:
        nonlocal n
        left = (when - today).days
        stage = _stage(left, stages)
        if stage is None or left < -60:  # something long past (e.g. typed in late) isn't news
            return
        key = f"{ref}:{when.isoformat()}:{stage}"
        if key in sent:
            return
        sent.add(key)
        db.add(Reminder(key=key))
        notify(db, people, kind + ("_late" if stage == "late" else "_soon"), link, date=when.strftime("%d/%m/%Y"), days=left, **params)
        n += 1

    for d in db.scalars(select(Deadline).where(Deadline.done.is_(False))):
        advisors = db.scalars(select(User).join(Mentorship, Mentorship.advisor_id == User.id).where(
            Mentorship.student_id == d.student_id, Mentorship.status == "active"))
        warn(f"deadline:{d.id}", d.date, (60, 30, 7, 1), [d.student, *advisors], "deadline", "/advising", user=d.student.display_name,
             title=d.title, what=d.kind,
             what_pt=KINDS["pt-BR"][d.kind], what_en=KINDS["en"][d.kind])
    for t in db.scalars(select(Task).where(Task.project_id.is_(None), Task.status != "done", Task.due.is_not(None))):
        who = [x.user for x in t.people] or [t.created_by]
        warn(f"task:{t.id}", t.due, (1,), who, "task", f"/tasks?task={t.id}", title=t.title)
    for p in db.scalars(select(Project).where(Project.archived.is_(False), Project.status == "active")):
        tasks = tasks_of(db, p)
        if not tasks or p.page.trashed_at is not None:
            continue
        rows = compute(db, p, tasks, today)[0].rows
        for t in tasks:
            if t.kind != "phase" and t.status != "done" and t.people:
                warn(f"task:{t.id}", t.due or rows[t.id].end, (1,), [x.user for x in t.people], "task", f"/projects/{p.id}?task={t.id}", title=t.title)
    for r in db.scalars(select(EquipmentTraining).where(EquipmentTraining.expires.is_not(None))):
        warn(f"training:e{r.id}", r.expires, (30, 7), [r.user], "training", "/trainings", title=r.equipment.name)
    for r in db.scalars(select(CourseRecord).where(CourseRecord.expires.is_not(None))):
        if not r.course.archived:
            warn(f"training:c{r.id}", r.expires, (30, 7), [r.user], "training", "/trainings", title=r.course.name)
    for x in db.scalars(select(Document).where(Document.expires.is_not(None))):
        warn(f"document:{x.id}", x.expires, (60, 30, 7), staff_of(x.lab), "document", "/safety?tab=documents", title=x.title, lab=x.lab.code)
    for x in db.scalars(select(Loan).where(Loan.returned.is_(None), Loan.due.is_not(None))):
        warn(f"loan:{x.id}", x.due, (2,), [u for u in [x.person] if u] or staff_of(x.lab), "loan", "/loans", title=x.what, lab=x.lab.code)
        if x.due < today:
            warn(f"loanstaff:{x.id}", x.due, (), staff_of(x.lab), "loan", "/loans", title=x.what, lab=x.lab.code)
    for g in db.scalars(select(Grant).where(Grant.closed.is_(False), Grant.end.is_not(None))):
        warn(f"grant:{g.id}", g.end, (90, 30, 7), [u for u in [g.holder] if u] or g.lab.users_with("head"), "grant", f"/funds?open={g.id}", title=g.name)
    for r in db.scalars(select(QuoteRequest).where(QuoteRequest.state == "waiting", QuoteRequest.due.is_not(None))):
        warn(f"quote:{r.id}", r.due, (), [u for u in [r.sent_by] if u], "quote", f"/budgets/{r.budget_id}", title=r.budget.title, who=r.name)
    db.query(Reminder).filter(Reminder.at < utcnow() - timedelta(days=800)).delete()
    db.commit()
    return n


def start_reminder_worker(app, every_seconds: int = 3600) -> threading.Event:
    stop = threading.Event()

    def loop():
        wait = 60
        while not stop.wait(wait):
            wait = every_seconds
            try:
                with app.state.sessionmaker() as db:
                    if run(db, today_in(app.state.settings)):
                        deliver_pending_emails(app.state.sessionmaker, app.state.settings)
            except Exception as e:  # keep the worker alive
                log.warning("reminders: %s", e)

    threading.Thread(target=loop, name="quanta-reminders", daemon=True).start()
    return stop

"""What a person's research puts in their calendar: activities, deadlines and advising meetings."""

from datetime import UTC, datetime, timedelta
from datetime import date as Day

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..calsync.providers import Item
from ..config import Settings
from ..core.models import User
from ..notebook.access import Pages
from ..notebook.models import Project, ProjectMember
from .models import Meeting, Mentorship
from .people import deadlines_of
from .projects import my_tasks, rollup, settings_of, tasks_of, compute, today_of

KINDS = {"pt-BR": {"qualifying": "Qualificação", "defense": "Defesa", "report": "Relatório", "scholarship": "Fim da bolsa", "credits": "Créditos",
                   "paper": "Artigo", "other": "Prazo", "meeting": "Orientação", "due": "Prazo do projeto"},
         "en": {"qualifying": "Qualifying exam", "defense": "Defense", "report": "Report", "scholarship": "Scholarship ends", "credits": "Credits",
                "paper": "Paper", "other": "Deadline", "meeting": "Advising", "due": "Project deadline"}}


def _days(first: Day, last: Day) -> dict:
    """An all-day item: the end is the day after the last one, as calendars expect."""
    return {"start": datetime(first.year, first.month, first.day, tzinfo=UTC),
            "end": datetime(last.year, last.month, last.day, tzinfo=UTC) + timedelta(days=1), "all_day": True}


def items(db: Session, user: User, settings: Settings, since: datetime, until: datetime) -> dict[str, Item]:
    today, names = today_of(settings), KINDS.get(user.locale, KINDS["en"])
    out: dict[str, Item] = {}
    hush: dict[int, bool] = {}

    def add(uid: str, title: str, when: dict, path: str, description: str = ""):
        if when["end"] > since and when["start"] < until:
            out[uid] = Item(title=title, description=description, url=settings.public_url + path, **when)

    for t in my_tasks(db, user, today):
        pid = t["project_id"]
        if pid:
            if pid not in hush:
                p = db.get(Project, pid)
                hush[pid] = not settings_of(p).agenda or p.status != "active"
            if hush[pid]:
                continue
            add(f"quanta-task-{t['id']}", ("◆ " if t["kind"] == "milestone" else "") + t["title"], _days(t["calc"]["start"], t["calc"]["end"]),
                f"/projects/{pid}?task={t['id']}", t["project"]["name"])
        elif t["due"]:
            add(f"quanta-task-{t['id']}", t["title"], _days(t["due"], t["due"]), f"/tasks?task={t['id']}")
    # milestones and the final date of my projects concern the whole team
    pages = Pages(db, user)
    mine = select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)
    for p in db.scalars(select(Project).where(Project.id.in_(mine), Project.archived.is_(False), Project.status == "active")):
        if p.page_id not in pages or not settings_of(p).agenda:
            continue
        if p.due:
            add(f"quanta-project-{p.id}", f"{names['due']}: {p.name}", _days(p.due, p.due), f"/projects/{p.id}")
        tasks = tasks_of(db, p)
        if any(t.kind == "milestone" for t in tasks):
            calc = rollup(tasks, compute(db, p, tasks, today)[0].rows)
            for t in tasks:
                if t.kind == "milestone" and t.status != "done":
                    add(f"quanta-task-{t.id}", "◆ " + t.title, _days(calc[t.id]["end"], calc[t.id]["end"]), f"/projects/{p.id}?task={t.id}", p.name)
    for d in deadlines_of(db, user, today):
        who = "" if d["student_id"] == user.id else f" – {d['student']}"
        add(f"quanta-deadline-{d['id']}", names[d["kind"]] + (f": {d['title']}" if d["title"] else "") + who, _days(d["date"], d["date"]), "/advising")
    both = select(Mentorship.id).where(or_(Mentorship.advisor_id == user.id, Mentorship.student_id == user.id), Mentorship.status == "active")
    for x in db.scalars(select(Meeting).where(Meeting.mentorship_id.in_(both), Meeting.at > since - timedelta(hours=1), Meeting.at < until)):
        other = x.mentorship.student if x.mentorship.advisor_id == user.id else x.mentorship.advisor
        add(f"quanta-meeting-{x.id}", f"{names['meeting']} – {other.display_name}", {"start": x.at, "end": x.at + timedelta(hours=1)}, "/advising")
    return out

"""Projects: team, tasks and the PERT/CPM plan. Whoever opens the project's page sees the plan; whoever can edit the
page edits it; only the leads (and the page's owner) choose the team."""

import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings, require
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..labs.models import Lab
from ..notebook.access import EDIT, FULL, VIEW, Pages, get_entry, level
from ..notebook.api import _new_page
from ..notebook.models import Entry, Project, ProjectMember
from ..notebook.schemas import EntryIn
from ..team.common import mails
from . import plan as engine
from . import report
from .models import Mentorship, Task, TaskLink, TaskPage, TaskPerson

router = APIRouter(prefix="/api/research", dependencies=[Depends(current_user), Depends(mails)])
writer = require("member")


def today_of(settings: Settings) -> date:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo(settings.timezone)).date()


def person(u: User | None) -> dict | None:
    return {"id": u.id, "name": u.display_name, "username": u.username} if u else None


def people_here(db: Session, ids: set[int]) -> dict[int, User]:
    found = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids), User.active.is_(True), User.peer_id.is_(None)))}
    if len(found) != len(ids):
        raise HTTPException(422, "escolha pessoas ativas deste servidor")
    return found


# ---------------------------------------------------------------- settings of a plan


class CustomField(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=60)
    type: Literal["text", "number", "select", "date"] = "text"
    options: list[str] = Field([], max_length=40)


class PlanSettings(BaseModel):
    weekdays: list[int] = Field([0, 1, 2, 3, 4], min_length=1, max_length=7)  # Monday = 0
    holidays: list[date] = Field([], max_length=2000)
    push: bool = False  # what is late moves to today instead of staying in the past
    agenda: bool = True  # activities show up in the calendar of who does them
    fields: list[CustomField] = Field([], max_length=20)
    look: dict = Field(default_factory=dict)  # colors, fields shown in the boxes… only the screen reads it

    @field_validator("weekdays")
    @classmethod
    def _days(cls, v):
        if any(d not in range(7) for d in v):
            raise ValueError("dia da semana inválido")
        return sorted(set(v))

    @field_validator("look")
    @classmethod
    def _look(cls, v):
        if len(str(v)) > 8000:
            raise ValueError("aparência grande demais")
        return v


def settings_of(p: Project) -> PlanSettings:
    return PlanSettings(**(p.plan or {}))


# ---------------------------------------------------------------- access


def project_for(db: Session, user: User, pid: int, need: int = VIEW) -> Project:
    p = db.get(Project, pid)
    if p is None:
        raise HTTPException(404, "projeto não encontrado")
    try:
        get_entry(db, user, p.page_id, VIEW)
    except HTTPException:
        raise HTTPException(404, "projeto não encontrado") from None
    if need == FULL and not leads(db, user, p):
        raise HTTPException(403, "só quem coordena o projeto pode mudar isto")
    if need == EDIT and level(db, user, p.page) < EDIT:
        raise HTTPException(403, "você pode ver este projeto, mas não mudá-lo")
    return p


def leads(db: Session, user: User, p: Project) -> bool:
    return any(m.user_id == user.id and m.role == "lead" for m in p.team) or (
        user.can("member") and level(db, user, p.page) >= FULL)


def task_level(db: Session, user: User, t: Task) -> int:
    """VIEW: see it; EDIT: change anything."""
    if t.project_id is not None:
        have = level(db, user, t.project.page)
        if have:
            return min(have, EDIT)
    if not user.can("member"):
        return VIEW if any(x.user_id == user.id for x in t.people) else 0
    if t.project_id is None:
        if user.id == t.created_by_id or any(x.user_id == user.id for x in t.people):
            return EDIT
        if t.mentorship_id and (m := db.get(Mentorship, t.mentorship_id)) and m.status == "active" and user.id in (m.advisor_id, m.student_id):
            return EDIT
    return 0


def task_for(db: Session, user: User, tid: int, need: int = VIEW) -> Task:
    t = db.get(Task, tid)
    have = task_level(db, user, t) if t else 0
    if not have:
        raise HTTPException(404, "tarefa não encontrada")
    if have < need:
        raise HTTPException(403, "você pode ver esta tarefa, mas não mudá-la")
    return t


# ---------------------------------------------------------------- the plan, computed


LOAD = (selectinload(Task.people).selectinload(TaskPerson.user), selectinload(Task.pages))


def start_of(p: Project) -> date:
    return p.start or p.created_at.date()


def tasks_of(db: Session, p: Project) -> list[Task]:
    return list(db.scalars(select(Task).where(Task.project_id == p.id).options(*LOAD).order_by(Task.position, Task.id)))


def inputs(db: Session, p: Project, tasks: list[Task], today: date):
    s = settings_of(p)
    acts = [engine.Act(t.id, t.days, t.best, t.worst, t.kind == "milestone", t.not_before, t.started, t.finished, t.status == "done")
            for t in tasks if t.kind != "phase"]
    links = list(db.scalars(select(TaskLink).where(TaskLink.project_id == p.id).order_by(TaskLink.id)))
    cal = engine.Calendar(start_of(p), s.weekdays, s.holidays)
    return acts, [engine.Link(k.before_id, k.after_id, k.kind, k.lag) for k in links], cal, today if s.push else None, links


def compute(db: Session, p: Project, tasks: list[Task], today: date) -> tuple[engine.Result, list[TaskLink]]:
    acts, links, cal, now, rows = inputs(db, p, tasks, today)
    return engine.schedule(acts, links, cal, now), rows


def task_out(t: Task, pages: Pages | None = None, titles: dict[int, str] | None = None) -> dict:
    linked = [x.entry_id for x in t.pages if pages is not None and x.entry_id in pages]
    return {"id": t.id, "project_id": t.project_id, "mentorship_id": t.mentorship_id, "meeting_id": t.meeting_id, "parent_id": t.parent_id,
            "kind": t.kind, "position": t.position, "title": t.title, "notes": t.notes, "status": t.status, "priority": t.priority,
            "progress": t.progress, "due": t.due, "checklist": t.checklist or [], "days": t.days, "best": t.best, "worst": t.worst,
            "not_before": t.not_before, "started": t.started, "finished": t.finished, "cost": t.cost, "color": t.color, "x": t.x, "y": t.y,
            "custom": t.custom or {}, "people": [person(x.user) for x in t.people],
            "pages": [{"id": i, "title": (titles or {}).get(i, "")} for i in linked],
            "hidden_pages": len(t.pages) - len(linked), "created_at": t.created_at}


def titles_for(db: Session, tasks: list[Task]) -> dict[int, str]:
    ids = {x.entry_id for t in tasks for x in t.pages}
    return {e.id: e.head.title for e in db.scalars(select(Entry).where(Entry.id.in_(ids)))} if ids else {}


def rollup(tasks: list[Task], rows: dict[int, engine.Row]) -> dict[int, dict]:
    """Computed dates of every activity, and of each phase from what is inside it (phases can hold phases)."""
    kids = defaultdict(list)
    for t in tasks:
        kids[t.parent_id].append(t)
    out: dict[int, dict] = {}

    def visit(t: Task) -> dict | None:
        if t.kind != "phase":
            r = rows[t.id]
            out[t.id] = {"start": r.start, "end": r.end, "es": r.es, "ef": r.ef, "ls": r.ls, "lf": r.lf, "slack": r.slack, "free": r.free,
                         "critical": r.critical, "progress": 100.0 if t.status == "done" else t.progress}
            return out[t.id]
        inner = [x for x in (visit(k) for k in kids[t.id]) if x and x["start"]]
        if not inner:
            out[t.id] = {"start": None, "end": None, "progress": 0.0, "critical": False}
            return None
        size = sum(max(x["ef"] - x["es"], 0) for x in inner)
        out[t.id] = {"start": min(x["start"] for x in inner), "end": max(x["end"] for x in inner), "es": min(x["es"] for x in inner),
                     "ef": max(x["ef"] for x in inner), "critical": any(x["critical"] for x in inner), "slack": min(x["slack"] for x in inner),
                     "progress": sum(x["progress"] * max(x["ef"] - x["es"], 0) for x in inner) / size if size
                     else sum(x["progress"] for x in inner) / len(inner)}
        return out[t.id]

    known = {t.id for t in tasks}
    for t in tasks:
        if t.parent_id is None or t.parent_id not in known:
            visit(t)
    return out


def summary(db: Session, user: User, p: Project, today: date, page_level: int) -> dict:
    tasks = tasks_of(db, p)
    res, _ = compute(db, p, tasks, today)
    calc = rollup(tasks, res.rows)
    acts = [t for t in tasks if t.kind != "phase"]
    size = sum(t.days for t in acts if t.kind == "task")
    late = [t for t in acts if t.status != "done" and (calc[t.id]["end"] < today or (t.due and calc[t.id]["end"] > t.due))]
    ahead = sorted((calc[t.id]["end"], t.title) for t in acts if t.kind == "milestone" and t.status != "done")
    lab = db.get(Lab, p.lab_id) if p.lab_id else None
    return {"id": p.id, "page_id": p.page_id, "name": p.name, "icon": p.page.icon, "goal": p.goal, "status": p.status, "start": start_of(p),
            "due": p.due, "end": res.end if acts else None, "lab": {"id": lab.id, "code": lab.code} if lab else None,
            "team": [{**person(m.user), "role": m.role} for m in p.team], "owner": person(p.page.created_by),
            "can_edit": page_level >= EDIT, "can_lead": leads(db, user, p),
            "total": len(acts), "done": sum(t.status == "done" for t in acts), "late": len(late),
            "progress": (sum((100 if t.status == "done" else t.progress) * t.days for t in acts if t.kind == "task") / size) if size else 0,
            "next": {"date": ahead[0][0], "title": ahead[0][1]} if ahead else None}


# ---------------------------------------------------------------- projects


class TeamIn(BaseModel):
    user_id: int
    role: Literal["lead", "member", "viewer"] = "member"


class ProjectNew(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    goal: str = Field("", max_length=20000)
    lab_id: int | None = None
    start: date | None = None
    due: date | None = None
    team: list[TeamIn] = Field([], max_length=200)

    @model_validator(mode="after")
    def _order(self):
        if self.start and self.due and self.due < self.start:
            raise ValueError("o prazo final vem antes do início")
        return self


class ProjectPatch(BaseModel):
    goal: str | None = Field(None, max_length=20000)
    status: Literal["active", "paused", "done"] | None = None
    lab_id: int | None = None
    start: date | None = None
    due: date | None = None


@router.get("/projects")
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    pages = Pages(db, user)
    rows = [p for p in db.scalars(select(Project).where(Project.archived.is_(False))) if p.page_id in pages]
    out = [summary(db, user, p, today_of(settings), pages.level[p.page_id]) for p in rows]
    return sorted(out, key=lambda p: (("active", "paused", "done").index(p["status"]), p["name"].lower()))


@router.post("/projects", status_code=201)
def create_project(data: ProjectNew, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    if data.lab_id and db.get(Lab, data.lab_id) is None:
        raise HTTPException(404, "laboratório não encontrado")
    page = _new_page(db, user, EntryIn(title=data.name, body=data.goal), None, "private")
    page.icon = "🧭"
    start = data.start or today_of(settings)
    years = range(start.year, (data.due or start).year + 3)
    p = Project(page_id=page.id, goal=data.goal, lab_id=data.lab_id, start=start, due=data.due,
                plan={"holidays": [d.isoformat() for y in years for d in engine.brazil_holidays(y)]})
    db.add(p)
    db.flush()
    db.refresh(p)
    _set_team(db, user, p, [TeamIn(user_id=user.id, role="lead"), *(m for m in data.team if m.user_id != user.id)])
    audit(db, user, "project.create", p)
    db.commit()
    return summary(db, user, p, today_of(settings), FULL)


@router.get("/projects/{pid}")
def get_project(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid)
    pages = Pages(db, user)
    inside = [i for i in pages.below(p.page_id) if i != p.page_id]
    entries = {e.id: e for e in db.scalars(select(Entry).where(Entry.id.in_(inside)))}
    return {**summary(db, user, p, today_of(settings), pages.level[p.page_id]),
            "pages": [{"id": i, "title": entries[i].head.title, "icon": entries[i].icon, "author": entries[i].created_by.display_name,
                       "updated_at": entries[i].updated_at} for i in sorted(inside, key=lambda i: entries[i].updated_at, reverse=True)]}


@router.patch("/projects/{pid}")
def patch_project(pid: int, data: ProjectPatch, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid, FULL)
    new = data.model_dump(exclude_unset=True)
    if new.get("lab_id") and db.get(Lab, new["lab_id"]) is None:
        raise HTTPException(404, "laboratório não encontrado")
    for k, v in new.items():
        if v is None and k in ("goal", "status"):
            continue
        setattr(p, k, v)
    if p.start and p.due and p.due < p.start:
        raise HTTPException(422, "o prazo final vem antes do início")
    audit(db, user, "project.update", p, fields=sorted(new))
    db.commit()
    return summary(db, user, p, today_of(settings), level(db, user, p.page))


def _set_team(db: Session, user: User, p: Project, team: list[TeamIn]) -> None:
    roles = {m.user_id: m.role for m in team}
    users = people_here(db, set(roles))
    if "lead" not in roles.values():
        raise HTTPException(422, "o projeto precisa de pelo menos um coordenador")
    had = {m.user_id for m in p.team}
    p.team = [m for m in p.team if m.user_id in roles]
    for m in p.team:
        m.role = roles[m.user_id]
    for uid in roles.keys() - had:
        p.team.append(ProjectMember(user_id=uid, role=roles[uid]))
    if gone := had - roles.keys():
        ids = select(Task.id).where(Task.project_id == p.id)
        db.execute(delete(TaskPerson).where(TaskPerson.task_id.in_(ids), TaskPerson.user_id.in_(gone)))
    db.flush()
    new = [users[i] for i in roles.keys() - had if i != user.id]
    if new:
        notify(db, new, "project.added", f"/projects/{p.id}", title=p.name, by=user.display_name)


@router.put("/projects/{pid}/team")
def set_team(pid: int, team: list[TeamIn], user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid, FULL)
    _set_team(db, user, p, team)
    audit(db, user, "project.team", p, people=sorted(m.user_id for m in team))
    db.commit()
    db.refresh(p)
    return summary(db, user, p, today_of(settings), level(db, user, p.page))


# ---------------------------------------------------------------- the plan


def plan_out(db: Session, user: User, p: Project, settings: Settings) -> dict:
    today = today_of(settings)
    tasks = tasks_of(db, p)
    res, links = compute(db, p, tasks, today)
    calc = rollup(tasks, res.rows)
    pages, titles = Pages(db, user), titles_for(db, tasks)
    base = (p.baseline or {}).get("tasks", {})
    have = pages.level.get(p.page_id, 0)
    return {
        "project": summary(db, user, p, today, have), "settings": settings_of(p).model_dump(mode="json"), "today": today,
        "tasks": [{**task_out(t, pages, titles), "calc": calc.get(t.id), "base": base.get(str(t.id))} for t in tasks],
        "links": [{"id": k.id, "before_id": k.before_id, "after_id": k.after_id, "kind": k.kind, "lag": k.lag} for k in links],
        "length": res.length, "end": res.end if res.rows else None, "sd": res.sd,
        "cost": sum(t.cost or 0 for t in tasks if t.kind != "phase"),
        "baseline": {"at": p.baseline["at"], "end": p.baseline["end"]} if p.baseline else None,
    }


@router.get("/projects/{pid}/plan")
def get_plan(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return plan_out(db, user, project_for(db, user, pid), settings)


@router.put("/projects/{pid}/settings")
def put_settings(pid: int, data: PlanSettings, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid, EDIT)
    p.plan = data.model_dump(mode="json")
    db.commit()
    return plan_out(db, user, p, settings)


@router.get("/projects/{pid}/simulate")
def simulate(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid)
    acts, links, cal, now, _ = inputs(db, p, tasks_of(db, p), today_of(settings))
    if len(acts) > 2000:
        raise HTTPException(422, "projeto grande demais para simular")
    return engine.simulate(acts, links, cal, now, p.due)


@router.put("/projects/{pid}/baseline")
def save_baseline(pid: int, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Keep today's dates, to see later what slipped."""
    p = project_for(db, user, pid, EDIT)
    tasks = tasks_of(db, p)
    res, _ = compute(db, p, tasks, today_of(settings))
    calc = rollup(tasks, res.rows)
    p.baseline = {"at": utcnow().isoformat(), "end": res.end.isoformat(),
                  "tasks": {str(i): [c["start"].isoformat(), c["end"].isoformat()] for i, c in calc.items() if c["start"]}}
    db.commit()
    return plan_out(db, user, p, settings)


@router.delete("/projects/{pid}/baseline")
def drop_baseline(pid: int, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid, EDIT)
    p.baseline = {}
    db.commit()
    return plan_out(db, user, p, settings)


@router.get("/holidays/{year}")
def holidays(year: int):
    if not 1900 <= year <= 2200:
        raise HTTPException(422, "ano inválido")
    return engine.brazil_holidays(year)


# ---------------------------------------------------------------- tasks


class Check(BaseModel):
    text: str = Field(max_length=300)
    done: bool = False


class TaskPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=300)
    notes: str | None = Field(None, max_length=50000)
    kind: Literal["task", "milestone", "phase"] | None = None
    status: Literal["todo", "doing", "review", "done"] | None = None
    priority: int | None = Field(None, ge=0, le=2)
    progress: float | None = Field(None, ge=0, le=100)
    due: date | None = None
    checklist: list[Check] | None = Field(None, max_length=100)
    days: float | None = Field(None, ge=0, le=5000)
    best: float | None = Field(None, ge=0, le=5000)
    worst: float | None = Field(None, ge=0, le=5000)
    not_before: date | None = None
    started: date | None = None
    finished: date | None = None
    cost: float | None = Field(None, ge=0)
    color: str | None = Field(None, max_length=20, pattern=r"^$|^[a-z]+$|^#[0-9a-fA-F]{6}$")
    x: float | None = Field(None, ge=-1e6, le=1e6)
    y: float | None = Field(None, ge=-1e6, le=1e6)
    custom: dict[str, str | float | None] | None = Field(None, max_length=40)
    parent_id: int | None = None
    people: list[int] | None = Field(None, max_length=50)
    pages: list[int] | None = Field(None, max_length=100)


class TaskNew(TaskPatch):
    title: str = Field(min_length=1, max_length=300)
    project_id: int | None = None
    mentorship_id: int | None = None
    meeting_id: int | None = None
    after_id: int | None = None  # plan: also link it after this activity


NEVER_NULL = {"title", "notes", "kind", "status", "priority", "progress", "checklist", "days", "color", "custom", "people", "pages"}


def _apply(db: Session, user: User, t: Task, new: dict, today: date) -> None:
    new = {k: v for k, v in new.items() if not (v is None and k in NEVER_NULL)}
    people, pages = new.pop("people", None), new.pop("pages", None)
    if "parent_id" in new and new["parent_id"] is not None:
        up = db.get(Task, new["parent_id"])
        if up is None or up.project_id != t.project_id or up.kind != "phase":
            raise HTTPException(422, "uma etapa só entra numa fase do mesmo projeto")
        while up is not None:
            if up.id == t.id:
                raise HTTPException(422, "não dá para pôr uma fase dentro dela mesma")
            up = db.get(Task, up.parent_id) if up.parent_id else None
    kind = new.get("kind", t.kind)
    if kind == "phase" and t.kind != "phase" and t.id:
        db.execute(delete(TaskLink).where(or_(TaskLink.before_id == t.id, TaskLink.after_id == t.id)))
    if kind != "phase" and t.kind == "phase" and t.id and db.scalar(select(Task.id).where(Task.parent_id == t.id).limit(1)):
        raise HTTPException(422, "esta fase tem etapas dentro; tire-as antes")
    was = t.status
    for k, v in new.items():
        setattr(t, k, v)
    # the estimates must make sense together
    if t.best is not None and t.worst is not None and not t.best <= t.days <= t.worst:
        raise HTTPException(422, "as estimativas precisam seguir a ordem: melhor caso ≤ mais provável ≤ pior caso")
    if t.started and t.finished and t.finished < t.started:
        raise HTTPException(422, "a data de término vem antes da de início")
    # what the person says in one place shows in the others
    if t.status != was:
        if t.status == "done":
            t.progress = 100
            t.finished = t.finished or today
            t.started = t.started or min(today, t.finished)
        else:
            t.finished = None
            if was == "done" and "progress" not in new:
                t.progress = 0 if t.status == "todo" else 90
            if t.status == "todo":
                t.started = None if "started" not in new else t.started
            elif not t.started:
                t.started = today
    elif "progress" in new and t.status == "todo" and t.progress > 0:
        t.status, t.started = "doing", t.started or today
    if people is not None:
        users = people_here(db, set(people))
        if t.project_id is not None:
            for u in users.values():
                if not level(db, u, t.project.page):
                    raise HTTPException(422, f"{u.display_name} não está na equipe do projeto")
        had = {x.user_id for x in t.people}
        t.people = [x for x in t.people if x.user_id in users] + [TaskPerson(user_id=i) for i in users if i not in had]
        db.flush()
        tell = [u for i, u in users.items() if i not in had and i != user.id]
        if tell and t.status != "done":
            link = f"/projects/{t.project_id}?task={t.id}" if t.project_id else f"/tasks?task={t.id}"
            notify(db, tell, "task.assigned", link, title=t.title, by=user.display_name)
    if pages is not None:
        had = {x.entry_id for x in t.pages}
        for eid in set(pages) - had:
            get_entry(db, user, eid)  # only pages the person can open
        mine = Pages(db, user)
        # links to pages this person can't see stay: they didn't know they were removing them
        t.pages = [x for x in t.pages if x.entry_id in pages or x.entry_id not in mine] + [TaskPage(entry_id=i) for i in set(pages) - had]
    t.updated_at = utcnow()


def _reply(db: Session, user: User, t: Task, settings: Settings, plan: bool) -> dict:
    if plan and t.project_id:
        return {**plan_out(db, user, t.project, settings), "task_id": t.id}
    return task_out(t, Pages(db, user), titles_for(db, [t]))


@router.post("/tasks", status_code=201)
def create_task(data: TaskNew, plan: bool = False, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    new = data.model_dump(exclude_unset=True)
    after, pid, mid, meeting = new.pop("after_id", None), new.pop("project_id", None), new.pop("mentorship_id", None), new.pop("meeting_id", None)
    if pid is not None:
        project_for(db, user, pid, EDIT)
    if mid is not None:
        m = db.get(Mentorship, mid)
        if m is None or m.status != "active" or user.id not in (m.advisor_id, m.student_id):
            raise HTTPException(404, "orientação não encontrada")
        from .models import Meeting

        if meeting is not None and ((mt := db.get(Meeting, meeting)) is None or mt.mentorship_id != mid):
            raise HTTPException(404, "reunião não encontrada")
    else:
        meeting = None
    last = db.scalar(select(func.max(Task.position)).where(Task.project_id == pid if pid else Task.project_id.is_(None))) or 0
    t = Task(project_id=pid, mentorship_id=mid, meeting_id=meeting, title=data.title, kind="task", status="todo", days=1, progress=0, priority=1,
             position=last + 1, created_by_id=user.id, notes="", color="", custom={}, checklist=[])
    db.add(t)
    db.flush()
    _apply(db, user, t, new, today_of(settings))
    if after is not None and pid is not None:
        _link(db, t.project, after, t.id, "FS", 0)
    audit(db, user, "task.create", t, project_id=pid)
    db.commit()
    db.refresh(t)
    return _reply(db, user, t, settings, plan)


OWN = {"status", "progress", "checklist", "started", "finished"}


@router.patch("/tasks/{tid}")
def patch_task(tid: int, data: TaskPatch, plan: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db),
               settings: Settings = Depends(get_settings)):
    t = task_for(db, user, tid)
    new = data.model_dump(exclude_unset=True)
    if task_level(db, user, t) < EDIT and not (set(new) <= OWN and any(x.user_id == user.id for x in t.people)):
        raise HTTPException(403, "você pode ver esta tarefa, mas não mudá-la")
    was = t.status
    _apply(db, user, t, new, today_of(settings))
    if t.status != was and t.status in ("review", "done") and t.created_by_id != user.id and t.created_by:
        link = f"/projects/{t.project_id}?task={t.id}" if t.project_id else f"/tasks?task={t.id}"
        if task_level(db, t.created_by, t):
            notify(db, [t.created_by], "task." + t.status, link, title=t.title, by=user.display_name)
    db.commit()
    db.refresh(t)
    return _reply(db, user, t, settings, plan)


@router.delete("/tasks/{tid}")
def delete_task(tid: int, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """A phase leaves what is inside it one level up."""
    t = task_for(db, user, tid, EDIT)
    if t.project_id is None and t.created_by_id != user.id:
        raise HTTPException(403, "só quem criou a tarefa pode apagá-la")
    p = t.project
    for k in db.scalars(select(Task).where(Task.parent_id == t.id)):
        k.parent_id = t.parent_id
    audit(db, user, "task.delete", t, title=t.title, project_id=t.project_id)
    db.delete(t)
    db.commit()
    return plan_out(db, user, p, settings) if p else {}


class LinkIn(BaseModel):
    before_id: int
    after_id: int
    kind: Literal["FS", "SS", "FF", "SF"] = "FS"
    lag: float = Field(0, ge=-1000, le=1000)


def _link(db: Session, p: Project, before: int, after: int, kind: str, lag: float) -> None:
    ends = {t.id: t for t in db.scalars(select(Task).where(Task.id.in_((before, after)), Task.project_id == p.id))}
    if before == after or len(ends) != 2:
        raise HTTPException(422, "escolha duas etapas diferentes deste projeto")
    if any(t.kind == "phase" for t in ends.values()):
        raise HTTPException(422, "ligue as etapas de dentro da fase, não a fase")
    k = db.scalar(select(TaskLink).where(TaskLink.before_id == before, TaskLink.after_id == after))
    if k is None:
        k = TaskLink(project_id=p.id, before_id=before, after_id=after)
        db.add(k)
    k.kind, k.lag = kind, lag
    db.flush()
    ids = db.scalars(select(Task.id).where(Task.project_id == p.id)).all()
    links = [engine.Link(x.before_id, x.after_id) for x in db.scalars(select(TaskLink).where(TaskLink.project_id == p.id))]
    try:
        engine.order_of(ids, links)
    except engine.Cycle as e:
        db.rollback()
        raise HTTPException(409, str(e)) from None


@router.put("/projects/{pid}/links")
def put_link(pid: int, data: LinkIn, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid, EDIT)
    _link(db, p, data.before_id, data.after_id, data.kind, data.lag)
    db.commit()
    return plan_out(db, user, p, settings)


@router.delete("/projects/{pid}/links/{lid}")
def delete_link(pid: int, lid: int, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid, EDIT)
    db.execute(delete(TaskLink).where(TaskLink.id == lid, TaskLink.project_id == p.id))
    db.commit()
    return plan_out(db, user, p, settings)


class Place(BaseModel):
    id: int
    parent_id: int | None = None


@router.put("/projects/{pid}/order")
def put_order(pid: int, rows: list[Place], user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The whole list, in order, each with its phase."""
    p = project_for(db, user, pid, EDIT)
    tasks = {t.id: t for t in tasks_of(db, p)}
    if {r.id for r in rows} != set(tasks) or len(rows) != len(tasks):
        raise HTTPException(409, "o plano mudou enquanto você mexia; tente de novo")
    up = {r.id: r.parent_id for r in rows}
    for i, par in up.items():
        seen = {i}
        while par is not None:
            if par in seen or par not in tasks or tasks[par].kind != "phase":
                raise HTTPException(422, "uma etapa só entra numa fase do mesmo projeto")
            seen.add(par)
            par = up[par]
    for n, r in enumerate(rows):
        tasks[r.id].position, tasks[r.id].parent_id = n, r.parent_id
    db.commit()
    return plan_out(db, user, p, settings)


class Positions(BaseModel):
    spots: dict[int, tuple[float, float] | None] = Field(max_length=5000)


@router.put("/projects/{pid}/positions")
def put_positions(pid: int, data: Positions, user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Where each box of the network sits; null = back to the automatic place."""
    p = project_for(db, user, pid, EDIT)
    for t in tasks_of(db, p):
        if t.id in data.spots:
            t.x, t.y = data.spots[t.id] or (None, None)
    db.commit()
    return plan_out(db, user, p, settings)


class RowIn(BaseModel):
    """A line of a template or of a pasted table. `after` points to other lines by their key."""

    key: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=300)
    kind: Literal["task", "milestone", "phase"] = "task"
    phase: str = Field("", max_length=40)
    days: float = Field(1, ge=0, le=5000)
    best: float | None = Field(None, ge=0, le=5000)
    worst: float | None = Field(None, ge=0, le=5000)
    after: list[str] = Field([], max_length=50)  # "A", "A SS+2", "B FF-1"
    notes: str = Field("", max_length=20000)
    cost: float | None = Field(None, ge=0)


@router.post("/projects/{pid}/import")
def import_rows(pid: int, rows: list[RowIn], user: User = Depends(writer), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    import re

    p = project_for(db, user, pid, EDIT)
    if not rows or len(rows) > 1000:
        raise HTTPException(422, "a lista precisa ter entre 1 e 1000 linhas")
    made: dict[str, Task] = {}
    pos = (db.scalar(select(func.max(Task.position)).where(Task.project_id == p.id)) or 0) + 1
    for n, r in enumerate(rows):
        if r.key.lower() in made:
            raise HTTPException(422, f"o código {r.key} aparece duas vezes")
        if r.best is not None and r.worst is not None and not r.best <= r.days <= r.worst:
            raise HTTPException(422, f"{r.title}: melhor caso ≤ mais provável ≤ pior caso")
        t = Task(project_id=p.id, kind=r.kind, title=r.title, days=0 if r.kind == "milestone" else r.days, best=r.best, worst=r.worst,
                 notes=r.notes, cost=r.cost, position=pos + n, created_by_id=user.id)
        db.add(t)
        made[r.key.lower()] = t
    db.flush()
    links, pairs = [], set()
    for r in rows:
        t = made[r.key.lower()]
        if r.phase:
            up = made.get(r.phase.lower())
            if up is None or up.kind != "phase" or up is t:
                raise HTTPException(422, f"{r.title}: a fase {r.phase} não está na lista")
            t.parent_id = up.id
        for dep in r.after:
            m = re.fullmatch(r"\s*(.+?)\s*(?:\b(FS|SS|FF|SF|TI|II|TT|IT)\b\s*)?([+-]\s*\d+(?:[.,]\d+)?)?\s*", dep, re.IGNORECASE)
            key = dep.strip().lower() if dep.strip().lower() in made else (m.group(1).lower() if m else "")
            other = made.get(key)
            if other is None or other is t:
                raise HTTPException(422, f"{r.title}: não achei a etapa {dep!r}, de que ela depende")
            if "phase" in (other.kind, t.kind):
                raise HTTPException(422, f"{r.title}: ligue as etapas de dentro da fase, não a fase")
            kind, lag = "FS", 0.0
            if key != dep.strip().lower():
                kind = (m.group(2) or "FS").upper()
                # Portuguese names: T = término, I = início
                kind = {"TI": "FS", "II": "SS", "TT": "FF", "IT": "SF"}.get(kind, kind)
                lag = float((m.group(3) or "0").replace(" ", "").replace(",", "."))
            if (other.id, t.id) in pairs:
                continue
            pairs.add((other.id, t.id))
            links.append(TaskLink(project_id=p.id, before_id=other.id, after_id=t.id, kind=kind, lag=lag))
    try:
        engine.order_of([t.id for t in made.values()], [engine.Link(k.before_id, k.after_id) for k in links])
    except engine.Cycle as e:
        db.rollback()
        raise HTTPException(422, str(e)) from None
    for t in made.values():  # phases inside phases must not loop either
        seen, up = set(), t
        while up is not None and up.parent_id:
            if up.id in seen:
                db.rollback()
                raise HTTPException(422, "há fases dentro delas mesmas")
            seen.add(up.id)
            up = next((x for x in made.values() if x.id == up.parent_id), None)
    db.add_all(links)
    audit(db, user, "project.import", p, rows=len(rows))
    db.commit()
    return plan_out(db, user, p, settings)


@router.get("/projects/{pid}/plan.csv")
def plan_csv(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = project_for(db, user, pid)
    out = plan_out(db, user, p, settings)
    number = {t["id"]: n + 1 for n, t in enumerate(out["tasks"])}
    into = defaultdict(list)
    for k in out["links"]:
        into[k["after_id"]].append(f"{number[k['before_id']]}" + (f" {k['kind']}{k['lag']:+g}" if k["kind"] != "FS" or k["lag"] else ""))
    fields = out["settings"]["fields"]
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")

    def safe(v):  # a spreadsheet would run text that starts like a formula
        v = "" if v is None else v
        return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t" else v

    def num(v):
        return "" if v is None else f"{v:g}".replace(".", ",")

    w.writerow(["Nº", "Fase", "Etapa", "Tipo", "Dias", "Melhor caso", "Pior caso", "Depende de", "Início", "Fim", "Folga (dias)", "Crítica",
                "Situação", "Progresso (%)", "Pessoas", "Custo", *(safe(f["name"]) for f in fields)])
    kinds = {"task": "etapa", "milestone": "marco", "phase": "fase"}
    states = {"todo": "a fazer", "doing": "em andamento", "review": "em revisão", "done": "concluída"}
    for t in out["tasks"]:
        c = t["calc"] or {}
        w.writerow([number[t["id"]], number.get(t["parent_id"], ""), safe(t["title"]), kinds[t["kind"]], num(t["days"]) if t["kind"] == "task" else "",
                    num(t["best"]), num(t["worst"]), ", ".join(into[t["id"]]), c.get("start") or "", c.get("end") or "",
                    num(round(c["slack"], 2)) if c.get("slack") is not None else "", "sim" if c.get("critical") else "", states[t["status"]],
                    num(round(c.get("progress", 0))), safe(", ".join(x["name"] for x in t["people"])), num(t["cost"]),
                    *(safe(t["custom"].get(f["id"])) for f in fields)])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="plano-{pid}.csv"'})


class ReportIn(BaseModel):
    """What the app can't know, written by who makes the report, and what else goes in it."""

    to: str = Field("", max_length=200)
    process: str = Field("", max_length=120)
    since: date | None = None
    until: date | None = None
    done: str = Field("", max_length=30000)
    results: str = Field("", max_length=30000)
    problems: str = Field("", max_length=30000)
    next: str = Field("", max_length=30000)
    pages: bool = False  # the titles of the notebook pages of the project
    funds: bool = False


@router.post("/projects/{pid}/report.pdf")
def report_pdf(pid: int, data: ReportIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    from ..team.funds import grants_for

    p, today = project_for(db, user, pid), today_of(settings)
    until = data.until or today
    if data.since and until < data.since:
        raise HTTPException(422, "o fim do período vem antes do início")
    pages = []
    if data.pages:
        # only what the team sees: a page somebody keeps private inside the project isn't for the agency
        rows = get_project(pid, user, db, settings)["pages"]
        tree = Pages(db, user)
        pages = [x for x in rows if p.page_id in tree.path(x["id"]) and (data.since is None or x["updated_at"].date() >= data.since) and x["updated_at"].date() <= until]
    grants = [g for g in grants_for(db, user, today) if g["project_id"] == p.id] if data.funds else []
    out = report.make(plan_out(db, user, p, settings), data.model_dump(), pages, grants, data.since, until, user.display_name)
    return Response(out, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="relatorio-projeto-{pid}.pdf"'})


# ---------------------------------------------------------------- my tasks and the calendar


def my_tasks(db: Session, user: User, today: date, done: bool = False) -> list[dict]:
    """Activities and tasks assigned to me, with their dates, plus the ones I wrote for nobody in particular."""
    ids = set(db.scalars(select(TaskPerson.task_id).where(TaskPerson.user_id == user.id)))
    ids |= set(db.scalars(select(Task.id).where(Task.created_by_id == user.id, Task.project_id.is_(None), ~Task.people.any())))
    stmt = select(Task).where(Task.id.in_(ids), Task.kind != "phase").options(*LOAD)
    stmt = stmt.where(Task.status == "done", Task.updated_at > utcnow() - timedelta(days=60)) if done else stmt.where(Task.status != "done")
    rows = list(db.scalars(stmt))
    return _dated(db, user, rows, today)


def _dated(db: Session, user: User, rows: list[Task], today: date) -> list[dict]:
    pages, titles = Pages(db, user), titles_for(db, rows)
    plans: dict[int, dict] = {}
    out = []
    for t in rows:
        calc = None
        if t.project_id is not None:
            if t.project.page_id not in pages or t.project.archived:
                continue
            if t.project_id not in plans:
                mates = tasks_of(db, t.project)
                plans[t.project_id] = rollup(mates, compute(db, t.project, mates, today)[0].rows)
            calc = plans[t.project_id].get(t.id)
        until = t.due or (calc["end"] if calc else None)
        out.append({**task_out(t, pages, titles), "calc": calc, "until": until, "late": bool(until and until < today and t.status != "done"),
                    "project": {"id": t.project_id, "name": t.project.name} if t.project_id else None})
    return sorted(out, key=lambda t: (t["until"] or date.max, -t["priority"], t["id"]))


@router.get("/tasks")
def list_tasks(scope: Literal["mine", "done", "given"] = "mine", user: User = Depends(current_user), db: Session = Depends(get_db),
               settings: Settings = Depends(get_settings)):
    today = today_of(settings)
    if scope == "given":  # what I asked of other people, outside project plans
        rows = db.scalars(select(Task).where(Task.created_by_id == user.id, Task.project_id.is_(None), Task.status != "done",
                                             Task.people.any(TaskPerson.user_id != user.id)).options(*LOAD))
        return _dated(db, user, list(rows), today)
    return my_tasks(db, user, today, scope == "done")


@router.get("/tasks/{tid}")
def get_task(tid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return (_dated(db, user, [task_for(db, user, tid)], today_of(settings)) or [None])[0]


@router.get("/pages/{eid}/tasks")
def page_tasks(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Activities this notebook page is about."""
    get_entry(db, user, eid)
    rows = [t for t in db.scalars(select(Task).join(TaskPage).where(TaskPage.entry_id == eid).options(*LOAD)) if task_level(db, user, t)]
    return _dated(db, user, rows, today_of(settings))

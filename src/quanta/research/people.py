"""Advising: who advises whom, academic deadlines, meetings, and pages sent for review.

Being someone's advisor opens none of their pages. The advisor sees the pages of the projects both are in, what the
student shares, and what the student sends for review."""

from datetime import date as Day
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..labs.models import LabMembership
from ..notebook.access import EDIT, Pages, get_entry, level
from ..notebook.models import Entry, Project, ProjectMember, ReviewRequest
from ..team.common import mails
from .models import Deadline, Meeting, Mentorship, Task, TaskPerson
from .projects import LOAD, _dated, people_here, person, today_of, writer

router = APIRouter(prefix="/api/research", dependencies=[Depends(current_user), Depends(mails)])

Level = Literal["undergrad", "masters", "phd", "postdoc", "staff", "other"]


def _out(m: Mentorship, user: User) -> dict:
    return {"id": m.id, "advisor": person(m.advisor), "student": person(m.student), "role": m.role, "level": m.level, "topic": m.topic,
            "scholarship": m.scholarship, "start": m.start, "end": m.end, "status": m.status, "i_advise": m.advisor_id == user.id,
            "can_accept": m.status == "pending" and user.id in (m.advisor_id, m.student_id) and user.id != m.asked_by_id}


def _mentorship(db: Session, user: User, mid: int, active: bool = False) -> Mentorship:
    m = db.get(Mentorship, mid)
    if m is None or user.id not in (m.advisor_id, m.student_id):
        raise HTTPException(404, "orientação não encontrada")
    if active and m.status != "active":
        raise HTTPException(409, "esta orientação ainda não foi aceita ou já terminou")
    return m


def advises(db: Session, user: User, student_id: int) -> bool:
    return db.scalar(select(Mentorship.id).where(Mentorship.advisor_id == user.id, Mentorship.student_id == student_id,
                                                 Mentorship.status == "active").limit(1)) is not None


class MentorshipIn(BaseModel):
    level: Level = "masters"
    role: Literal["advisor", "coadvisor"] = "advisor"
    topic: str = Field("", max_length=300)
    scholarship: str = Field("", max_length=120)
    start: Day | None = None
    end: Day | None = None


class MentorshipNew(MentorshipIn):
    person_id: int
    i_advise: bool = True


@router.get("/mentorships")
def list_mentorships(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    today = today_of(settings)
    rows = list(db.scalars(select(Mentorship).where(or_(Mentorship.advisor_id == user.id, Mentorship.student_id == user.id)).order_by(Mentorship.id)))
    pages = Pages(db, user)
    return [{**_out(m, user), **(_glance(db, user, m, today, pages) if m.status == "active" and m.advisor_id == user.id else {})} for m in rows]


def _glance(db: Session, user: User, m: Mentorship, today: Day, pages: Pages) -> dict:
    tasks = _tasks(db, user, m, today)
    next_ = db.scalar(select(Deadline).where(Deadline.student_id == m.student_id, Deadline.done.is_(False)).order_by(Deadline.date).limit(1))
    met = db.scalar(select(Meeting.at).where(Meeting.mentorship_id == m.id, Meeting.at <= utcnow()).order_by(Meeting.at.desc()).limit(1))
    soon = db.scalar(select(Meeting.at).where(Meeting.mentorship_id == m.id, Meeting.at > utcnow()).order_by(Meeting.at).limit(1))
    wrote = db.scalar(select(Entry.updated_at).where(Entry.created_by_id == m.student_id, Entry.id.in_(list(pages.level)))
                      .order_by(Entry.updated_at.desc()).limit(1))
    return {"open": sum(t["status"] != "done" for t in tasks), "late": sum(t["late"] for t in tasks),
            "to_review": db.query(ReviewRequest).filter_by(author_id=m.student_id, reviewer_id=user.id, status="pending").count(),
            "deadline": _deadline(next_, today) if next_ else None, "last_meeting": met, "next_meeting": soon, "last_page": wrote}


def _tasks(db: Session, user: User, m: Mentorship, today: Day) -> list[dict]:
    """The student's tasks both can see: from common projects and from the advising itself."""
    rows = db.scalars(select(Task).where(Task.kind != "phase", or_(
        Task.mentorship_id == m.id,
        Task.project_id.is_not(None) & Task.people.any(TaskPerson.user_id == m.student_id))).options(*LOAD))
    keep = [t for t in rows if t.status != "done" or t.updated_at > utcnow() - timedelta(days=30)]
    return _dated(db, user, keep, today)


@router.post("/mentorships", status_code=201)
def create_mentorship(data: MentorshipNew, user: User = Depends(writer), db: Session = Depends(get_db)):
    other = people_here(db, {data.person_id})[data.person_id]
    if other.id == user.id:
        raise HTTPException(422, "escolha outra pessoa")
    adv, stu = (user, other) if data.i_advise else (other, user)
    if db.scalar(select(Mentorship.id).where(Mentorship.advisor_id == adv.id, Mentorship.student_id == stu.id, Mentorship.status != "ended")):
        raise HTTPException(409, "esta orientação já está registrada")
    # the head of a laboratory doesn't need to ask its own members
    heads = select(LabMembership.lab_id).where(LabMembership.user_id == user.id, LabMembership.role == "head")
    ours = data.i_advise and db.scalar(select(LabMembership.id).where(LabMembership.user_id == stu.id, LabMembership.lab_id.in_(heads)).limit(1))
    m = Mentorship(advisor_id=adv.id, student_id=stu.id, asked_by_id=user.id, status="active" if ours else "pending",
                   **data.model_dump(exclude={"person_id", "i_advise"}))
    db.add(m)
    db.flush()
    notify(db, [other], "mentorship.added" if ours else "mentorship.asked", "/advising", by=user.display_name)
    audit(db, user, "mentorship.create", m, advisor=adv.id, student=stu.id)
    db.commit()
    return _out(m, user)


@router.post("/mentorships/{mid}/accept")
def accept(mid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _mentorship(db, user, mid)
    if not _out(m, user)["can_accept"]:
        raise HTTPException(409, "esta orientação não está esperando a sua resposta")
    m.status = "active"
    notify(db, [m.student if user.id == m.advisor_id else m.advisor], "mentorship.accepted", "/advising", by=user.display_name)
    db.commit()
    return _out(m, user)


@router.post("/mentorships/{mid}/end", status_code=204)
def end(mid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Refuse, withdraw or finish. Either side can do it."""
    m = _mentorship(db, user, mid)
    if m.status == "pending":
        db.delete(m)
    else:
        m.status = "ended"
        audit(db, user, "mentorship.end", m)
        notify(db, [m.student if user.id == m.advisor_id else m.advisor], "mentorship.ended", "/advising", by=user.display_name)
    db.commit()


@router.put("/mentorships/{mid}")
def update(mid: int, data: MentorshipIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _mentorship(db, user, mid)
    for k, v in data.model_dump().items():
        setattr(m, k, v)
    db.commit()
    return _out(m, user)


@router.get("/mentorships/{mid}")
def get_mentorship(mid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    m = _mentorship(db, user, mid)
    if m.status == "pending":
        return _out(m, user)
    today, pages = today_of(settings), Pages(db, user)
    both = select(ProjectMember.project_id).where(ProjectMember.user_id == m.student_id)
    projects = [p for p in db.scalars(select(Project).where(Project.id.in_(both), Project.archived.is_(False))) if p.page_id in pages]
    recent = db.scalars(select(Entry).where(Entry.created_by_id == m.student_id, Entry.id.in_(list(pages.level)))
                        .order_by(Entry.updated_at.desc()).limit(12)).all()
    reviews = db.scalars(select(ReviewRequest).where(ReviewRequest.author_id == m.student_id, ReviewRequest.reviewer_id == m.advisor_id,
                                                     ReviewRequest.status != "cancelled").order_by(ReviewRequest.id.desc()).limit(30))
    active = m.status == "active"
    return {**_out(m, user), "tasks": _tasks(db, user, m, today) if active else [],
            "projects": [{"id": p.id, "name": p.name, "status": p.status} for p in projects],
            "deadlines": [_deadline(d, today) for d in db.scalars(select(Deadline).where(Deadline.student_id == m.student_id).order_by(Deadline.date))] if active else [],
            "meetings": [_meeting(x) for x in db.scalars(select(Meeting).where(Meeting.mentorship_id == m.id).order_by(Meeting.at.desc()))],
            "reviews": [_review(db, r, user) for r in reviews],
            "pages": [{"id": e.id, "title": e.head.title, "icon": e.icon, "updated_at": e.updated_at} for e in recent]}


# ---------------------------------------------------------------- deadlines


class DeadlineIn(BaseModel):
    student_id: int | None = None  # None: me
    kind: Literal["qualifying", "defense", "report", "scholarship", "credits", "paper", "other"] = "other"
    title: str = Field("", max_length=200)
    date: Day
    done: bool = False


def _deadline(d: Deadline, today: Day) -> dict:
    return {"id": d.id, "student_id": d.student_id, "student": d.student.display_name, "kind": d.kind, "title": d.title, "date": d.date,
            "done": d.done, "days_left": (d.date - today).days}


def _deadline_for(db: Session, user: User, did: int) -> Deadline:
    d = db.get(Deadline, did)
    if d is None or not (d.student_id == user.id or advises(db, user, d.student_id)):
        raise HTTPException(404, "prazo não encontrado")
    return d


def deadlines_of(db: Session, user: User, today: Day, done: bool = False) -> list[dict]:
    """Mine and my students'."""
    mine = select(Mentorship.student_id).where(Mentorship.advisor_id == user.id, Mentorship.status == "active")
    stmt = select(Deadline).where(or_(Deadline.student_id == user.id, Deadline.student_id.in_(mine))).order_by(Deadline.date)
    if not done:
        stmt = stmt.where(Deadline.done.is_(False))
    return [_deadline(d, today) for d in db.scalars(stmt)]


@router.get("/deadlines")
def list_deadlines(done: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return deadlines_of(db, user, today_of(settings), done)


@router.post("/deadlines", status_code=201)
def add_deadline(data: DeadlineIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    sid = data.student_id or user.id
    if sid != user.id and not advises(db, user, sid):
        raise HTTPException(403, "só o próprio aluno ou quem orienta marca prazos")
    d = Deadline(**{**data.model_dump(), "student_id": sid})
    db.add(d)
    db.flush()
    if sid != user.id:
        notify(db, [d.student], "deadline.added", "/advising", by=user.display_name, date=d.date.strftime("%d/%m/%Y"), title=d.title)
    db.commit()
    return _deadline(d, today_of(settings))


@router.put("/deadlines/{did}")
def update_deadline(did: int, data: DeadlineIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    d = _deadline_for(db, user, did)
    for k, v in data.model_dump(exclude={"student_id"}).items():
        setattr(d, k, v)
    db.commit()
    return _deadline(d, today_of(settings))


@router.delete("/deadlines/{did}", status_code=204)
def delete_deadline(did: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_deadline_for(db, user, did))
    db.commit()


# ---------------------------------------------------------------- meetings


class MeetingIn(BaseModel):
    at: datetime
    notes: str = Field("", max_length=50000)


def _meeting(x: Meeting) -> dict:
    return {"id": x.id, "mentorship_id": x.mentorship_id, "at": x.at, "notes": x.notes}


def _aware(at: datetime) -> datetime:
    if at.tzinfo is None:
        raise HTTPException(422, "a data precisa do fuso horário")
    return at


@router.post("/mentorships/{mid}/meetings", status_code=201)
def add_meeting(mid: int, data: MeetingIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _mentorship(db, user, mid, active=True)
    x = Meeting(mentorship_id=m.id, at=_aware(data.at), notes=data.notes, created_by_id=user.id)
    db.add(x)
    if x.at > utcnow():
        notify(db, [m.student if user.id == m.advisor_id else m.advisor], "meeting.added", "/advising", by=user.display_name, start=x.at)
    db.commit()
    return _meeting(x)


def _meeting_for(db: Session, user: User, xid: int) -> Meeting:
    x = db.get(Meeting, xid)
    if x is None:
        raise HTTPException(404, "reunião não encontrada")
    _mentorship(db, user, x.mentorship_id)
    return x


@router.put("/meetings/{xid}")
def update_meeting(xid: int, data: MeetingIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    x = _meeting_for(db, user, xid)
    x.at, x.notes = _aware(data.at), data.notes
    db.commit()
    return _meeting(x)


@router.delete("/meetings/{xid}", status_code=204)
def delete_meeting(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(_meeting_for(db, user, xid))
    db.commit()


# ---------------------------------------------------------------- pages sent for review


class ReviewIn(BaseModel):
    reviewer_id: int
    message: str = Field("", max_length=5000)


class DecideIn(BaseModel):
    status: Literal["approved", "changes"]
    reply: str = Field("", max_length=20000)


def _review(db: Session, r: ReviewRequest, user: User) -> dict:
    seen = level(db, user, r.entry)
    return {"id": r.id, "entry_id": r.entry_id, "title": r.entry.head.title if seen else "", "author": person(r.author), "reviewer": person(r.reviewer),
            "revision": r.revision_number, "current": r.entry.head.number if seen else r.revision_number, "message": r.message, "status": r.status,
            "reply": r.reply, "created_at": r.created_at, "decided_at": r.decided_at, "mine": r.author_id == user.id}


@router.post("/pages/{eid}/review", status_code=201)
def ask_review(eid: int, data: ReviewIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    e = get_entry(db, user, eid, EDIT)
    who = people_here(db, {data.reviewer_id})[data.reviewer_id]
    if who.id == user.id:
        raise HTTPException(422, "escolha outra pessoa")
    if not level(db, who, e) and e.created_by_id != user.id:
        raise HTTPException(403, "essa pessoa não tem acesso à página; só quem a criou pode enviá-la")
    for old in db.scalars(select(ReviewRequest).where(ReviewRequest.entry_id == e.id, ReviewRequest.reviewer_id == who.id,
                                                      ReviewRequest.status == "pending")):
        old.status = "cancelled"
    r = ReviewRequest(entry_id=e.id, author_id=user.id, reviewer_id=who.id, revision_number=e.head.number, message=data.message.strip(), status="pending")
    db.add(r)
    db.flush()
    notify(db, [who], "review.asked", f"/notebook/entries/{e.id}", title=e.head.title, by=user.display_name)
    audit(db, user, "review.ask", r, entry_id=e.id, reviewer=who.id)
    db.commit()
    return _review(db, r, user)


def reviews_for(db: Session, user: User) -> list[dict]:
    rows = db.scalars(select(ReviewRequest).where(or_(ReviewRequest.reviewer_id == user.id, ReviewRequest.author_id == user.id),
                                                  ReviewRequest.status != "cancelled").order_by(ReviewRequest.id.desc()).limit(200))
    return [_review(db, r, user) for r in rows if r.entry.trashed_at is None]


@router.get("/reviews")
def list_reviews(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return reviews_for(db, user)


@router.get("/pages/{eid}/reviews")
def page_reviews(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_entry(db, user, eid)
    rows = db.scalars(select(ReviewRequest).where(ReviewRequest.entry_id == eid, ReviewRequest.status != "cancelled").order_by(ReviewRequest.id.desc()))
    return [_review(db, r, user) for r in rows]


@router.post("/reviews/{rid}/decide")
def decide(rid: int, data: DecideIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(ReviewRequest, rid)
    if r is None or r.reviewer_id != user.id or r.status == "cancelled":
        raise HTTPException(404, "pedido de revisão não encontrado")
    if data.status == "changes" and not data.reply.strip():
        raise HTTPException(422, "diga o que precisa mudar")
    r.status, r.reply, r.decided_at = data.status, data.reply.strip(), utcnow()
    r.revision_number = r.entry.head.number  # what was actually read
    notify(db, [r.author], "review." + data.status, f"/notebook/entries/{r.entry_id}", title=r.entry.head.title, by=user.display_name)
    audit(db, user, "review.decide", r, status=data.status, revision=r.revision_number)
    db.commit()
    return _review(db, r, user)


@router.delete("/reviews/{rid}", status_code=204)
def withdraw(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Takes the page back: the reviewer no longer opens it (unless they have access some other way)."""
    r = db.get(ReviewRequest, rid)
    if r is None or r.author_id != user.id:
        raise HTTPException(404, "pedido de revisão não encontrado")
    r.status = "cancelled"
    db.commit()

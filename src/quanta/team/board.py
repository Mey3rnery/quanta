"""Notice board, loans, and the checklists of who arrives and who leaves."""

from datetime import date as Day
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings, require
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..equipment.models import Booking, Equipment
from ..inventory.models import Item
from ..labs.api import is_lab_staff
from ..labs.models import LabMembership
from ..notebook.render import render_markdown
from ..research.models import Task, TaskPerson
from .common import lab_for, mails, member_of, my_labs, person, staff_of, today_in
from .models import Checklist, ChecklistTemplate, Loan, Notice, NoticeRead

router = APIRouter(prefix="/api/team", dependencies=[Depends(current_user), Depends(mails)])


# ---------------------------------------------------------------- notices


class NoticeIn(BaseModel):
    lab_id: int | None = None
    title: str = Field(min_length=1, max_length=200)
    body: str = Field("", max_length=20000)
    level: Literal["info", "warn", "urgent"] = "info"
    pinned: bool = False
    must_read: bool = False
    until: Day | None = None


def _may_post(db: Session, user: User, lab_id: int | None) -> None:
    if lab_id is None:
        if not user.can("admin"):
            raise HTTPException(403, "só o administrador avisa todos os laboratórios de uma vez")
    else:
        lab_for(db, user, lab_id, staff=True)


def _audience(db: Session, n: Notice) -> list[User]:
    stmt = select(User).where(User.active.is_(True), User.peer_id.is_(None))
    if n.lab_id:
        stmt = stmt.where(User.id.in_(select(LabMembership.user_id).where(LabMembership.lab_id == n.lab_id)))
    return list(db.scalars(stmt.order_by(User.username)))


def _may_edit(user: User, n: Notice) -> bool:
    return user.can("admin") or (n.lab is not None and is_lab_staff(n.lab, user))


def notices_for(db: Session, user: User, today: Day, old: bool = False) -> list[dict]:
    labs = [lab.id for lab in my_labs(db, user)]
    stmt = select(Notice).where(or_(Notice.lab_id.is_(None), Notice.lab_id.in_(labs)))
    stmt = stmt.where(Notice.until < today) if old else stmt.where(or_(Notice.until.is_(None), Notice.until >= today))
    rows = list(db.scalars(stmt.order_by(Notice.pinned.desc(), Notice.id.desc()).limit(100)))
    read = set(db.scalars(select(NoticeRead.notice_id).where(NoticeRead.user_id == user.id)))
    return [{"id": n.id, "lab": {"id": n.lab.id, "code": n.lab.code} if n.lab else None, "title": n.title, "body": n.body, "html": render_markdown(n.body),
             "level": n.level, "pinned": n.pinned, "must_read": n.must_read, "until": n.until, "by": person(n.created_by), "created_at": n.created_at,
             "read": n.id in read or n.created_by_id == user.id, "can_edit": _may_edit(user, n)} for n in rows]


@router.get("/notices")
def list_notices(old: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return notices_for(db, user, today_in(settings), old)


@router.post("/notices", status_code=201)
def post_notice(data: NoticeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _may_post(db, user, data.lab_id)
    n = Notice(**data.model_dump(), created_by_id=user.id)
    db.add(n)
    db.flush()
    notify(db, [u for u in _audience(db, n) if u.id != user.id], "notice.posted", "/board", lab=n.lab.code if n.lab else "Quanta", title=n.title, by=user.display_name)
    audit(db, user, "notice.post", n)
    db.commit()
    return {"id": n.id}


def _notice(db: Session, user: User, nid: int, edit: bool = False) -> Notice:
    n = db.get(Notice, nid)
    if n is None or not (n.lab_id is None or user.can("admin") or any(m.user_id == user.id for m in n.lab.memberships)):
        raise HTTPException(404, "aviso não encontrado")
    if edit and not _may_edit(user, n):
        raise HTTPException(403, "só o técnico ou o chefe do laboratório pode fazer isso")
    return n


@router.put("/notices/{nid}", status_code=204)
def edit_notice(nid: int, data: NoticeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = _notice(db, user, nid, edit=True)
    _may_post(db, user, data.lab_id)
    for k, v in data.model_dump().items():
        setattr(n, k, v)
    db.commit()


@router.delete("/notices/{nid}", status_code=204)
def delete_notice(nid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = _notice(db, user, nid, edit=True)
    audit(db, user, "notice.delete", n, title=n.title)
    db.delete(n)
    db.commit()


@router.post("/notices/{nid}/read", status_code=204)
def read_notice(nid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = _notice(db, user, nid)
    if db.get(NoticeRead, (n.id, user.id)) is None:
        db.add(NoticeRead(notice_id=n.id, user_id=user.id))
        db.commit()


@router.get("/notices/{nid}/readers")
def readers(nid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = _notice(db, user, nid, edit=True)
    when = dict(db.execute(select(NoticeRead.user_id, NoticeRead.at).where(NoticeRead.notice_id == n.id)).all())
    return [{**person(u), "at": when.get(u.id)} for u in _audience(db, n) if u.id != n.created_by_id]


# ---------------------------------------------------------------- loans


class LoanIn(BaseModel):
    lab_id: int
    way: Literal["out", "in"] = "out"
    what: str = Field(min_length=1, max_length=300)
    item_id: int | None = None
    equipment_id: int | None = None
    person_id: int | None = None
    outside: str = Field("", max_length=200)
    contact: str = Field("", max_length=200)
    taken: Day | None = None
    due: Day | None = None
    note: str = Field("", max_length=1000)


def loan_out(x: Loan, user: User, today: Day) -> dict:
    return {"id": x.id, "lab_id": x.lab_id, "lab_code": x.lab.code, "way": x.way, "what": x.what, "item_id": x.item_id, "equipment_id": x.equipment_id,
            "person": person(x.person), "outside": x.outside, "contact": x.contact, "taken": x.taken, "due": x.due, "returned": x.returned, "note": x.note,
            "late": bool(x.due and not x.returned and x.due < today),
            "can_edit": is_lab_staff(x.lab, user) or x.created_by_id == user.id}


def _check_loan(db: Session, user: User, data: LoanIn) -> None:
    lab = lab_for(db, user, data.lab_id)
    if not user.can("member"):
        raise HTTPException(403, "convidados não registram empréstimos")
    if not data.person_id and not data.outside.strip():
        raise HTTPException(422, "diga com quem está")
    for model, ref in ((Item, data.item_id), (Equipment, data.equipment_id)):
        if ref and ((row := db.get(model, ref)) is None or row.lab_id != lab.id):
            raise HTTPException(422, "o item é de outro laboratório")
    if data.person_id and ((u := db.get(User, data.person_id)) is None or not u.active):
        raise HTTPException(422, "pessoa não encontrada")
    if data.due and data.taken and data.due < data.taken:
        raise HTTPException(422, "a devolução vem antes da retirada")


@router.get("/loans")
def list_loans(returned: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    labs = [lab.id for lab in my_labs(db, user)]
    stmt = select(Loan).where(or_(Loan.lab_id.in_(labs), Loan.person_id == user.id))
    stmt = stmt.where(Loan.returned.is_not(None)).order_by(Loan.returned.desc()).limit(200) if returned else \
        stmt.where(Loan.returned.is_(None)).order_by(Loan.due.is_(None), Loan.due)
    return [loan_out(x, user, today_in(settings)) for x in db.scalars(stmt)]


@router.post("/loans", status_code=201)
def add_loan(data: LoanIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    _check_loan(db, user, data)
    x = Loan(**{**data.model_dump(), "taken": data.taken or today_in(settings)}, created_by_id=user.id)
    db.add(x)
    db.flush()
    if x.person_id and x.person_id != user.id:
        notify(db, [x.person], "loan.added", "/loans", what=x.what, by=user.display_name, date=x.due.strftime("%d/%m/%Y") if x.due else "")
    audit(db, user, "loan.add", x, what=x.what)
    db.commit()
    return loan_out(x, user, today_in(settings))


def _loan(db: Session, user: User, xid: int) -> Loan:
    x = db.get(Loan, xid)
    if x is None or not (x.person_id == user.id or any(m.user_id == user.id for m in x.lab.memberships) or user.can("admin")):
        raise HTTPException(404, "empréstimo não encontrado")
    if not (is_lab_staff(x.lab, user) or x.created_by_id == user.id):
        raise HTTPException(403, "só quem registrou o empréstimo ou o técnico pode mudá-lo")
    return x


@router.put("/loans/{xid}")
def edit_loan(xid: int, data: LoanIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    x = _loan(db, user, xid)
    _check_loan(db, user, data)
    for k, v in data.model_dump().items():
        setattr(x, k, v if k != "taken" else v or x.taken)
    db.commit()
    return loan_out(x, user, today_in(settings))


class ReturnIn(BaseModel):
    returned: Day | None = None
    undo: bool = False


@router.post("/loans/{xid}/return")
def return_loan(xid: int, data: ReturnIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    x = _loan(db, user, xid)
    x.returned = None if data.undo else data.returned or today_in(settings)
    audit(db, user, "loan.return", x, what=x.what, undo=data.undo)
    db.commit()
    return loan_out(x, user, today_in(settings))


# ---------------------------------------------------------------- arrivals and departures


class StepIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    who: Literal["person", "staff"] = "person"


class ChecklistIn(BaseModel):
    lab_id: int
    user_id: int
    kind: Literal["in", "out"]
    items: list[StepIn] = Field(min_length=1, max_length=100)
    due: Day | None = None


def checklist_out(db: Session, c: Checklist, user: User) -> dict:
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_({i.get("by") for i in c.items if i.get("by")})))}
    return {"id": c.id, "lab": {"id": c.lab.id, "code": c.lab.code}, "user": person(c.user), "kind": c.kind, "due": c.due, "closed_at": c.closed_at,
            "items": [{"text": i["text"], "who": i["who"], "at": i.get("at"), "by": names.get(i.get("by"))} for i in c.items],
            "done": sum(bool(i.get("at")) for i in c.items), "staff": is_lab_staff(c.lab, user), "mine": c.user_id == user.id}


@router.get("/checklist-templates/{lab_id}")
def get_templates(lab_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab_for(db, user, lab_id, staff=True)
    return {t.kind: t.items for t in db.scalars(select(ChecklistTemplate).where(ChecklistTemplate.lab_id == lab_id))}


@router.put("/checklist-templates/{lab_id}/{kind}", status_code=204)
def put_template(lab_id: int, kind: Literal["in", "out"], items: list[StepIn], user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab_for(db, user, lab_id, staff=True)
    t = db.scalar(select(ChecklistTemplate).where(ChecklistTemplate.lab_id == lab_id, ChecklistTemplate.kind == kind))
    if t is None:
        t = ChecklistTemplate(lab_id=lab_id, kind=kind)
        db.add(t)
    t.items = [i.model_dump() for i in items]
    db.commit()


@router.get("/checklists")
def list_checklists(closed: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    labs = [lab.id for lab in my_labs(db, user, staff=True)]
    stmt = select(Checklist).where(or_(Checklist.user_id == user.id, Checklist.lab_id.in_(labs)))
    stmt = stmt.where(Checklist.closed_at.is_not(None)) if closed else stmt.where(Checklist.closed_at.is_(None))
    return [checklist_out(db, c, user) for c in db.scalars(stmt.order_by(Checklist.id.desc()).limit(200))]


@router.post("/checklists", status_code=201)
def start_checklist(data: ChecklistIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = lab_for(db, user, data.lab_id, staff=True)
    who = member_of(db, lab, data.user_id)
    if db.scalar(select(Checklist.id).where(Checklist.lab_id == lab.id, Checklist.user_id == who.id, Checklist.kind == data.kind, Checklist.closed_at.is_(None))):
        raise HTTPException(409, "já existe uma lista aberta para essa pessoa")
    c = Checklist(lab_id=lab.id, user_id=who.id, kind=data.kind, due=data.due, items=[i.model_dump() for i in data.items], created_by_id=user.id)
    db.add(c)
    db.flush()
    notify(db, [u for u in [who] if u.id != user.id], "checklist." + data.kind, "/arrivals", lab=lab.code, by=user.display_name)
    audit(db, user, "checklist.start", c, user_id=who.id, kind=data.kind)
    db.commit()
    return checklist_out(db, c, user)


def _checklist(db: Session, user: User, cid: int, staff: bool = False) -> Checklist:
    c = db.get(Checklist, cid)
    if c is None or not (c.user_id == user.id or is_lab_staff(c.lab, user)):
        raise HTTPException(404, "lista não encontrada")
    if staff and not is_lab_staff(c.lab, user):
        raise HTTPException(403, "só o técnico ou o chefe do laboratório pode fazer isso")
    return c


class TickIn(BaseModel):
    on: bool


@router.put("/checklists/{cid}/items/{n}")
def tick(cid: int, n: int, data: TickIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _checklist(db, user, cid)
    if not 0 <= n < len(c.items):
        raise HTTPException(404, "item não encontrado")
    items = [dict(i) for i in c.items]
    if items[n]["who"] == "staff" and not is_lab_staff(c.lab, user):
        raise HTTPException(403, "este item é conferido pelo técnico ou pelo chefe")
    items[n]["at"], items[n]["by"] = (utcnow().isoformat(), user.id) if data.on else (None, None)
    was = all(i.get("at") for i in c.items)
    c.items = items
    if all(i.get("at") for i in items) and not was:
        notify(db, [u for u in staff_of(c.lab) if u.id != user.id], "checklist.complete", "/arrivals", lab=c.lab.code, user=c.user.display_name)
    db.commit()
    return checklist_out(db, c, user)


@router.post("/checklists/{cid}/close")
def close(cid: int, undo: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _checklist(db, user, cid, staff=True)
    c.closed_at = None if undo else utcnow()
    audit(db, user, "checklist.close", c, undo=undo)
    db.commit()
    return checklist_out(db, c, user)


def _holdings(db: Session, lab_id: int, uid: int, today: Day) -> dict:
    """Statements for what is in someone's name in this laboratory."""
    return {
        "items": select(Item).where(Item.lab_id == lab_id, Item.owner_id == uid, Item.status != "disposed"),
        "equipment": select(Equipment).where(Equipment.lab_id == lab_id, Equipment.responsible_id == uid),
        "bookings": select(Booking).join(Equipment).where(Equipment.lab_id == lab_id, Booking.user_id == uid, Booking.end > utcnow(),
                                                          Booking.status.in_(("pending", "approved"))),
        "loans": select(Loan).where(Loan.lab_id == lab_id, Loan.person_id == uid, Loan.returned.is_(None)),
    }


@router.get("/holdings/{lab_id}/{user_id}")
def holdings(lab_id: int, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """What has to be returned or handed over before someone leaves."""
    lab = lab_for(db, user, lab_id, staff=user_id != user.id)
    q = _holdings(db, lab.id, user_id, today_in(settings))
    open_tasks = db.scalar(select(func.count()).select_from(Task).join(TaskPerson).where(
        TaskPerson.user_id == user_id, Task.status != "done", Task.kind != "phase", Task.project.has(lab_id=lab.id))) or 0
    return {"items": [{"id": i.id, "name": i.name, "code": i.code, "kind": i.kind} for i in db.scalars(q["items"].order_by(Item.name))],
            "equipment": [{"id": e.id, "name": e.name} for e in db.scalars(q["equipment"])],
            "bookings": [{"id": b.id, "name": b.equipment.name, "start": b.start} for b in db.scalars(q["bookings"].order_by(Booking.start))],
            "loans": [{"id": x.id, "name": x.what, "due": x.due} for x in db.scalars(q["loans"])], "tasks": open_tasks}


class HandoverIn(BaseModel):
    to_id: int
    items: bool = True
    equipment: bool = True


@router.post("/holdings/{lab_id}/{user_id}/handover")
def handover(lab_id: int, user_id: int, data: HandoverIn, user: User = Depends(require("member")), db: Session = Depends(get_db),
             settings: Settings = Depends(get_settings)):
    """Samples and materials, and the instruments they answer for, pass to someone else of the laboratory."""
    lab = lab_for(db, user, lab_id, staff=True)
    to = member_of(db, lab, data.to_id)
    if to.id == user_id:
        raise HTTPException(422, "escolha outra pessoa")
    q = _holdings(db, lab.id, user_id, today_in(settings))
    n = 0
    if data.items:
        for i in db.scalars(q["items"]):
            i.owner_id = to.id
            n += 1
    if data.equipment:
        eqs = list(db.scalars(q["equipment"]))
        if eqs and to not in staff_of(lab):
            raise HTTPException(422, "quem responde por um equipamento precisa ser técnico ou chefe do laboratório")
        for e in eqs:
            e.responsible_id = to.id
            n += 1
    if n and to.id != user.id:
        notify(db, [to], "handover.received", "/inventory", n=n, by=user.display_name, lab=lab.code)
    audit(db, user, "handover", lab, from_id=user_id, to_id=to.id, n=n)
    db.commit()
    return {"moved": n}

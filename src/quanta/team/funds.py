"""Research funds: what was granted, what was spent, what is promised and what is left, by budget line.

Purchases charged to a fund count by themselves: received = spent, approved or ordered = promised. The fund's holder and the
laboratory's head and technicians see it."""

from collections import defaultdict
from datetime import date as Day
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..inventory.models import PurchaseOrder
from ..labs.api import is_lab_staff
from ..notebook.access import level
from ..notebook.models import Project
from .common import keep_file, lab_for, mails, my_labs, person, send_file, today_in
from .models import Expense, Grant

router = APIRouter(prefix="/api/team", dependencies=[Depends(current_user), Depends(mails)])

CATEGORIES = ("material", "equipment", "service", "travel", "daily", "scholarship", "other")
Category = Literal["material", "equipment", "service", "travel", "daily", "scholarship", "other"]


class GrantIn(BaseModel):
    lab_id: int
    name: str = Field(min_length=1, max_length=200)
    agency: str = Field("", max_length=120)
    number: str = Field("", max_length=80)
    holder_id: int | None = None
    project_id: int | None = None
    currency: str = Field("BRL", pattern=r"^[A-Z]{3}$")
    budgets: dict[Category, float] = {}
    start: Day | None = None
    end: Day | None = None
    notes: str = Field("", max_length=20000)
    closed: bool = False

    @field_validator("budgets")
    @classmethod
    def _positive(cls, v):
        if any(x < 0 or x > 1e12 for x in v.values()):
            raise ValueError("valor inválido")
        return {k: x for k, x in v.items() if x}


def _may(user: User, g: Grant) -> bool:
    return is_lab_staff(g.lab, user) or g.holder_id == user.id


def _grant(db: Session, user: User, gid: int) -> Grant:
    g = db.get(Grant, gid)
    if g is None or not _may(user, g):
        raise HTTPException(404, "verba não encontrada")
    return g


def grant_out(db: Session, g: Grant, user: User, today: Day, full: bool = False) -> dict:
    orders = list(db.scalars(select(PurchaseOrder).where(PurchaseOrder.grant_id == g.id, PurchaseOrder.status != "cancelled")))
    expenses = list(db.scalars(select(Expense).where(Expense.grant_id == g.id).order_by(Expense.date.desc(), Expense.id.desc())))
    spent, promised = defaultdict(float), defaultdict(float)
    for x in expenses:
        spent[x.category] += x.value
    odd = [o for o in orders if o.status != "requested" and (o.price is None or o.currency != g.currency)]
    for o in orders:
        if o in odd or o.status == "requested":
            continue
        (spent if o.status == "received" else promised)[o.grant_category] += o.price
    total, used, held = sum(g.budgets.values()), sum(spent.values()), sum(promised.values())
    p = db.get(Project, g.project_id) if g.project_id else None
    out = {"id": g.id, "lab_id": g.lab_id, "lab_code": g.lab.code, "name": g.name, "agency": g.agency, "number": g.number, "holder": person(g.holder),
           "project": {"id": p.id, "name": p.name} if p and level(db, user, p.page) else None, "project_id": g.project_id, "currency": g.currency,
           "budgets": g.budgets, "start": g.start, "end": g.end, "notes": g.notes, "closed": g.closed,
           "total": total, "spent": used, "promised": held, "left": total - used - held, "days_left": (g.end - today).days if g.end else None,
           "lines": [{"category": c, "budget": g.budgets.get(c, 0), "spent": spent[c], "promised": promised[c], "left": g.budgets.get(c, 0) - spent[c] - promised[c]}
                     for c in CATEGORIES if g.budgets.get(c) or spent[c] or promised[c]],
           "not_counted": len(odd)}
    if full:
        rows = [{"kind": "expense", "id": x.id, "date": x.date, "description": x.description, "category": x.category, "value": x.value, "reference": x.reference,
                 "filename": x.filename, "status": "received"} for x in expenses]
        rows += [{"kind": "order", "id": o.id, "date": (o.received_at or o.ordered_at or o.approved_at or o.created_at).date(), "description": o.name,
                  "category": o.grant_category, "value": o.price, "currency": o.currency, "reference": o.reference, "filename": "", "status": o.status} for o in orders]
        out["rows"] = sorted(rows, key=lambda r: (r["date"], r["id"]), reverse=True)
    return out


def grants_for(db: Session, user: User, today: Day) -> list[dict]:
    labs = [lab.id for lab in my_labs(db, user, staff=True)]
    stmt = select(Grant).order_by(Grant.closed, Grant.end.is_(None), Grant.end, Grant.id)
    if not user.can("admin"):
        stmt = stmt.where(or_(Grant.lab_id.in_(labs), Grant.holder_id == user.id))
    return [grant_out(db, g, user, today) for g in db.scalars(stmt)]


@router.get("/grants")
def list_grants(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return grants_for(db, user, today_in(settings))


def _check(db: Session, user: User, data: GrantIn) -> None:
    if data.holder_id and ((u := db.get(User, data.holder_id)) is None or not u.active):
        raise HTTPException(422, "pessoa não encontrada")
    if data.project_id and ((p := db.get(Project, data.project_id)) is None or not level(db, user, p.page)):
        raise HTTPException(422, "projeto não encontrado")
    if data.start and data.end and data.end < data.start:
        raise HTTPException(422, "o fim vem antes do início")


@router.post("/grants", status_code=201)
def add_grant(data: GrantIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    lab_for(db, user, data.lab_id, staff=True)
    _check(db, user, data)
    g = Grant(**data.model_dump())
    db.add(g)
    db.flush()
    audit(db, user, "grant.add", g, total=sum(data.budgets.values()))
    db.commit()
    return grant_out(db, g, user, today_in(settings), True)


@router.get("/grants/{gid}")
def get_grant(gid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return grant_out(db, _grant(db, user, gid), user, today_in(settings), True)


@router.put("/grants/{gid}")
def edit_grant(gid: int, data: GrantIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    g = _grant(db, user, gid)
    if data.project_id != g.project_id or data.holder_id != g.holder_id:
        # a project the person can't see may stay, but not be chosen
        _check(db, user, data if data.project_id != g.project_id else data.model_copy(update={"project_id": None}))
    before = dict(g.budgets)
    for k, v in data.model_dump(exclude={"lab_id"}).items():
        setattr(g, k, v)
    if g.start and g.end and g.end < g.start:
        raise HTTPException(422, "o fim vem antes do início")
    audit(db, user, "grant.edit", g, before=before, after=g.budgets)
    db.commit()
    return grant_out(db, g, user, today_in(settings), True)


@router.delete("/grants/{gid}", status_code=204)
def delete_grant(gid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    g = _grant(db, user, gid)
    used = db.scalar(select(Expense.id).where(Expense.grant_id == g.id).limit(1)) or db.scalar(select(PurchaseOrder.id).where(PurchaseOrder.grant_id == g.id).limit(1))
    if used:
        raise HTTPException(409, "esta verba já tem gastos: encerre em vez de apagar")
    audit(db, user, "grant.delete", g, name=g.name)
    db.delete(g)
    db.commit()


@router.post("/grants/{gid}/expenses", status_code=201)
def add_expense(gid: int, date: Day = Form(), description: str = Form(min_length=1, max_length=300), value: float = Form(gt=0, le=1e12),
                category: Category = Form("material"), reference: str = Form("", max_length=120), file: UploadFile | None = File(None),
                user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    g = _grant(db, user, gid)
    if g.closed:
        raise HTTPException(409, "esta verba está encerrada")
    x = Expense(grant_id=g.id, date=date, description=description.strip(), value=value, category=category, reference=reference.strip(), created_by_id=user.id)
    keep_file(x, file, settings)
    db.add(x)
    db.flush()
    audit(db, user, "grant.expense", g, value=value, category=category, description=x.description)
    db.commit()
    return grant_out(db, g, user, today_in(settings), True)


def _expense(db: Session, user: User, xid: int) -> Expense:
    x = db.get(Expense, xid)
    if x is None or not _may(user, x.grant):
        raise HTTPException(404, "gasto não encontrado")
    return x


@router.get("/expenses/{xid}/file")
def expense_file(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return send_file(_expense(db, user, xid), settings)


@router.delete("/expenses/{xid}")
def delete_expense(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    x = _expense(db, user, xid)
    g = x.grant
    audit(db, user, "grant.expense_delete", g, value=x.value, category=x.category, description=x.description)
    db.delete(x)
    db.commit()
    return grant_out(db, g, user, today_in(settings), True)


class ChargeIn(BaseModel):
    grant_id: int | None = None
    category: Category = "material"


@router.put("/orders/{oid}/grant", status_code=204)
def charge(oid: int, data: ChargeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Which fund pays for a purchase."""
    o = db.get(PurchaseOrder, oid)
    if o is None:
        raise HTTPException(404, "pedido não encontrado")
    lab = lab_for(db, user, o.lab_id)
    if not is_lab_staff(lab, user):
        raise HTTPException(403, "só o técnico ou o chefe do laboratório pode fazer isso")
    if data.grant_id is not None:
        g = _grant(db, user, data.grant_id)
        if g.lab_id != o.lab_id or g.closed:
            raise HTTPException(422, "escolha uma verba aberta deste laboratório")
    o.grant_id, o.grant_category = data.grant_id, data.category
    audit(db, user, "grant.charge", o, grant_id=data.grant_id, category=data.category)
    db.commit()

"""Safety: incidents, protective equipment, radiation doses and documents with expiry.

Incidents, doses and equipment handed out are personal: only the person and the laboratory's head/technicians see them."""

from datetime import date as Day
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..labs.api import is_lab_staff
from .common import keep_file, lab_for, mails, member_of, my_labs, person, send_file, staff_of, today_in
from .models import Document, DocumentRead, Dose, Incident, Ppe
from .trainings import state_of

router = APIRouter(prefix="/api/team", dependencies=[Depends(current_user), Depends(mails)])

# CNEN NN 3.01, for who works with radiation, in mSv: 20 a year on average over 5 years, never over 50 in one year;
# 500 a year for hands and feet; from 6 a year on, it is worth finding out why
LIMITS = {"year": 20.0, "max": 50.0, "hands": 500.0, "investigate": 6.0}


# ---------------------------------------------------------------- incidents


class IncidentIn(BaseModel):
    lab_id: int
    kind: Literal["accident", "near_miss", "exposure", "spill", "fire", "other"] = "near_miss"
    severity: int = Field(1, ge=1, le=3)
    at: datetime
    place: str = Field("", max_length=200)
    people: str = Field("", max_length=500)
    description: str = Field(min_length=1, max_length=20000)
    action: str = Field("", max_length=20000)
    status: Literal["open", "closed"] = "open"

    @field_validator("at")
    @classmethod
    def _tz(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("a data precisa do fuso horário")
        return v


def _incident_out(x: Incident, user: User) -> dict:
    return {"id": x.id, "lab_id": x.lab_id, "lab_code": x.lab.code, "kind": x.kind, "severity": x.severity, "at": x.at, "place": x.place, "people": x.people,
            "description": x.description, "action": x.action, "status": x.status, "by": person(x.reported_by), "filename": x.filename,
            "can_manage": is_lab_staff(x.lab, user)}


def _incident(db: Session, user: User, xid: int) -> Incident:
    x = db.get(Incident, xid)
    if x is None or not (x.reported_by_id == user.id or is_lab_staff(x.lab, user)):
        raise HTTPException(404, "registro não encontrado")
    return x


@router.get("/incidents")
def incidents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    labs = [lab.id for lab in my_labs(db, user, staff=True)]
    rows = db.scalars(select(Incident).where(or_(Incident.lab_id.in_(labs), Incident.reported_by_id == user.id)).order_by(Incident.at.desc()).limit(500))
    return [_incident_out(x, user) for x in rows]


@router.post("/incidents", status_code=201)
def report(data: IncidentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = lab_for(db, user, data.lab_id)
    x = Incident(**data.model_dump(), reported_by_id=user.id)
    db.add(x)
    db.flush()
    notify(db, [u for u in staff_of(lab) if u.id != user.id], "incident.reported", "/safety", lab=lab.code, user=user.display_name, severity=x.severity)
    audit(db, user, "incident.report", x)
    db.commit()
    return _incident_out(x, user)


@router.put("/incidents/{xid}")
def edit_incident(xid: int, data: IncidentIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    x = _incident(db, user, xid)
    staff = is_lab_staff(x.lab, user)
    if not staff and x.status == "closed":
        raise HTTPException(403, "este registro já foi encerrado")
    for k, v in data.model_dump(exclude={"lab_id"} if staff else {"lab_id", "status", "action"}).items():
        setattr(x, k, v)
    audit(db, user, "incident.edit", x, status=x.status)
    db.commit()
    return _incident_out(x, user)


@router.post("/incidents/{xid}/file")
def incident_file(xid: int, file: UploadFile = File(), user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    x = _incident(db, user, xid)
    keep_file(x, file, settings)
    db.commit()
    return _incident_out(x, user)


@router.get("/incidents/{xid}/file")
def get_incident_file(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return send_file(_incident(db, user, xid), settings)


# ---------------------------------------------------------------- protective equipment


class PpeIn(BaseModel):
    user_id: int
    item: str = Field(min_length=1, max_length=200)
    ca: str = Field("", max_length=40)
    quantity: int = Field(1, ge=1, le=1000)
    date: Day
    expires: Day | None = None


@router.get("/ppe")
def list_ppe(lab_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    lab = lab_for(db, user, lab_id)
    stmt = select(Ppe).where(Ppe.lab_id == lab.id).order_by(Ppe.date.desc(), Ppe.id.desc())
    if not is_lab_staff(lab, user):
        stmt = stmt.where(Ppe.user_id == user.id)
    return [{"id": x.id, "user": person(x.user), "item": x.item, "ca": x.ca, "quantity": x.quantity, "date": x.date, "expires": x.expires,
             "state": state_of(x.expires, today_in(settings))} for x in db.scalars(stmt.limit(1000))]


@router.post("/ppe", status_code=201)
def add_ppe(lab_id: int, data: PpeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = lab_for(db, user, lab_id, staff=True)
    member_of(db, lab, data.user_id)
    x = Ppe(lab_id=lab.id, **data.model_dump())
    db.add(x)
    db.commit()
    return {"id": x.id}


@router.delete("/ppe/{xid}", status_code=204)
def delete_ppe(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    x = db.get(Ppe, xid)
    if x is None:
        raise HTTPException(404, "registro não encontrado")
    lab_for(db, user, x.lab_id, staff=True)
    audit(db, user, "ppe.delete", x, item=x.item, user_id=x.user_id)
    db.delete(x)
    db.commit()


# ---------------------------------------------------------------- doses


class DoseIn(BaseModel):
    user_id: int
    month: Day
    body: float = Field(ge=0, le=1e5)
    hands: float | None = Field(None, ge=0, le=1e6)
    dosimeter: str = Field("", max_length=60)
    note: str = Field("", max_length=300)


@router.get("/doses")
def doses(lab_id: int, year: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Each person's readings of the year, the total, and the average of the last five years."""
    lab = lab_for(db, user, lab_id)
    if not 1950 <= year <= 2200:
        raise HTTPException(422, "ano inválido")
    stmt = select(Dose).where(Dose.lab_id == lab.id, Dose.month >= Day(year - 4, 1, 1), Dose.month <= Day(year, 12, 31)).order_by(Dose.month)
    if not is_lab_staff(lab, user):
        stmt = stmt.where(Dose.user_id == user.id)
    out: dict[int, dict] = {}
    for x in db.scalars(stmt):
        p = out.setdefault(x.user_id, {"user": person(x.user), "months": {}, "body": 0.0, "hands": 0.0, "five": 0.0})
        p["five"] += x.body / 5
        if x.month.year == year:
            p["months"][x.month.month] = {"id": x.id, "body": x.body, "hands": x.hands, "dosimeter": x.dosimeter, "note": x.note}
            p["body"] += x.body
            p["hands"] += x.hands or 0
    for p in out.values():
        p["state"] = "over" if p["body"] > LIMITS["year"] or p["hands"] > LIMITS["hands"] or p["five"] > LIMITS["year"] else \
            "look" if p["body"] >= LIMITS["investigate"] else "ok"
    return {"limits": LIMITS, "people": sorted(out.values(), key=lambda p: p["user"]["name"].lower()), "can_manage": is_lab_staff(lab, user)}


@router.put("/doses", status_code=204)
def put_dose(lab_id: int, data: DoseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = lab_for(db, user, lab_id, staff=True)
    who = member_of(db, lab, data.user_id)
    month = data.month.replace(day=1)
    x = db.scalar(select(Dose).where(Dose.lab_id == lab.id, Dose.user_id == who.id, Dose.month == month))
    old = x.body if x else None
    if x is None:
        x = Dose(lab_id=lab.id, user_id=who.id, month=month)
        db.add(x)
    x.body, x.hands, x.dosimeter, x.note = data.body, data.hands, data.dosimeter, data.note
    db.flush()
    audit(db, user, "dose.set", x, user_id=who.id, month=month.isoformat(), before=old, after=x.body)
    db.commit()


@router.delete("/doses/{xid}", status_code=204)
def delete_dose(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    x = db.get(Dose, xid)
    if x is None:
        raise HTTPException(404, "registro não encontrado")
    lab_for(db, user, x.lab_id, staff=True)
    audit(db, user, "dose.delete", x, user_id=x.user_id, month=x.month.isoformat(), before=x.body)
    db.delete(x)
    db.commit()


# ---------------------------------------------------------------- documents


class DocumentIn(BaseModel):
    lab_id: int
    kind: Literal["pop", "license", "certificate", "insurance", "fds", "other"] = "pop"
    title: str = Field(min_length=1, max_length=300)
    number: str = Field("", max_length=120)
    notes: str = Field("", max_length=20000)
    expires: Day | None = None
    must_read: bool = False


def document_out(db: Session, x: Document, user: User, today: Day) -> dict:
    reads = {r.user_id for r in db.scalars(select(DocumentRead).where(DocumentRead.document_id == x.id, DocumentRead.version == x.version))}
    staff = is_lab_staff(x.lab, user)
    members = [m.user_id for m in x.lab.memberships if m.user.active]
    return {"id": x.id, "lab_id": x.lab_id, "lab_code": x.lab.code, "kind": x.kind, "title": x.title, "number": x.number, "notes": x.notes,
            "expires": x.expires, "state": state_of(x.expires, today), "must_read": x.must_read, "version": x.version, "filename": x.filename,
            "updated_at": x.updated_at, "read": user.id in reads, "can_manage": staff,
            "readers": sum(i in reads for i in members) if staff else None, "members": len(members)}


def documents_for(db: Session, user: User, today: Day) -> list[dict]:
    labs = [lab.id for lab in my_labs(db, user)]
    return [document_out(db, x, user, today) for x in db.scalars(select(Document).where(Document.lab_id.in_(labs)).order_by(Document.title))]


@router.get("/documents")
def documents(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return documents_for(db, user, today_in(settings))


@router.post("/documents", status_code=201)
def add_document(data: DocumentIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    lab = lab_for(db, user, data.lab_id, staff=True)
    x = Document(**data.model_dump())
    db.add(x)
    db.flush()
    if x.must_read:
        notify(db, [u for u in lab.users_with("member", "technician", "head") if u.id != user.id], "document.must_read", "/safety?tab=documents", lab=lab.code, title=x.title)
    audit(db, user, "document.add", x)
    db.commit()
    return document_out(db, x, user, today_in(settings))


def _document(db: Session, user: User, xid: int, staff: bool = False) -> Document:
    x = db.get(Document, xid)
    if x is None:
        raise HTTPException(404, "documento não encontrado")
    lab_for(db, user, x.lab_id, staff)
    return x


@router.put("/documents/{xid}")
def edit_document(xid: int, data: DocumentIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    x = _document(db, user, xid, staff=True)
    for k, v in data.model_dump(exclude={"lab_id"}).items():
        setattr(x, k, v)
    x.updated_at = utcnow()
    db.commit()
    return document_out(db, x, user, today_in(settings))


@router.post("/documents/{xid}/file")
def document_file(xid: int, file: UploadFile = File(), user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """A new file is a new version: whoever has to read it, reads it again."""
    x = _document(db, user, xid, staff=True)
    had, old = bool(x.sha256), x.sha256
    keep_file(x, file, settings)
    if had and x.sha256 != old:
        x.version += 1
        if x.must_read:
            notify(db, [u for u in x.lab.users_with("member", "technician", "head") if u.id != user.id], "document.must_read", "/safety?tab=documents",
                   lab=x.lab.code, title=x.title)
    x.updated_at = utcnow()
    audit(db, user, "document.file", x, sha256=x.sha256, version=x.version)
    db.commit()
    return document_out(db, x, user, today_in(settings))


@router.get("/documents/{xid}/file")
def get_document_file(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return send_file(_document(db, user, xid), settings)


@router.post("/documents/{xid}/read", status_code=204)
def read_document(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    x = _document(db, user, xid)
    if db.get(DocumentRead, (x.id, user.id, x.version)) is None:
        db.add(DocumentRead(document_id=x.id, user_id=user.id, version=x.version))
        audit(db, user, "document.read", x, version=x.version, sha256=x.sha256)
        db.commit()


@router.get("/documents/{xid}/readers")
def document_readers(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    x = _document(db, user, xid, staff=True)
    when = {r.user_id: r.at for r in db.scalars(select(DocumentRead).where(DocumentRead.document_id == x.id, DocumentRead.version == x.version))}
    return [{**person(m.user), "at": when.get(m.user_id)} for m in x.lab.memberships if m.user.active]


@router.delete("/documents/{xid}", status_code=204)
def delete_document(xid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    x = _document(db, user, xid, staff=True)
    audit(db, user, "document.delete", x, title=x.title, sha256=x.sha256)
    db.delete(x)
    db.commit()

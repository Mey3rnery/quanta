"""Trainings: who may use what, until when, with certificates, and requests from whoever still needs one.

Instruments keep their own list (EquipmentTraining, which bookings check); courses cover everything else."""

from calendar import monthrange
from datetime import date as Day

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..equipment.models import Equipment, EquipmentTraining
from ..labs.api import is_lab_staff
from ..labs.models import Lab
from .common import keep_file, lab_for, mails, member_of, person, send_file, staff_of, today_in
from .models import Course, CourseRecord, TrainingRequest

router = APIRouter(prefix="/api/team", dependencies=[Depends(current_user), Depends(mails)])
SOON = 30


def add_months(d: Day, n: int) -> Day:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return Day(y, m, min(d.day, monthrange(y, m)[1]))


def state_of(expires: Day | None, today: Day) -> str:
    return "ok" if expires is None or (expires - today).days > SOON else "soon" if expires >= today else "expired"


class CourseIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=5000)
    valid_months: int | None = Field(None, ge=1, le=600)
    everyone: bool = False


def _course(db: Session, user: User, cid: int, staff: bool = False) -> Course:
    c = db.get(Course, cid)
    if c is None:
        raise HTTPException(404, "treinamento não encontrado")
    lab_for(db, user, c.lab_id, staff)
    return c


def _target(db: Session, user: User, key: str, staff: bool = False) -> tuple[Lab, Equipment | None, Course | None, str]:
    """'e3' is the training of instrument 3; 'c5' is course 5."""
    if key[:1] not in "ec" or not key[1:].isdigit():
        raise HTTPException(404, "treinamento não encontrado")
    if key[0] == "c":
        c = _course(db, user, int(key[1:]), staff)
        return c.lab, None, c, c.name
    eq = db.get(Equipment, int(key[1:]))
    if eq is None:
        raise HTTPException(404, "treinamento não encontrado")
    if staff and not is_lab_staff(eq.lab, user):
        raise HTTPException(403, "só o técnico ou o chefe do laboratório pode fazer isso")
    return eq.lab, eq, None, eq.name


@router.get("/trainings")
def trainings(lab_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The table people × trainings. Someone who isn't staff only gets their own row."""
    lab = lab_for(db, user, lab_id)
    staff, today = is_lab_staff(lab, user), today_in(settings)
    courses = list(db.scalars(select(Course).where(Course.lab_id == lab.id, Course.archived.is_(False)).order_by(Course.name)))
    asks = list(db.scalars(select(TrainingRequest).where(TrainingRequest.lab_id == lab.id, TrainingRequest.status == "pending").order_by(TrainingRequest.id)))
    asked = {r.equipment_id for r in asks if staff or r.user_id == user.id}
    eqs = [e for e in db.scalars(select(Equipment).where(Equipment.lab_id == lab.id).order_by(Equipment.name))
           if e.requires_training or e.trained or e.id in asked]
    cells: dict[int, dict[str, dict]] = {}
    people = {m.user_id: m.user for m in lab.memberships if m.user.active}

    def cell(u: User, key: str, rid: int, on: Day, expires: Day | None, note: str, filename: str):
        people.setdefault(u.id, u)
        cells.setdefault(u.id, {})[key] = {"id": rid, "date": on, "expires": expires, "note": note, "filename": filename, "state": state_of(expires, today)}

    for e in eqs:
        for r in e.trained:
            cell(r.user, f"e{e.id}", r.id, r.granted_at.date(), r.expires, r.note, r.filename)
    for r in db.scalars(select(CourseRecord).where(CourseRecord.course_id.in_([c.id for c in courses]))):
        cell(r.user, f"c{r.course_id}", r.id, r.date, r.expires, r.note, r.filename)
    return {
        "can_manage": staff,
        "columns": [*({"key": f"c{c.id}", "name": c.name, "kind": "course", "description": c.description, "valid_months": c.valid_months,
                       "everyone": c.everyone} for c in courses),
                    *({"key": f"e{e.id}", "name": e.name, "kind": "equipment", "description": "", "valid_months": None, "everyone": False} for e in eqs)],
        "people": [{**person(u), "cells": cells.get(u.id, {})} for u in sorted(people.values(), key=lambda u: u.display_name.lower())
                   if staff or u.id == user.id],
        "requests": [{"id": r.id, "key": f"c{r.course_id}" if r.course_id else f"e{r.equipment_id}", "user": person(r.user), "note": r.note,
                      "created_at": r.created_at, "mine": r.user_id == user.id} for r in asks if staff or r.user_id == user.id],
    }


@router.post("/courses", status_code=201)
def create_course(lab_id: int, data: CourseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = lab_for(db, user, lab_id, staff=True)
    c = Course(lab_id=lab.id, **data.model_dump())
    db.add(c)
    db.commit()
    return {"id": c.id}


@router.put("/courses/{cid}", status_code=204)
def update_course(cid: int, data: CourseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _course(db, user, cid, staff=True)
    for k, v in data.model_dump().items():
        setattr(c, k, v)
    db.commit()


@router.delete("/courses/{cid}", status_code=204)
def archive_course(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _course(db, user, cid, staff=True).archived = True  # the records stay
    db.commit()


@router.put("/trainings/{key}/{user_id}", status_code=204)
def grant(key: str, user_id: int, date: Day | None = Form(None), expires: Day | None = Form(None), note: str = Form("", max_length=300),
          file: UploadFile | None = File(None), user: User = Depends(current_user), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)):
    """Record (or renew) a training. Without `expires`, a course with validity counts from `date`."""
    lab, eq, course, name = _target(db, user, key, staff=True)
    who = db.get(User, user_id)
    if who is None or not who.active:
        raise HTTPException(404, "pessoa não encontrada")
    on = date or today_in(settings)
    if course and expires is None and course.valid_months:
        expires = add_months(on, course.valid_months)
    if expires and expires < on:
        raise HTTPException(422, "a validade vem antes da data do treinamento")
    if eq is not None:
        r = next((t for t in eq.trained if t.user_id == who.id), None)
        new = r is None
        if new:
            r = EquipmentTraining(user_id=who.id)
            eq.trained.append(r)
        r.granted_at = utcnow() if date is None else utcnow().replace(year=on.year, month=on.month, day=on.day, hour=12)
    else:
        r = db.scalar(select(CourseRecord).where(CourseRecord.course_id == course.id, CourseRecord.user_id == who.id))
        new = r is None
        if new:
            r = CourseRecord(course_id=course.id, user_id=who.id)
            db.add(r)
        r.date = on
    r.expires, r.note, r.granted_by_id = expires, note.strip(), user.id
    keep_file(r, file, settings)
    for ask in db.scalars(select(TrainingRequest).where(TrainingRequest.user_id == who.id, TrainingRequest.status == "pending",
                                                        TrainingRequest.equipment_id == (eq.id if eq else None),
                                                        TrainingRequest.course_id == (course.id if course else None))):
        ask.status = "granted"
    if who.id != user.id:
        notify(db, [who], "training.granted", f"/equipment/{eq.id}" if eq else "/trainings", equipment=name, by=user.display_name)
    audit(db, user, "training.grant", eq or course, user_id=who.id, renewed=not new)
    db.commit()


@router.delete("/trainings/{key}/{user_id}", status_code=204)
def revoke(key: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _, eq, course, _ = _target(db, user, key, staff=True)
    r = next((t for t in eq.trained if t.user_id == user_id), None) if eq else db.scalar(
        select(CourseRecord).where(CourseRecord.course_id == course.id, CourseRecord.user_id == user_id))
    if r is not None:
        db.delete(r)
        audit(db, user, "training.revoke", eq or course, user_id=user_id)
        db.commit()


@router.get("/trainings/{key}/{user_id}/file")
def certificate(key: str, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    _, eq, course, _ = _target(db, user, key, staff=user_id != user.id)
    r = next((t for t in eq.trained if t.user_id == user_id), None) if eq else db.scalar(
        select(CourseRecord).where(CourseRecord.course_id == course.id, CourseRecord.user_id == user_id))
    return send_file(r, settings)


class AskIn(BaseModel):
    note: str = Field("", max_length=500)


@router.post("/trainings/{key}/ask", status_code=201)
def ask(key: str, data: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab, eq, course, name = _target(db, user, key)
    have = select(TrainingRequest).where(TrainingRequest.user_id == user.id, TrainingRequest.status == "pending",
                                         TrainingRequest.equipment_id == (eq.id if eq else None), TrainingRequest.course_id == (course.id if course else None))
    if db.scalar(have) is not None:
        raise HTTPException(409, "você já pediu este treinamento; aguarde a resposta")
    r = TrainingRequest(lab_id=lab.id, equipment_id=eq.id if eq else None, course_id=course.id if course else None, user_id=user.id, note=data.note.strip())
    db.add(r)
    to = [eq.responsible] if eq and eq.responsible else staff_of(lab)
    notify(db, [u for u in to if u.id != user.id], "training.asked", f"/trainings?lab={lab.id}", lab=lab.code, user=user.display_name, equipment=name)
    db.commit()
    return {"id": r.id}


class ReplyIn(BaseModel):
    reply: str = Field("", max_length=500)


@router.post("/training-requests/{rid}/refuse", status_code=204)
def refuse(rid: int, data: ReplyIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(TrainingRequest, rid)
    if r is None or r.status != "pending":
        raise HTTPException(404, "pedido não encontrado")
    key = f"c{r.course_id}" if r.course_id else f"e{r.equipment_id}"
    _, _, _, name = _target(db, user, key, staff=r.user_id != user.id)
    r.status, r.reply = "refused", data.reply.strip()
    if r.user_id != user.id:
        notify(db, [r.user], "training.refused", "/trainings", equipment=name, by=user.display_name, note=r.reply)
    db.commit()


def expiring(db: Session, user: User, today: Day) -> list[dict]:
    """My trainings that expired or are about to."""
    out = [{"name": r.equipment.name, "key": f"e{r.equipment_id}", "expires": r.expires} for r in
           db.scalars(select(EquipmentTraining).where(EquipmentTraining.user_id == user.id, EquipmentTraining.expires.is_not(None)))]
    out += [{"name": r.course.name, "key": f"c{r.course_id}", "expires": r.expires} for r in
            db.scalars(select(CourseRecord).where(CourseRecord.user_id == user.id, CourseRecord.expires.is_not(None))) if not r.course.archived]
    return sorted(({**x, "state": state_of(x["expires"], today)} for x in out if state_of(x["expires"], today) != "ok"), key=lambda x: x["expires"])

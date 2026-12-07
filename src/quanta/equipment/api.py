from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db, require, send_notifications_later
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..labs.api import is_lab_staff
from ..labs.models import Lab, LabMembership
from ..notebook.models import Project
from .models import Booking, Equipment, EquipmentTraining

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])

Status = Literal["available", "maintenance", "out_of_service"]
Policy = Literal["none", "technician"]
ACTIVE = ("pending", "approved")
CHECKIN_EARLY = timedelta(minutes=30)


# ---------------------------------------------------------------- schemas


class EquipmentIn(BaseModel):
    lab_id: int
    name: str = Field(min_length=1, max_length=200)
    category: str = Field("", max_length=100)
    manufacturer: str = Field("", max_length=100)
    model: str = Field("", max_length=100)
    serial_number: str = Field("", max_length=100)
    asset_tag: str = Field("", max_length=100)
    location: str = Field("", max_length=200)
    description: str = ""
    status: Status = "available"
    status_note: str = Field("", max_length=300)
    responsible_id: int | None = None
    approval_policy: Policy = "technician"
    requires_training: bool = False
    max_booking_hours: float | None = Field(None, gt=0, le=24 * 31)
    min_notice_hours: float = Field(0, ge=0, le=24 * 90)


class PersonOut(BaseModel):
    id: int
    username: str
    name: str


class EquipmentOut(EquipmentIn):
    id: int
    lab_code: str
    lab_name: str
    responsible: PersonOut | None
    usage_hours: float
    trained: list[PersonOut]
    i_am_trained: bool
    can_manage: bool


class BookingIn(BaseModel):
    equipment_id: int
    start: datetime
    end: datetime
    purpose: str = Field("", max_length=2000)
    project_id: int | None = None


class DecisionIn(BaseModel):
    note: str = Field("", max_length=500)


class BookingOut(BaseModel):
    id: int
    equipment_id: int
    equipment_name: str
    lab_id: int
    lab_code: str
    user: PersonOut
    project_id: int | None
    start: datetime
    end: datetime
    purpose: str
    status: str
    decided_by: PersonOut | None
    decided_at: datetime | None
    decision_note: str
    checkin_at: datetime | None
    checkout_at: datetime | None
    used_hours: float | None
    user_trained: bool
    training_missing: bool  # equipment requires training and the booker has none
    can_decide: bool
    can_cancel: bool
    can_check: bool


class UsageRow(BaseModel):
    user: PersonOut
    bookings: int
    hours: float


# ---------------------------------------------------------------- helpers


def _person(u: User | None) -> PersonOut | None:
    return PersonOut(id=u.id, username=u.username, name=u.display_name) if u else None


def _is_trained(eq: Equipment, user: User) -> bool:
    return any(t.user_id == user.id for t in eq.trained)


def _eq_out(eq: Equipment, user: User) -> EquipmentOut:
    return EquipmentOut(
        **{k: getattr(eq, k) for k in EquipmentIn.model_fields},
        id=eq.id,
        lab_code=eq.lab.code,
        lab_name=eq.lab.name,
        responsible=_person(eq.responsible),
        usage_hours=round(eq.usage_hours, 2),
        trained=sorted(
            (_person(t.user) for t in eq.trained), key=lambda p: p.name.lower()
        ),
        i_am_trained=_is_trained(eq, user),
        can_manage=is_lab_staff(eq.lab, user),
    )


def _booking_out(b: Booking, user: User) -> BookingOut:
    eq = b.equipment
    staff = is_lab_staff(eq.lab, user)
    mine = b.user_id == user.id
    return BookingOut(
        id=b.id,
        equipment_id=eq.id,
        equipment_name=eq.name,
        lab_id=eq.lab_id,
        lab_code=eq.lab.code,
        user=_person(b.user),
        project_id=b.project_id,
        start=b.start,
        end=b.end,
        purpose=b.purpose,
        status=b.status,
        decided_by=_person(b.decided_by),
        decided_at=b.decided_at,
        decision_note=b.decision_note,
        checkin_at=b.checkin_at,
        checkout_at=b.checkout_at,
        used_hours=round(b.used_hours, 2) if b.used_hours is not None else None,
        user_trained=_is_trained(eq, b.user),
        training_missing=eq.requires_training and not _is_trained(eq, b.user)
        and not is_lab_staff(eq.lab, b.user),
        can_decide=staff and b.status == "pending",
        can_cancel=(mine or staff) and b.status in ACTIVE and b.checkout_at is None
        and (b.end > utcnow() or staff),
        can_check=(mine or staff) and b.status == "approved" and b.checkout_at is None,
    )


def _eq_or_404(db: Session, eq_id: int) -> Equipment:
    eq = db.get(Equipment, eq_id)
    if eq is None:
        raise HTTPException(404, "equipment not found")
    return eq


def _booking_or_404(db: Session, booking_id: int) -> Booking:
    b = db.get(Booking, booking_id)
    if b is None:
        raise HTTPException(404, "booking not found")
    return b


def _require_staff(lab: Lab, user: User, what: str) -> None:
    if not is_lab_staff(lab, user):
        raise HTTPException(403, f"only the lab head, a lab technician or an admin can {what}")


def _approvers(eq: Equipment) -> list[User]:
    """Who is asked to approve: the responsible technician, else all technicians, else heads."""
    if eq.responsible and eq.responsible.active:
        return [eq.responsible]
    return eq.lab.users_with("technician") or eq.lab.users_with("head")


def _params(b: Booking, **extra) -> dict:
    return {
        "booking_id": b.id,
        "equipment": b.equipment.name,
        "lab": b.equipment.lab.code,
        "user": b.user.display_name,
        "start": b.start,
        "end": b.end,
        "purpose": b.purpose,
        **extra,
    }


def _link(b: Booking) -> str:
    return f"/bookings/{b.id}"


def _check_responsible(db: Session, data: EquipmentIn) -> None:
    if data.responsible_id is None:
        return
    m = db.scalar(
        select(LabMembership).where(
            LabMembership.lab_id == data.lab_id, LabMembership.user_id == data.responsible_id
        )
    )
    if m is None or m.role not in ("head", "technician"):
        raise HTTPException(400, "the responsible person must be a head or technician of the lab")


# ---------------------------------------------------------------- equipment


@router.get("/equipment", response_model=list[EquipmentOut])
def list_equipment(
    lab_id: int | None = None,
    q: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Equipment).join(Lab)
    if lab_id is not None:
        stmt = stmt.where(Equipment.lab_id == lab_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Equipment.name.ilike(like),
                Equipment.category.ilike(like),
                Equipment.model.ilike(like),
                Equipment.manufacturer.ilike(like),
                Lab.code.ilike(like),
            )
        )
    return [_eq_out(e, user) for e in db.scalars(stmt.order_by(Lab.code, Equipment.name))]


@router.post("/equipment", response_model=EquipmentOut, status_code=201)
def create_equipment(
    data: EquipmentIn, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    lab = db.get(Lab, data.lab_id)
    if lab is None:
        raise HTTPException(404, "lab not found")
    _require_staff(lab, user, "add equipment")
    _check_responsible(db, data)
    eq = Equipment(**data.model_dump())
    db.add(eq)
    db.flush()
    audit(db, user, "equipment.create", eq)
    db.commit()
    db.refresh(eq)
    return _eq_out(eq, user)


@router.get("/equipment/{eq_id}", response_model=EquipmentOut)
def get_equipment(eq_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _eq_out(_eq_or_404(db, eq_id), user)


@router.put("/equipment/{eq_id}", response_model=EquipmentOut)
def update_equipment(
    eq_id: int, data: EquipmentIn, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    eq = _eq_or_404(db, eq_id)
    _require_staff(eq.lab, user, "edit equipment")
    if data.lab_id != eq.lab_id:
        new_lab = db.get(Lab, data.lab_id)
        if new_lab is None:
            raise HTTPException(404, "lab not found")
        _require_staff(new_lab, user, "move equipment to that lab")
    _check_responsible(db, data)
    before = {"status": eq.status}
    for k, v in data.model_dump().items():
        setattr(eq, k, v)
    audit(db, user, "equipment.update", eq, status_from=before["status"], status_to=eq.status)
    db.commit()
    db.refresh(eq)
    return _eq_out(eq, user)


@router.put("/equipment/{eq_id}/training/{user_id}", response_model=EquipmentOut)
def grant_training(
    eq_id: int,
    user_id: int,
    background=Depends(send_notifications_later),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    eq = _eq_or_404(db, eq_id)
    _require_staff(eq.lab, user, "register training")
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "user not found")
    if not _is_trained(eq, target):
        eq.trained.append(EquipmentTraining(user_id=target.id, granted_by_id=user.id))
        notify(db, [target], "training.granted", f"/equipment/{eq.id}",
               equipment=eq.name, by=user.display_name)
        audit(db, user, "equipment.training_grant", eq, user_id=target.id)
    db.commit()
    db.refresh(eq)
    return _eq_out(eq, user)


@router.delete("/equipment/{eq_id}/training/{user_id}", response_model=EquipmentOut)
def revoke_training(
    eq_id: int, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    eq = _eq_or_404(db, eq_id)
    _require_staff(eq.lab, user, "change training")
    t = next((t for t in eq.trained if t.user_id == user_id), None)
    if t:
        eq.trained.remove(t)
        audit(db, user, "equipment.training_revoke", eq, user_id=user_id)
        db.commit()
        db.refresh(eq)
    return _eq_out(eq, user)


@router.get("/equipment/{eq_id}/usage", response_model=list[UsageRow])
def equipment_usage(
    eq_id: int,
    since: datetime | None = None,
    until: datetime | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Machine time per user, from check-in/check-out."""
    eq = _eq_or_404(db, eq_id)
    stmt = select(Booking).where(
        Booking.equipment_id == eq.id, Booking.checkout_at.is_not(None)
    )
    if since:
        stmt = stmt.where(Booking.checkin_at >= since)
    if until:
        stmt = stmt.where(Booking.checkin_at < until)
    rows: dict[int, UsageRow] = {}
    for b in db.scalars(stmt):
        row = rows.setdefault(b.user_id, UsageRow(user=_person(b.user), bookings=0, hours=0))
        row.bookings += 1
        row.hours += b.used_hours or 0
    out = sorted(rows.values(), key=lambda r: -r.hours)
    for r in out:
        r.hours = round(r.hours, 2)
    return out


# ---------------------------------------------------------------- bookings


@router.get("/bookings", response_model=list[BookingOut])
def list_bookings(
    equipment_id: int | None = None,
    lab_id: int | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    mine: bool = False,
    to_approve: bool = False,
    status: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Booking).join(Equipment)
    if equipment_id is not None:
        stmt = stmt.where(Booking.equipment_id == equipment_id)
    if lab_id is not None:
        stmt = stmt.where(Equipment.lab_id == lab_id)
    if start is not None:
        stmt = stmt.where(Booking.end > start)
    if end is not None:
        stmt = stmt.where(Booking.start < end)
    if mine:
        stmt = stmt.where(Booking.user_id == user.id)
    if status:
        stmt = stmt.where(Booking.status.in_(status.split(",")))
    if to_approve:
        stmt = stmt.where(Booking.status == "pending")
        if not user.can("admin"):
            staff_labs = select(LabMembership.lab_id).where(
                LabMembership.user_id == user.id, LabMembership.role.in_(("head", "technician"))
            )
            stmt = stmt.where(Equipment.lab_id.in_(staff_labs))
    order = Booking.start.desc() if mine and not to_approve else Booking.start
    return [_booking_out(b, user) for b in db.scalars(stmt.order_by(order).limit(500))]


@router.get("/bookings/{booking_id}", response_model=BookingOut)
def get_booking(booking_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _booking_out(_booking_or_404(db, booking_id), user)


@router.post("/bookings", response_model=BookingOut, status_code=201)
def create_booking(
    data: BookingIn,
    background=Depends(send_notifications_later),
    user: User = Depends(require("member")),
    db: Session = Depends(get_db),
):
    eq = _eq_or_404(db, data.equipment_id)
    staff = is_lab_staff(eq.lab, user)
    now = utcnow()
    start, end = data.start, data.end
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(422, "start and end must include a time zone")
    if end <= start:
        raise HTTPException(422, "end must be after start")
    if start < now - timedelta(minutes=5):
        raise HTTPException(422, "cannot book in the past")
    if eq.status != "available":
        raise HTTPException(409, f"equipment is not available ({eq.status})")
    if not staff:
        hours = (end - start).total_seconds() / 3600
        if eq.max_booking_hours and hours > eq.max_booking_hours + 1e-9:
            raise HTTPException(422, f"bookings are limited to {eq.max_booking_hours:g} h")
        if start < now + timedelta(hours=eq.min_notice_hours):
            raise HTTPException(422, f"book at least {eq.min_notice_hours:g} h in advance")
    if data.project_id is not None and db.get(Project, data.project_id) is None:
        raise HTTPException(404, "project not found")
    clash = db.scalar(
        select(Booking).where(
            Booking.equipment_id == eq.id,
            Booking.status.in_(ACTIVE),
            Booking.start < end,
            Booking.end > start,
        )
    )
    if clash:
        raise HTTPException(409, "this time overlaps another booking")

    trained = _is_trained(eq, user) or staff
    auto = staff or (eq.approval_policy == "none" and (trained or not eq.requires_training))
    b = Booking(
        equipment=eq,
        user=user,
        project_id=data.project_id,
        start=start,
        end=end,
        purpose=data.purpose,
        status="approved" if auto else "pending",
        decided_at=now if auto else None,
    )
    db.add(b)
    db.flush()
    if auto:
        heads = [h for h in eq.lab.users_with("head") if h.id != user.id]
        notify(db, heads, "booking.head_info", _link(b), **_params(b, by=user.display_name, auto=True))
    else:
        notify(db, _approvers(eq), "booking.requested", _link(b), **_params(b, trained=trained))
    audit(db, user, "booking.create", b, equipment_id=eq.id, status=b.status)
    db.commit()
    return _booking_out(b, user)


@router.post("/bookings/{booking_id}/approve", response_model=BookingOut)
def approve_booking(
    booking_id: int,
    data: DecisionIn,
    background=Depends(send_notifications_later),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    b = _booking_or_404(db, booking_id)
    _require_staff(b.equipment.lab, user, "approve bookings")
    if b.status != "pending":
        raise HTTPException(409, f"booking is {b.status}")
    b.status, b.decided_by, b.decided_at, b.decision_note = "approved", user, utcnow(), data.note
    b.sequence += 1
    notify(db, [b.user], "booking.approved", _link(b), **_params(b, by=user.display_name, note=data.note))
    heads = [h for h in b.equipment.lab.users_with("head") if h.id not in (user.id, b.user_id)]
    notify(db, heads, "booking.head_info", _link(b), **_params(b, by=user.display_name))
    audit(db, user, "booking.approve", b)
    db.commit()
    return _booking_out(b, user)


@router.post("/bookings/{booking_id}/reject", response_model=BookingOut)
def reject_booking(
    booking_id: int,
    data: DecisionIn,
    background=Depends(send_notifications_later),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    b = _booking_or_404(db, booking_id)
    _require_staff(b.equipment.lab, user, "reject bookings")
    if b.status != "pending":
        raise HTTPException(409, f"booking is {b.status}")
    b.status, b.decided_by, b.decided_at, b.decision_note = "rejected", user, utcnow(), data.note
    b.sequence += 1
    notify(db, [b.user], "booking.rejected", _link(b), **_params(b, by=user.display_name, note=data.note))
    audit(db, user, "booking.reject", b)
    db.commit()
    return _booking_out(b, user)


@router.post("/bookings/{booking_id}/cancel", response_model=BookingOut)
def cancel_booking(
    booking_id: int,
    data: DecisionIn,
    background=Depends(send_notifications_later),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    b = _booking_or_404(db, booking_id)
    if not _booking_out(b, user).can_cancel:
        raise HTTPException(403, "you cannot cancel this booking")
    was = b.status
    b.status, b.decision_note = "cancelled", data.note
    if b.user_id != user.id:
        b.decided_by, b.decided_at = user, utcnow()
    b.sequence += 1
    params = _params(b, by=user.display_name, note=data.note)
    if b.user_id != user.id:
        notify(db, [b.user], "booking.cancelled", _link(b), **params)
    elif was == "approved":
        # tell whoever runs the equipment that the slot is free again
        notify(db, _approvers(b.equipment), "booking.cancelled", _link(b), **params)
    audit(db, user, "booking.cancel", b, was=was)
    db.commit()
    return _booking_out(b, user)


@router.post("/bookings/{booking_id}/checkin", response_model=BookingOut)
def checkin(booking_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = _booking_or_404(db, booking_id)
    if not _booking_out(b, user).can_check:
        raise HTTPException(403, "you cannot check in to this booking")
    if b.checkin_at:
        raise HTTPException(409, "already checked in")
    now = utcnow()
    if not (b.start - CHECKIN_EARLY <= now <= b.end):
        raise HTTPException(409, "check-in is only possible from 30 min before the start until the end")
    b.checkin_at = now
    audit(db, user, "booking.checkin", b)
    db.commit()
    return _booking_out(b, user)


@router.post("/bookings/{booking_id}/checkout", response_model=BookingOut)
def checkout(booking_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = _booking_or_404(db, booking_id)
    if not _booking_out(b, user).can_check:
        raise HTTPException(403, "you cannot check out of this booking")
    if not b.checkin_at:
        raise HTTPException(409, "not checked in")
    b.checkout_at = utcnow()
    b.equipment.usage_hours += b.used_hours or 0
    audit(db, user, "booking.checkout", b, hours=b.used_hours)
    db.commit()
    return _booking_out(b, user)


@router.get("/bookings-summary")
def bookings_summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Counts for the navigation badges and the home page."""
    now = utcnow()
    upcoming = db.scalar(
        select(func.count()).select_from(Booking).where(
            Booking.user_id == user.id, Booking.status.in_(ACTIVE), Booking.end > now
        )
    )
    pending = list_bookings(to_approve=True, user=user, db=db)
    return {"my_upcoming": upcoming, "to_approve": len(pending)}


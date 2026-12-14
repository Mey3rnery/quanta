import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db, require, send_notifications_later
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..equipment.models import Equipment
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import LabMembership
from . import service
from .models import (
    OPEN_TICKET_STATUS,
    MaintenancePlan,
    MaintenanceRecord,
    MaintenanceTicket,
    SensorChannel,
    SensorReading,
    TicketComment,
)

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
ingest_router = APIRouter(prefix="/api/sensors")  # instruments, authenticated by channel token

PlanKind = Literal["preventive", "calibration"]
RecordKind = Literal["preventive", "calibration", "corrective", "other"]
Severity = Literal["low", "medium", "high", "critical"]
TicketStatus = Literal["open", "in_progress", "waiting_parts", "resolved", "closed"]


# ---------------------------------------------------------------- schemas


class Person(BaseModel):
    id: int
    name: str


def _p(u: User | None) -> Person | None:
    return Person(id=u.id, name=u.display_name) if u else None


class EqRef(BaseModel):
    id: int
    name: str
    lab_code: str
    status: str


def _eq(e: Equipment) -> EqRef:
    return EqRef(id=e.id, name=e.name, lab_code=e.lab.code, status=e.status)


class PlanIn(BaseModel):
    kind: PlanKind = "preventive"
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    checklist: list[str] = []
    interval_days: int | None = Field(None, ge=1, le=3650)
    interval_hours: float | None = Field(None, gt=0, le=100000)
    warn_days: int = Field(14, ge=0, le=365)
    assigned_to_id: int | None = None
    last_done_at: datetime | None = None  # when it was last done before using Quanta

    @field_validator("checklist")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        return [x.strip()[:300] for x in v if x.strip()][:50]

    @model_validator(mode="after")
    def _interval(self):
        if not self.interval_days and not self.interval_hours:
            raise ValueError("set an interval in days and/or machine-time hours")
        return self


class PlanOut(BaseModel):
    id: int
    equipment: EqRef
    kind: PlanKind
    title: str
    description: str
    checklist: list[str]
    interval_days: int | None
    interval_hours: float | None
    warn_days: int
    assigned_to: Person | None
    last_done_at: datetime | None
    state: str
    due_at: datetime | None
    days_left: float | None
    hours_left: float | None
    can_manage: bool


class CompleteIn(BaseModel):
    performed_at: datetime | None = None
    checklist: list[dict] = []  # [{"item": str, "done": bool}]
    notes: str = ""
    cost: float | None = Field(None, ge=0)
    downtime_hours: float | None = Field(None, ge=0)
    provider: str = Field("", max_length=200)
    certificate: str = Field("", max_length=200)
    valid_until: datetime | None = None


class RecordIn(CompleteIn):
    kind: RecordKind = "other"
    title: str = Field(min_length=1, max_length=200)


class RecordOut(BaseModel):
    id: int
    kind: str
    title: str
    plan_id: int | None
    ticket_id: int | None
    performed_by: Person | None
    performed_at: datetime
    usage_hours_at: float
    downtime_hours: float | None
    cost: float | None
    provider: str
    certificate: str
    valid_until: datetime | None
    checklist: list[dict]
    notes: str


class TicketIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    severity: Severity = "medium"
    take_offline: bool = False


class CommentIn(BaseModel):
    body: str = Field("", max_length=10000)
    status: TicketStatus | None = None
    assigned_to_id: int | None = None
    severity: Severity | None = None
    cost: float | None = Field(None, ge=0)  # recorded when resolving


class CommentOut(BaseModel):
    id: int
    author: Person | None
    body: str
    status_change: str
    created_at: datetime


class TicketOut(BaseModel):
    id: int
    equipment: EqRef
    title: str
    description: str
    severity: Severity
    status: TicketStatus
    reported_by: Person | None
    assigned_to: Person | None
    opened_at: datetime
    resolved_at: datetime | None
    resolution: str
    took_offline: bool
    from_sensor: bool
    downtime_hours: float | None
    can_manage: bool
    comments: list[CommentOut] = []


class SensorIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    unit: str = Field("", max_length=30)
    warn_low: float | None = None
    warn_high: float | None = None
    alarm_low: float | None = None
    alarm_high: float | None = None
    log_scale: bool = False
    axis_label: str = Field("", max_length=100)
    y_min: float | None = None
    y_max: float | None = None
    read_every_hours: float | None = Field(None, gt=0, le=24 * 366)


class SensorOut(SensorIn):
    id: int
    lab_id: int
    equipment_id: int | None
    container_id: int | None
    late: bool = False
    state: str
    last_value: float | None
    last_at: datetime | None
    slope_per_day: float | None = None
    eta: datetime | None = None
    eta_limit: float | None = None
    token: str | None = None  # only right after creation / reset


class ReadingIn(BaseModel):
    value: float
    at: datetime | None = None
    note: str = Field("", max_length=300)


class ManualIn(BaseModel):
    value: float | None = None
    at: datetime | None = None
    note: str = Field("", max_length=300)
    readings: list[ReadingIn] = Field([], max_length=5000)  # pasted from a spreadsheet / logbook


class IngestIn(BaseModel):
    value: float | None = None
    at: datetime | None = None
    readings: list[ReadingIn] = Field([], max_length=1000)


# ---------------------------------------------------------------- helpers


def _sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _eq_or_404(db: Session, eq_id: int) -> Equipment:
    eq = db.get(Equipment, eq_id)
    if eq is None:
        raise HTTPException(404, "equipment not found")
    return eq


def _staff(eq: Equipment, user: User) -> None:
    if not is_lab_staff(eq.lab, user):
        raise HTTPException(403, "only the lab head, a lab technician or an admin can do this")


def _plan_out(p: MaintenancePlan, user: User) -> PlanOut:
    st = service.plan_status(p)
    return PlanOut(
        id=p.id, equipment=_eq(p.equipment), kind=p.kind, title=p.title, description=p.description,
        checklist=p.checklist or [], interval_days=p.interval_days, interval_hours=p.interval_hours,
        warn_days=p.warn_days, assigned_to=_p(p.assigned_to), last_done_at=p.last_done_at,
        state=st.state, due_at=st.due_at,
        days_left=round(st.days_left, 1) if st.days_left is not None else None,
        hours_left=round(st.hours_left, 1) if st.hours_left is not None else None,
        can_manage=is_lab_staff(p.equipment.lab, user),
    )


def _record_out(r: MaintenanceRecord) -> RecordOut:
    return RecordOut(
        id=r.id, kind=r.kind, title=r.title, plan_id=r.plan_id, ticket_id=r.ticket_id,
        performed_by=_p(r.performed_by), performed_at=r.performed_at, usage_hours_at=round(r.usage_hours_at, 1),
        downtime_hours=r.downtime_hours, cost=r.cost, provider=r.provider, certificate=r.certificate,
        valid_until=r.valid_until, checklist=r.checklist or [], notes=r.notes,
    )


def _ticket_out(t: MaintenanceTicket, user: User, with_comments: bool = False) -> TicketOut:
    end = t.resolved_at or utcnow()
    return TicketOut(
        id=t.id, equipment=_eq(t.equipment), title=t.title, description=t.description, severity=t.severity,
        status=t.status, reported_by=_p(t.reported_by), assigned_to=_p(t.assigned_to), opened_at=t.opened_at,
        resolved_at=t.resolved_at, resolution=t.resolution, took_offline=t.took_offline,
        from_sensor=t.sensor_channel_id is not None,
        downtime_hours=round((end - t.opened_at).total_seconds() / 3600, 1) if t.took_offline else None,
        can_manage=is_lab_staff(t.equipment.lab, user),
        comments=[
            CommentOut(id=c.id, author=_p(c.author), body=c.body, status_change=c.status_change, created_at=c.created_at)
            for c in t.comments
        ] if with_comments else [],
    )


def _sensor_out(ch: SensorChannel, token: str | None = None, with_trend: bool = True, db: Session | None = None) -> SensorOut:
    out = SensorOut(
        **{k: getattr(ch, k) for k in SensorIn.model_fields}, id=ch.id, lab_id=ch.lab_id, equipment_id=ch.equipment_id,
        container_id=ch.container_id, state=ch.state, last_value=ch.last_value, last_at=ch.last_at, token=token,
        late=service.is_late(ch),
    )
    if with_trend and db is not None:
        window = max(7.0, 6 * (ch.read_every_hours or 0) / 24)  # weekly manual readings need a longer window
        tr = service.trend(ch, _recent(db, ch, days=window))
        out.slope_per_day, out.eta, out.eta_limit = tr.slope_per_day, tr.eta, tr.limit
    return out


def _recent(db: Session, ch: SensorChannel, days: float = 7, limit: int = 5000) -> list[SensorReading]:
    since = utcnow() - timedelta(days=days)
    rows = db.scalars(
        select(SensorReading).where(SensorReading.channel_id == ch.id, SensorReading.at >= since)
        .order_by(SensorReading.at.desc()).limit(limit)
    ).all()
    return list(reversed(rows))


def _owner(ch: SensorChannel) -> dict:
    name, lab, _, link = service.owner_of(ch)
    return {"name": name, "lab_code": lab.code, "link": link}


def _check_assignee(db: Session, eq: Equipment, user_id: int | None) -> User | None:
    if user_id is None:
        return None
    m = db.scalar(select(LabMembership).where(LabMembership.lab_id == eq.lab_id, LabMembership.user_id == user_id))
    if m is None or m.role not in ("head", "technician"):
        raise HTTPException(400, "assign to a head or technician of the lab")
    return m.user


# ---------------------------------------------------------------- overview


@router.get("/maintenance/overview")
def overview(lab_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What needs attention: due/overdue plans, open tickets, sensors out of range."""
    def in_lab(stmt, model):
        return stmt.join(Equipment, Equipment.id == model.equipment_id).where(Equipment.lab_id == lab_id) if lab_id else stmt

    plans = [
        _plan_out(p, user)
        for p in db.scalars(in_lab(select(MaintenancePlan).where(MaintenancePlan.active.is_(True)), MaintenancePlan))
    ]
    attention = sorted(
        (p for p in plans if p.state != "ok"),
        key=lambda p: (p.state != "overdue", p.days_left if p.days_left is not None else 1e9),
    )
    tickets = db.scalars(
        in_lab(select(MaintenanceTicket).where(MaintenanceTicket.status.in_(OPEN_TICKET_STATUS)), MaintenanceTicket)
        .order_by(MaintenanceTicket.opened_at.desc())
    ).all()
    sev = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    sstmt = select(SensorChannel)
    if lab_id:
        sstmt = sstmt.where(SensorChannel.lab_id == lab_id)
    sensors = [ch for ch in db.scalars(sstmt) if ch.state in ("warn", "alarm") or service.is_late(ch)]
    return {
        "plans": attention,
        "tickets": sorted((_ticket_out(t, user) for t in tickets), key=lambda t: sev[t.severity]),
        "sensors": [
            {**_sensor_out(ch, db=db).model_dump(), "owner": _owner(ch)} for ch in sensors
        ],
        "counts": {
            "overdue": sum(p.state == "overdue" for p in plans),
            "due_soon": sum(p.state == "due_soon" for p in plans),
            "open_tickets": len(tickets),
            "sensor_alerts": len(sensors),
        },
    }


@router.get("/equipment/{eq_id}/maintenance")
def equipment_maintenance(eq_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eq = _eq_or_404(db, eq_id)
    plans = db.scalars(select(MaintenancePlan).where(MaintenancePlan.equipment_id == eq.id, MaintenancePlan.active.is_(True)))
    tickets = db.scalars(
        select(MaintenanceTicket).where(MaintenanceTicket.equipment_id == eq.id).order_by(MaintenanceTicket.opened_at.desc()).limit(50)
    )
    records = db.scalars(
        select(MaintenanceRecord).where(MaintenanceRecord.equipment_id == eq.id).order_by(MaintenanceRecord.performed_at.desc()).limit(100)
    )
    sensors = db.scalars(select(SensorChannel).where(SensorChannel.equipment_id == eq.id).order_by(SensorChannel.name))
    return {
        "plans": [_plan_out(p, user) for p in plans],
        "tickets": [_ticket_out(t, user) for t in tickets],
        "records": [_record_out(r) for r in records],
        "sensors": [_sensor_out(ch, db=db) for ch in sensors],
        "can_manage": is_lab_staff(eq.lab, user),
    }


# ---------------------------------------------------------------- plans


@router.post("/equipment/{eq_id}/plans", response_model=PlanOut, status_code=201)
def create_plan(eq_id: int, data: PlanIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eq = _eq_or_404(db, eq_id)
    _staff(eq, user)
    _check_assignee(db, eq, data.assigned_to_id)
    plan = MaintenancePlan(equipment=eq, **data.model_dump(), last_done_usage=eq.usage_hours)
    db.add(plan)
    db.flush()
    audit(db, user, "maintenance.plan_create", plan, equipment_id=eq.id)
    db.commit()
    db.refresh(plan)
    return _plan_out(plan, user)


def _plan_or_404(db: Session, plan_id: int) -> MaintenancePlan:
    p = db.get(MaintenancePlan, plan_id)
    if p is None or not p.active:
        raise HTTPException(404, "plan not found")
    return p


@router.put("/maintenance/plans/{plan_id}", response_model=PlanOut)
def update_plan(plan_id: int, data: PlanIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan = _plan_or_404(db, plan_id)
    _staff(plan.equipment, user)
    _check_assignee(db, plan.equipment, data.assigned_to_id)
    for k, v in data.model_dump().items():
        setattr(plan, k, v)
    plan.notified_state = ""  # intervals may have changed; re-evaluate reminders
    audit(db, user, "maintenance.plan_update", plan)
    db.commit()
    return _plan_out(plan, user)


@router.delete("/maintenance/plans/{plan_id}", status_code=204)
def delete_plan(plan_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan = _plan_or_404(db, plan_id)
    _staff(plan.equipment, user)
    plan.active = False  # history keeps pointing to it
    audit(db, user, "maintenance.plan_delete", plan)
    db.commit()


@router.post("/maintenance/plans/{plan_id}/complete", response_model=RecordOut, status_code=201)
def complete_plan(plan_id: int, data: CompleteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Register that the job was done; the next due date counts from now."""
    plan = _plan_or_404(db, plan_id)
    eq = plan.equipment
    _staff(eq, user)
    when = data.performed_at or utcnow()
    if when > utcnow() + timedelta(minutes=5):
        raise HTTPException(422, "performed_at is in the future")
    rec = MaintenanceRecord(
        equipment_id=eq.id, kind=plan.kind, title=plan.title, plan_id=plan.id, performed_by_id=user.id,
        usage_hours_at=eq.usage_hours, **data.model_dump(exclude={"performed_at"}), performed_at=when,
    )
    db.add(rec)
    plan.last_done_at, plan.last_done_usage, plan.notified_state = when, eq.usage_hours, ""
    db.flush()
    audit(db, user, "maintenance.plan_done", plan, record_id=rec.id)
    db.commit()
    db.refresh(rec)
    return _record_out(rec)


@router.post("/equipment/{eq_id}/records", response_model=RecordOut, status_code=201)
def add_record(eq_id: int, data: RecordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Log a maintenance that wasn't planned (external service visit, calibration, etc.)."""
    eq = _eq_or_404(db, eq_id)
    _staff(eq, user)
    rec = MaintenanceRecord(
        equipment_id=eq.id, performed_by_id=user.id, usage_hours_at=eq.usage_hours,
        **data.model_dump(exclude={"performed_at"}), performed_at=data.performed_at or utcnow(),
    )
    db.add(rec)
    db.flush()
    audit(db, user, "maintenance.record", rec, equipment_id=eq.id)
    db.commit()
    db.refresh(rec)
    return _record_out(rec)


# ---------------------------------------------------------------- tickets


@router.get("/maintenance/tickets", response_model=list[TicketOut])
def list_tickets(
    status: Literal["open", "all"] = "open",
    lab_id: int | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(MaintenanceTicket).join(Equipment)
    if status == "open":
        stmt = stmt.where(MaintenanceTicket.status.in_(OPEN_TICKET_STATUS))
    if lab_id:
        stmt = stmt.where(Equipment.lab_id == lab_id)
    return [_ticket_out(t, user) for t in db.scalars(stmt.order_by(MaintenanceTicket.opened_at.desc()).limit(300))]


@router.post("/equipment/{eq_id}/tickets", response_model=TicketOut, status_code=201)
def report_problem(
    eq_id: int,
    data: TicketIn,
    _n=Depends(send_notifications_later),
    user: User = Depends(require("member")),
    db: Session = Depends(get_db),
):
    """Anyone who uses the equipment can report a problem; only lab staff can take it offline."""
    eq = _eq_or_404(db, eq_id)
    staff = is_lab_staff(eq.lab, user)
    if data.take_offline and not staff:
        raise HTTPException(403, "only lab staff can take equipment out of service")
    t = MaintenanceTicket(
        equipment=eq, title=data.title, description=data.description, severity=data.severity,
        reported_by_id=user.id, took_offline=data.take_offline,
    )
    db.add(t)
    db.flush()
    link = f"/maintenance/tickets/{t.id}"
    notify(db, [u for u in service.staff_for(eq) if u.id != user.id], "ticket.opened", link,
           equipment=eq.name, lab=eq.lab.code, title=t.title, severity=t.severity, user=user.display_name)
    if data.take_offline:
        service.take_offline(db, eq, data.title, user)
    audit(db, user, "maintenance.ticket_open", t, equipment_id=eq.id, offline=data.take_offline)
    db.commit()
    db.refresh(t)
    return _ticket_out(t, user, with_comments=True)


def _ticket_or_404(db: Session, ticket_id: int) -> MaintenanceTicket:
    t = db.get(MaintenanceTicket, ticket_id)
    if t is None:
        raise HTTPException(404, "ticket not found")
    return t


@router.get("/maintenance/tickets/{ticket_id}", response_model=TicketOut)
def get_ticket(ticket_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _ticket_out(_ticket_or_404(db, ticket_id), user, with_comments=True)


@router.post("/maintenance/tickets/{ticket_id}/comments", response_model=TicketOut)
def comment_ticket(
    ticket_id: int,
    data: CommentIn,
    _n=Depends(send_notifications_later),
    user: User = Depends(require("member")),
    db: Session = Depends(get_db),
):
    """Comment and/or (lab staff) change status, assignee or severity — like an issue tracker."""
    t = _ticket_or_404(db, ticket_id)
    eq = t.equipment
    staff = is_lab_staff(eq.lab, user)
    changes_state = data.status is not None or data.assigned_to_id is not None or data.severity is not None
    if changes_state and not staff:
        raise HTTPException(403, "only lab staff can change the ticket")
    if not data.body.strip() and not changes_state:
        raise HTTPException(422, "write a comment or change something")

    change = ""
    if data.severity and data.severity != t.severity:
        t.severity = data.severity
    if data.assigned_to_id is not None:
        t.assigned_to = _check_assignee(db, eq, data.assigned_to_id)
    if data.status and data.status != t.status:
        change = f"{t.status}→{data.status}"
        was_open = t.status in OPEN_TICKET_STATUS
        t.status = data.status
        if data.status in ("resolved", "closed") and was_open:
            t.resolved_at = utcnow()
            t.resolution = data.body
            downtime = (t.resolved_at - t.opened_at).total_seconds() / 3600 if t.took_offline else None
            db.add(MaintenanceRecord(
                equipment_id=eq.id, kind="corrective", title=t.title, ticket_id=t.id, performed_by_id=user.id,
                usage_hours_at=eq.usage_hours, downtime_hours=round(downtime, 2) if downtime else None,
                cost=data.cost, notes=data.body,
            ))
            service.maybe_back_online(db, t)
        elif data.status in OPEN_TICKET_STATUS and not was_open:
            t.resolved_at = None  # reopened
    db.add(TicketComment(ticket=t, author_id=user.id, body=data.body, status_change=change))

    link = f"/maintenance/tickets/{t.id}"
    params = dict(equipment=eq.name, lab=eq.lab.code, title=t.title, user=user.display_name, status=t.status)
    if change:
        kind = "ticket.resolved" if t.status in ("resolved", "closed") else "ticket.updated"
        notify(db, [u for u in [t.reported_by] if u and u.id != user.id], kind, link, **params)
    else:
        watchers = [t.reported_by, t.assigned_to] + ([] if staff else service.staff_for(eq))
        notify(db, [u for u in watchers if u and u.id != user.id], "ticket.comment", link, **params)
    audit(db, user, "maintenance.ticket_update", t, change=change)
    db.commit()
    db.refresh(t)
    return _ticket_out(t, user, with_comments=True)


# ---------------------------------------------------------------- sensors


@router.post("/equipment/{eq_id}/sensors", response_model=SensorOut, status_code=201)
def create_sensor(eq_id: int, data: SensorIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    eq = _eq_or_404(db, eq_id)
    _staff(eq, user)
    token = "qs_" + secrets.token_urlsafe(24)
    ch = new_channel(db, data, lab_id=eq.lab_id, equipment=eq)
    audit(db, user, "maintenance.sensor_create", ch, equipment_id=eq.id)
    db.commit()
    return _sensor_out(ch, token=ch._token, with_trend=False)


def new_channel(db: Session, data: SensorIn, lab_id: int, equipment=None, container=None) -> SensorChannel:
    token = "qs_" + secrets.token_urlsafe(24)
    ch = SensorChannel(lab_id=lab_id, equipment=equipment, container=container, **data.model_dump(),
                       token_hash=_sha(token), state="nodata")
    db.add(ch)
    db.flush()
    ch._token = token  # shown once
    return ch


def _ch_staff(ch: SensorChannel, user: User) -> None:
    if not is_lab_staff(ch.lab, user):
        raise HTTPException(403, "only the lab head, a lab technician or an admin can do this")


def _sensor_or_404(db: Session, ch_id: int) -> SensorChannel:
    ch = db.get(SensorChannel, ch_id)
    if ch is None:
        raise HTTPException(404, "sensor not found")
    return ch


@router.put("/maintenance/sensors/{ch_id}", response_model=SensorOut)
def update_sensor(ch_id: int, data: SensorIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = _sensor_or_404(db, ch_id)
    _ch_staff(ch, user)
    for k, v in data.model_dump().items():
        setattr(ch, k, v)
    if ch.last_value is not None:
        ch.state = service.classify(ch, ch.last_value)
    ch.late_notified_at = None
    db.commit()
    return _sensor_out(ch, db=db)


@router.delete("/maintenance/sensors/{ch_id}", status_code=204)
def delete_sensor(ch_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = _sensor_or_404(db, ch_id)
    _ch_staff(ch, user)
    audit(db, user, "maintenance.sensor_delete", ch)
    db.delete(ch)
    db.commit()


@router.post("/maintenance/sensors/{ch_id}/token", response_model=SensorOut)
def reset_sensor_token(ch_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = _sensor_or_404(db, ch_id)
    _ch_staff(ch, user)
    token = "qs_" + secrets.token_urlsafe(24)
    ch.token_hash = _sha(token)
    db.commit()
    return _sensor_out(ch, token=token, db=db)


@router.get("/maintenance/sensors/{ch_id}/readings")
def sensor_readings(ch_id: int, days: float = 7, db: Session = Depends(get_db)):
    ch = _sensor_or_404(db, ch_id)
    rows = _recent(db, ch, days=min(max(days, 0.01), 366))
    # keep responses small for long ranges: at most ~1500 points
    step = max(1, len(rows) // 1500)
    return {
        "sensor": _sensor_out(ch, db=db),
        "readings": [{"id": r.id, "at": r.at, "value": r.value, "source": r.source, "note": r.note,
                      "user": r.user.display_name if r.user else None} for r in rows[::step]],
    }


@router.post("/maintenance/sensors/{ch_id}/readings")
def manual_reading(ch_id: int, data: ManualIn, _n=Depends(send_notifications_later),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A person types the value read on the gauge (or pastes a column from the logbook)."""
    ch = _sensor_or_404(db, ch_id)
    if not (user.can("admin") or lab_role(ch.lab, user)):
        raise HTTPException(403, "only members of the lab can record readings")
    readings = list(data.readings)
    if data.value is not None:
        readings.append(ReadingIn(value=data.value, at=data.at, note=data.note))
    if not readings:
        raise HTTPException(422, "send `value` or `readings`")
    now = utcnow()
    for r in sorted(readings, key=lambda r: r.at or now):
        at = r.at or now
        if at.tzinfo is None:
            raise HTTPException(422, "`at` must include a time zone")
        if at > now + timedelta(minutes=5):
            raise HTTPException(422, "`at` is in the future")
        service.ingest(db, ch, r.value, at, source="manual", user=user, note=r.note)
    audit(db, user, "maintenance.manual_reading", ch, n=len(readings))
    db.commit()
    return _sensor_out(ch, db=db)


@router.delete("/maintenance/readings/{reading_id}", status_code=204)
def delete_reading(reading_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(SensorReading, reading_id)
    if r is None:
        raise HTTPException(404, "reading not found")
    ch = db.get(SensorChannel, r.channel_id)
    if r.user_id != user.id and not is_lab_staff(ch.lab, user):
        raise HTTPException(403, "only who typed it or lab staff can remove a reading")
    audit(db, user, "maintenance.reading_delete", ch, value=r.value, at=str(r.at))
    db.delete(r)
    db.flush()
    service.recompute_last(db, ch)
    db.commit()


@ingest_router.post("/ingest")
def ingest(
    data: IngestIn,
    _n=Depends(send_notifications_later),
    authorization: str = Header(""),
    db: Session = Depends(get_db),
):
    """Instruments push readings here:  Authorization: Bearer <sensor token>."""
    token = authorization.removeprefix("Bearer ").strip()
    ch = db.scalar(select(SensorChannel).where(SensorChannel.token_hash == _sha(token))) if token else None
    if ch is None:
        raise HTTPException(401, "invalid sensor token")
    readings = list(data.readings)
    if data.value is not None:
        readings.append(ReadingIn(value=data.value, at=data.at))
    if not readings:
        raise HTTPException(422, "send `value` or `readings`")
    now = utcnow()
    for r in sorted(readings, key=lambda r: r.at or now):
        at = r.at or now
        if at.tzinfo is None:
            raise HTTPException(422, "`at` must include a time zone")
        if at > now + timedelta(minutes=5):
            raise HTTPException(422, "`at` is in the future")
        service.ingest(db, ch, r.value, at)
    db.commit()
    return {"accepted": len(readings), "state": ch.state}

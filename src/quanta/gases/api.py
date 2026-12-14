from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db, send_notifications_later
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..equipment.models import Equipment
from ..inventory.models import GHS, Location
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import Lab
from ..maintenance.api import SensorIn, _sensor_out, new_channel
from ..maintenance.models import SensorChannel
from .models import CryoRequest, GasContainer, GasEvent

router = APIRouter(prefix="/api/gases", dependencies=[Depends(current_user)])
Kind = Literal["cylinder", "dewar", "tank", "line", "generator"]
Status = Literal["in_use", "full", "empty", "ordered", "returned"]
# events that also say what state the container is in now
EVENT_STATUS = {"delivered": "full", "connected": "in_use", "refill": "in_use", "exchange": "in_use",
                "returned": "returned", "ordered": "ordered"}
RETURN_WARN_DAYS = 7
TEST_WARN_DAYS = 30


# ---------------------------------------------------------------- helpers


def _lab(db: Session, lab_id: int) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(404, "lab not found")
    return lab


def _container(db: Session, cid: int) -> GasContainer:
    c = db.get(GasContainer, cid)
    if c is None:
        raise HTTPException(404, "container not found")
    return c


def _member(lab: Lab, user: User) -> bool:
    return user.can("admin") or lab_role(lab, user) is not None


def _staff(lab: Lab, user: User) -> None:
    if not is_lab_staff(lab, user):
        raise HTTPException(403, "only the lab head, a lab technician or an admin can do this")


def date_alerts(c: GasContainer, today: date | None = None) -> list[str]:
    today = today or date.today()
    out = []
    if c.status == "returned":
        return out
    if c.rented and c.return_by:
        if c.return_by < today:
            out.append("return_overdue")
        elif c.return_by <= today + timedelta(days=RETURN_WARN_DAYS):
            out.append("return_soon")
    if c.test_due:
        if c.test_due < today:
            out.append("test_overdue")
        elif c.test_due <= today + timedelta(days=TEST_WARN_DAYS):
            out.append("test_soon")
    return out


def _channels(db: Session, c: GasContainer) -> list[SensorChannel]:
    return list(db.scalars(select(SensorChannel).where(SensorChannel.container_id == c.id).order_by(SensorChannel.id)))


def _out(db: Session, c: GasContainer, detail: bool = False) -> dict:
    chans = [_sensor_out(ch, db=db).model_dump() for ch in _channels(db, c)]
    alerts = date_alerts(c)
    for ch in chans:
        if ch["state"] in ("warn", "alarm"):
            alerts.append(f"level_{ch['state']}")
        if ch["late"]:
            alerts.append("reading_late")
    out = {
        "id": c.id, "lab_id": c.lab_id, "lab_code": c.lab.code, "code": c.code, "kind": c.kind, "gas": c.gas,
        "purity": c.purity, "supplier": c.supplier, "serial_number": c.serial_number, "capacity": c.capacity,
        "capacity_unit": c.capacity_unit, "rented": c.rented, "return_by": c.return_by, "test_due": c.test_due,
        "location_id": c.location_id, "location": c.location.path if c.location else "",
        "equipment": {"id": c.equipment.id, "name": c.equipment.name} if c.equipment else None,
        "hazards": c.hazards or [], "status": c.status, "notes": c.notes, "channels": chans,
        "alerts": sorted(set(alerts)), "created_at": c.created_at,
    }
    if detail:
        events = db.scalars(select(GasEvent).where(GasEvent.container_id == c.id).order_by(GasEvent.at.desc(), GasEvent.id.desc()).limit(200))
        events = list(events)
        out["events"] = [{"id": e.id, "kind": e.kind, "amount": e.amount, "unit": e.unit, "cost": e.cost, "note": e.note,
                          "supplier": e.supplier, "order_number": e.order_number,
                          "user": e.user.display_name if e.user else None, "at": e.at} for e in events]
        # an order still waiting for delivery: the delivery form fills in the same company and order number
        for e in events:
            if e.kind in ("delivered", "refill", "exchange"):
                break
            if e.kind == "ordered":
                out["open_order"] = {"supplier": e.supplier, "order_number": e.order_number, "at": e.at}
                break
    return out


# ---------------------------------------------------------------- schemas


class ContainerIn(BaseModel):
    lab_id: int
    kind: Kind = "cylinder"
    gas: str = Field(min_length=1, max_length=80)
    purity: str = Field("", max_length=40)
    supplier: str = Field("", max_length=120)
    serial_number: str = Field("", max_length=80)
    capacity: float | None = Field(None, gt=0)
    capacity_unit: str = Field("L", max_length=12)
    rented: bool = False
    return_by: date | None = None
    test_due: date | None = None
    location_id: int | None = None
    equipment_id: int | None = None
    hazards: list[str] = []
    status: Status = "in_use"
    notes: str = ""

    @field_validator("hazards")
    @classmethod
    def _ghs(cls, v: list[str]) -> list[str]:
        if any(h not in GHS for h in v):
            raise ValueError("unknown GHS pictogram")
        return sorted(set(v))


class EventIn(BaseModel):
    kind: Literal["delivered", "connected", "refill", "exchange", "returned", "ordered", "note"]
    amount: float | None = Field(None, ge=0)
    unit: str = Field("", max_length=12)
    cost: float | None = Field(None, ge=0)
    note: str = Field("", max_length=500)
    supplier: str = Field("", max_length=120)
    order_number: str = Field("", max_length=80)
    at: datetime | None = None


class RequestIn(BaseModel):
    lab_id: int
    gas: str = Field("LN2", min_length=1, max_length=40)
    amount: float = Field(gt=0, le=10000)
    unit: str = Field("L", max_length=12)
    needed_by: datetime | None = None
    purpose: str = Field("", max_length=300)


class DeliverIn(BaseModel):
    delivered_amount: float | None = Field(None, ge=0)
    source_id: int | None = None


# ---------------------------------------------------------------- containers


@router.get("/containers")
def list_containers(lab_id: int | None = None, q: str | None = None, include_returned: bool = False,
                    db: Session = Depends(get_db)):
    stmt = select(GasContainer)
    if lab_id:
        stmt = stmt.where(GasContainer.lab_id == lab_id)
    if not include_returned:
        stmt = stmt.where(GasContainer.status != "returned")
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(GasContainer.gas.ilike(like), GasContainer.code.ilike(like),
                              GasContainer.serial_number.ilike(like), GasContainer.supplier.ilike(like)))
    return [_out(db, c) for c in db.scalars(stmt.order_by(GasContainer.gas, GasContainer.code))]


@router.get("/summary")
def summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    items = list_containers(db=db)
    open_req = db.scalar(select(func.count()).select_from(CryoRequest).where(CryoRequest.status == "requested")) or 0
    return {"containers": len(items), "attention": sum(bool(i["alerts"]) for i in items), "open_requests": open_req}


def _check_refs(db: Session, data: ContainerIn, lab: Lab) -> None:
    if data.location_id:
        loc = db.get(Location, data.location_id)
        if loc is None or loc.lab_id != lab.id:
            raise HTTPException(422, "location must belong to the lab")
    if data.equipment_id and db.get(Equipment, data.equipment_id) is None:
        raise HTTPException(422, "equipment not found")


@router.post("/containers", status_code=201)
def create_container(data: ContainerIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = _lab(db, data.lab_id)
    _staff(lab, user)
    _check_refs(db, data, lab)
    n = db.scalar(select(func.count()).select_from(GasContainer).where(GasContainer.lab_id == lab.id)) or 0
    code = f"{lab.code}-G{n + 1:03d}"
    while db.scalar(select(GasContainer.id).where(GasContainer.code == code)):
        n += 1
        code = f"{lab.code}-G{n + 1:03d}"
    c = GasContainer(**data.model_dump(), code=code)
    db.add(c)
    db.flush()
    db.add(GasEvent(container_id=c.id, kind="delivered" if data.status == "full" else "connected" if data.status == "in_use" else "note",
                    note="cadastro", user_id=user.id))
    audit(db, user, "gases.create", c, code=code)
    db.commit()
    return _out(db, c, detail=True)


@router.get("/containers/{cid}")
def get_container(cid: int, db: Session = Depends(get_db)):
    return _out(db, _container(db, cid), detail=True)


@router.put("/containers/{cid}")
def update_container(cid: int, data: ContainerIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _container(db, cid)
    _staff(c.lab, user)
    if data.lab_id != c.lab_id:
        raise HTTPException(422, "containers can't change lab")
    _check_refs(db, data, c.lab)
    for k, v in data.model_dump().items():
        setattr(c, k, v)
    c.alert_state = ""
    audit(db, user, "gases.update", c)
    db.commit()
    return _out(db, c, detail=True)


@router.delete("/containers/{cid}", status_code=204)
def delete_container(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _container(db, cid)
    _staff(c.lab, user)
    audit(db, user, "gases.delete", c, code=c.code)
    db.delete(c)
    db.commit()


@router.post("/containers/{cid}/events")
def add_event(cid: int, data: EventIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Exchange, refill, delivery, return… Lab members can log; the container status follows."""
    c = _container(db, cid)
    if not _member(c.lab, user):
        raise HTTPException(403, "only members of the lab can log gas events")
    at = data.at or utcnow()
    if at.tzinfo is None:
        raise HTTPException(422, "`at` must include a time zone")
    supplier = data.supplier.strip()
    if not supplier and data.kind in ("ordered", "delivered", "refill", "exchange"):
        supplier = c.supplier
    db.add(GasEvent(container_id=c.id, kind=data.kind, amount=data.amount, unit=data.unit, cost=data.cost,
                    note=data.note, supplier=supplier, order_number=data.order_number.strip(), user_id=user.id, at=at))
    if data.supplier.strip() and not c.supplier:
        c.supplier = data.supplier.strip()
    if data.kind in EVENT_STATUS:
        c.status = EVENT_STATUS[data.kind]
    if data.kind in ("exchange", "returned"):
        c.alert_state = ""
    audit(db, user, f"gases.{data.kind}", c)
    db.commit()
    return _out(db, c, detail=True)


@router.post("/containers/{cid}/sensors", status_code=201)
def add_channel(cid: int, data: SensorIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Level, pressure or weight of a container — typed in by hand, sent by a sensor, or both."""
    c = _container(db, cid)
    _staff(c.lab, user)
    ch = new_channel(db, data, lab_id=c.lab_id, container=c)
    audit(db, user, "gases.sensor_create", c, channel=ch.name)
    db.commit()
    return _sensor_out(ch, token=ch._token, with_trend=False)


# ---------------------------------------------------------------- liquid N2 / He requests


def _req_out(r: CryoRequest) -> dict:
    return {"id": r.id, "lab_id": r.lab_id, "lab_code": r.lab.code, "gas": r.gas, "amount": r.amount, "unit": r.unit,
            "needed_by": r.needed_by, "purpose": r.purpose, "status": r.status,
            "requested_by": {"id": r.requested_by.id, "name": r.requested_by.display_name} if r.requested_by else None,
            "handled_by": r.handled_by.display_name if r.handled_by else None, "delivered_amount": r.delivered_amount,
            "source": {"id": r.source.id, "code": r.source.code} if r.source else None,
            "created_at": r.created_at, "handled_at": r.handled_at}


@router.get("/requests")
def list_requests(lab_id: int | None = None, status: str | None = None, mine: bool = False,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(CryoRequest)
    if lab_id:
        stmt = stmt.where(CryoRequest.lab_id == lab_id)
    if status:
        stmt = stmt.where(CryoRequest.status == status)
    if mine:
        stmt = stmt.where(CryoRequest.requested_by_id == user.id)
    rows = db.scalars(stmt.order_by(CryoRequest.status != "requested", CryoRequest.needed_by.is_(None),
                                    CryoRequest.needed_by, CryoRequest.created_at.desc()).limit(300))
    return [_req_out(r) for r in rows]


@router.post("/requests", status_code=201)
def create_request(data: RequestIn, _n=Depends(send_notifications_later),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = _lab(db, data.lab_id)
    if not _member(lab, user):
        raise HTTPException(403, "only members of the lab can request cryogens")
    if data.needed_by and data.needed_by.tzinfo is None:
        raise HTTPException(422, "`needed_by` must include a time zone")
    r = CryoRequest(**data.model_dump(), requested_by_id=user.id)
    db.add(r)
    db.flush()
    notify(db, lab.users_with("technician") or lab.users_with("head"), "cryo.requested", "/gases?tab=requests",
           lab=lab.code, user=user.display_name, amount=f"{data.amount:g} {data.unit}", gas=data.gas,
           when=data.needed_by.astimezone().strftime("%d/%m %H:%M") if data.needed_by else "—")
    db.commit()
    return _req_out(r)


@router.post("/requests/{rid}/deliver")
def deliver(rid: int, data: DeliverIn, _n=Depends(send_notifications_later),
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(CryoRequest, rid)
    if r is None:
        raise HTTPException(404, "request not found")
    _staff(r.lab, user)
    if r.status != "requested":
        raise HTTPException(409, f"request is {r.status}")
    amount = data.delivered_amount if data.delivered_amount is not None else r.amount
    if data.source_id:
        src = _container(db, data.source_id)
        if src.lab_id != r.lab_id:
            raise HTTPException(422, "source tank must be in the same lab")
        r.source_id = src.id
        db.add(GasEvent(container_id=src.id, kind="note", amount=-amount, unit=r.unit, user_id=user.id,
                        note=f"retirada para {r.requested_by.display_name if r.requested_by else '?'}: {r.purpose}"[:500]))
    r.status, r.delivered_amount, r.handled_by_id, r.handled_at = "delivered", amount, user.id, utcnow()
    if r.requested_by and r.requested_by.id != user.id:
        notify(db, [r.requested_by], "cryo.delivered", "/gases?tab=requests", lab=r.lab.code, gas=r.gas,
               amount=f"{amount:g} {r.unit}", user=user.display_name)
    db.commit()
    return _req_out(r)


@router.post("/requests/{rid}/cancel")
def cancel(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(CryoRequest, rid)
    if r is None:
        raise HTTPException(404, "request not found")
    if r.requested_by_id != user.id and not is_lab_staff(r.lab, user):
        raise HTTPException(403, "only who asked or lab staff can cancel")
    if r.status != "requested":
        raise HTTPException(409, f"request is {r.status}")
    r.status, r.handled_by_id, r.handled_at = "cancelled", user.id, utcnow()
    db.commit()
    return _req_out(r)


# ---------------------------------------------------------------- alerts (rented cylinders, inspections)


def check_gases(db: Session) -> int:
    n = 0
    for c in db.scalars(select(GasContainer).where(GasContainer.status != "returned")):
        state = ",".join(date_alerts(c))
        new = [a for a in state.split(",") if a and a not in (c.alert_state or "").split(",")]
        c.alert_state = state
        if new:
            people = c.lab.users_with("technician") or c.lab.users_with("head")
            for a in new:
                notify(db, people, f"gas.{a}", f"/gases/{c.id}", lab=c.lab.code, gas=c.gas, code=c.code,
                       date=(c.return_by if a.startswith("return") else c.test_due).strftime("%d/%m/%Y"))
            n += 1
    db.commit()
    return n


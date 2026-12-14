"""The first screen: what each person has to do today. The same person may be a student, an advisor and a technician."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import current_user, get_db, get_settings
from ..core.models import User
from ..db import utcnow
from ..equipment.models import Booking, Equipment
from ..gases.models import CryoRequest
from ..inventory.api import alert_of
from ..inventory.models import Item, PurchaseOrder
from ..labs.models import Lab
from ..maintenance.models import OPEN_TICKET_STATUS, MaintenancePlan, MaintenanceTicket
from ..maintenance.service import plan_status
from ..team.board import checklist_out, loan_out, notices_for
from ..team.common import my_labs, today_in
from ..team.funds import grants_for
from ..team.models import Checklist, Document, Incident, Loan, TrainingRequest
from ..team.safety import documents_for
from ..team.trainings import expiring, state_of
from .models import Mentorship
from .people import deadlines_of, reviews_for
from .projects import my_tasks

router = APIRouter(prefix="/api/home", dependencies=[Depends(current_user)])


def _count(db: Session, stmt) -> int:
    return db.scalar(select(func.count()).select_from(stmt.subquery())) or 0


@router.get("")
def home(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    today = today_in(settings)
    tasks = my_tasks(db, user, today)
    soon = today + timedelta(days=14)
    started = [t for t in tasks if t["late"] or t["status"] in ("doing", "review") or (t["until"] and t["until"] <= soon)
               or (t["calc"] and t["calc"]["start"] <= soon) or not t["until"]]
    reviews = reviews_for(db, user)
    notices = notices_for(db, user, today)
    return {
        "today": today,
        "tasks": started[:10], "more_tasks": len(tasks) - len(started[:10]),
        "deadlines": [d for d in deadlines_of(db, user, today) if d["student_id"] == user.id and d["days_left"] <= 120][:6],
        "to_review": [r for r in reviews if not r["mine"] and r["status"] == "pending"],
        "returned": [r for r in reviews if r["mine"] and r["status"] == "changes" and r["current"] == r["revision"]][:5],
        "notices": [n for n in notices if n["pinned"] or not n["read"]][:5],
        "trainings": expiring(db, user, today),
        "checklists": [checklist_out(db, c, user) for c in db.scalars(select(Checklist).where(Checklist.user_id == user.id, Checklist.closed_at.is_(None)))],
        "loans": [loan_out(x, user, today) for x in db.scalars(select(Loan).where(Loan.person_id == user.id, Loan.returned.is_(None)).order_by(Loan.due.is_(None), Loan.due))],
        "documents": [d for d in documents_for(db, user, today) if d["must_read"] and not d["read"]],
        "advises": db.scalar(select(Mentorship.id).where(Mentorship.advisor_id == user.id, Mentorship.status != "ended").limit(1)) is not None,
        "staff": bool(my_labs(db, user, staff=True)),
        "coordinates": user.can("admin") or any(m.role == "head" for lab in my_labs(db, user) for m in lab.memberships if m.user_id == user.id),
    }


@router.get("/staff")
def staff(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The technician's day: everything waiting in the laboratories they run, one list per laboratory."""
    today, now = today_in(settings), utcnow()
    tz = ZoneInfo(settings.timezone)
    out = []
    for lab in my_labs(db, user, staff=True):
        eqs = select(Equipment.id).where(Equipment.lab_id == lab.id)
        plans = [plan_status(p).state for p in db.scalars(select(MaintenancePlan).where(MaintenancePlan.equipment_id.in_(eqs), MaintenancePlan.active.is_(True)))]
        alerts = [alert_of(i, today) for i in db.scalars(select(Item).where(Item.lab_id == lab.id, Item.status == "active"))]
        docs = [state_of(d.expires, today) for d in db.scalars(select(Document).where(Document.lab_id == lab.id))]

        def n(model, *where):
            return _count(db, select(model.id).where(*where))

        waiting = {
            "bookings": n(Booking, Booking.equipment_id.in_(eqs), Booking.status == "pending", Booking.end > now),
            "orders": n(PurchaseOrder, PurchaseOrder.lab_id == lab.id, PurchaseOrder.status == "requested"),
            "receive": n(PurchaseOrder, PurchaseOrder.lab_id == lab.id, PurchaseOrder.status == "ordered"),
            "tickets": n(MaintenanceTicket, MaintenanceTicket.equipment_id.in_(eqs), MaintenanceTicket.status.in_(OPEN_TICKET_STATUS)),
            "maintenance": plans.count("overdue"),
            "cryo": n(CryoRequest, CryoRequest.lab_id == lab.id, CryoRequest.status == "requested"),
            "trainings": n(TrainingRequest, TrainingRequest.lab_id == lab.id, TrainingRequest.status == "pending"),
            "low": sum("low" in a for a in alerts), "expired": sum("expired" in a for a in alerts),
            "loans": n(Loan, Loan.lab_id == lab.id, Loan.returned.is_(None), Loan.due < today),
            "checklists": n(Checklist, Checklist.lab_id == lab.id, Checklist.closed_at.is_(None)),
            "documents": sum(d != "ok" for d in docs),
            "incidents": n(Incident, Incident.lab_id == lab.id, Incident.status == "open"),
        }
        day = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        use = db.scalars(select(Booking).join(Equipment).where(Equipment.lab_id == lab.id, Booking.status == "approved", Booking.end > now,
                                                               Booking.start < day + timedelta(days=1)).order_by(Booking.start))
        out.append({"lab": {"id": lab.id, "code": lab.code, "name": lab.name}, "waiting": waiting,
                    "today": [{"id": b.id, "equipment": b.equipment.name, "user": b.user.display_name, "start": b.start, "end": b.end} for b in use],
                    "stopped": [{"id": e.id, "name": e.name, "status": e.status} for e in db.scalars(select(Equipment).where(
                        Equipment.lab_id == lab.id, Equipment.status != "available").order_by(Equipment.name))]})
    return out


@router.get("/overview")
def overview(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """For who coordinates: one line per laboratory (the ones they head; the server's admin sees all)."""
    today, now = today_in(settings), utcnow()
    labs = list(db.scalars(select(Lab).order_by(Lab.code)))
    if not user.can("admin"):
        labs = [lab for lab in labs if any(m.user_id == user.id and m.role == "head" for m in lab.memberships)]
    month, year = now - timedelta(days=30), now.astimezone(ZoneInfo(settings.timezone)).replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    grants = grants_for(db, user, today)
    out = []
    for lab in labs:
        people = [m.user_id for m in lab.memberships if m.user.active]
        eqs = list(db.scalars(select(Equipment).where(Equipment.lab_id == lab.id)))
        ids = [e.id for e in eqs]
        used = sum((min(b.end, now) - max(b.start, month)).total_seconds() / 3600 for b in db.scalars(select(Booking).where(
            Booking.equipment_id.in_(ids), Booking.status == "approved", Booking.end > month, Booking.start < now)))
        spent = db.scalar(select(func.sum(PurchaseOrder.price)).where(PurchaseOrder.lab_id == lab.id, PurchaseOrder.status == "received",
                                                                      PurchaseOrder.currency == "BRL", PurchaseOrder.received_at >= year)) or 0
        ours = [g for g in grants if g["lab_id"] == lab.id and not g["closed"] and g["currency"] == "BRL"]
        out.append({"id": lab.id, "code": lab.code, "name": lab.name, "people": len(people),
                    "students": db.scalar(select(func.count(func.distinct(Mentorship.student_id))).where(
                        Mentorship.student_id.in_(people), Mentorship.status == "active")) or 0,
                    "equipment": len(eqs), "stopped": sum(e.status != "available" for e in eqs), "hours": round(used, 1),
                    "tickets": _count(db, select(MaintenanceTicket.id).where(MaintenanceTicket.equipment_id.in_(ids), MaintenanceTicket.status.in_(OPEN_TICKET_STATUS))),
                    "spent": spent, "funds_left": sum(g["left"] for g in ours), "funds": len(ours)})
    return out



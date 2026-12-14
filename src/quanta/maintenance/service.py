"""Maintenance logic kept apart from HTTP so it can be tested with a fake clock."""

import logging
import math
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..core.models import User
from ..core.notify import deliver_pending_emails, notify
from ..db import utcnow
from ..equipment.models import Booking, Equipment
from .models import (
    OPEN_TICKET_STATUS,
    MaintenancePlan,
    MaintenanceTicket,
    SensorChannel,
    SensorReading,
)

log = logging.getLogger("uvicorn.error")


def staff_for(eq: Equipment, assigned: User | None = None) -> list[User]:
    """Who hears about maintenance: assignee, else the responsible technician, else lab technicians/heads."""
    if assigned and assigned.active:
        return [assigned]
    if eq.responsible and eq.responsible.active:
        return [eq.responsible]
    return eq.lab.users_with("technician") or eq.lab.users_with("head")


# ---------------------------------------------------------------- preventive plans


@dataclass
class PlanStatus:
    state: str  # ok | due_soon | overdue
    due_at: datetime | None  # by calendar
    days_left: float | None
    hours_left: float | None  # by machine time


def plan_status(plan: MaintenancePlan, now: datetime | None = None) -> PlanStatus:
    now = now or utcnow()
    base = plan.last_done_at or plan.created_at
    due_at = days_left = hours_left = None
    states = []
    if plan.interval_days:
        due_at = base + timedelta(days=plan.interval_days)
        days_left = (due_at - now).total_seconds() / 86400
        states.append("overdue" if days_left < 0 else "due_soon" if days_left <= plan.warn_days else "ok")
    if plan.interval_hours:
        used = plan.equipment.usage_hours - plan.last_done_usage
        hours_left = plan.interval_hours - used
        soon = max(plan.interval_hours * 0.1, 1)
        states.append("overdue" if hours_left < 0 else "due_soon" if hours_left <= soon else "ok")
    order = {"ok": 0, "due_soon": 1, "overdue": 2}
    state = max(states, key=order.get) if states else "ok"
    return PlanStatus(state, due_at, days_left, hours_left)


def check_plans(db: Session, now: datetime | None = None) -> int:
    """Remind people once when a plan becomes due soon, and again when it is overdue."""
    sent = 0
    for plan in db.scalars(select(MaintenancePlan).where(MaintenancePlan.active.is_(True))):
        st = plan_status(plan, now)
        if st.state == "ok" or st.state == plan.notified_state:
            continue
        notify(
            db, staff_for(plan.equipment, plan.assigned_to), f"maintenance.{st.state}",
            f"/equipment/{plan.equipment_id}?tab=maintenance",
            equipment=plan.equipment.name, lab=plan.equipment.lab.code, plan=plan.title,
            due=st.due_at, hours_left=round(st.hours_left, 1) if st.hours_left is not None else None,
        )
        plan.notified_state = st.state
        sent += 1
    db.commit()
    return sent


# ---------------------------------------------------------------- corrective tickets


def take_offline(db: Session, eq: Equipment, reason: str, by: User) -> int:
    """Mark equipment out of service and warn people with upcoming bookings."""
    eq.status, eq.status_note = "out_of_service", reason[:300]
    upcoming = db.scalars(
        select(Booking).where(
            Booking.equipment_id == eq.id, Booking.status.in_(("pending", "approved")), Booking.end > utcnow()
        )
    ).all()
    notify(db, [b.user for b in upcoming], "equipment.unavailable", f"/equipment/{eq.id}",
           equipment=eq.name, lab=eq.lab.code, note=reason, by=by.display_name)
    return len(upcoming)


def maybe_back_online(db: Session, ticket: MaintenanceTicket) -> bool:
    """After resolving a ticket that took the equipment offline, bring it back if nothing else holds it."""
    eq = ticket.equipment
    if not ticket.took_offline or eq.status != "out_of_service":
        return False
    others = db.scalar(
        select(MaintenanceTicket).where(
            MaintenanceTicket.equipment_id == eq.id,
            MaintenanceTicket.id != ticket.id,
            MaintenanceTicket.took_offline.is_(True),
            MaintenanceTicket.status.in_(OPEN_TICKET_STATUS),
        )
    )
    if others:
        return False
    eq.status, eq.status_note = "available", ""
    return True


# ---------------------------------------------------------------- sensors (predictive)


def classify(ch: SensorChannel, v: float) -> str:
    if (ch.alarm_low is not None and v < ch.alarm_low) or (ch.alarm_high is not None and v > ch.alarm_high):
        return "alarm"
    if (ch.warn_low is not None and v < ch.warn_low) or (ch.warn_high is not None and v > ch.warn_high):
        return "warn"
    return "ok"


@dataclass
class Trend:
    slope_per_day: float | None  # in the channel's unit (or decades/day when log scale)
    eta: datetime | None  # when the fitted trend crosses an alarm limit
    limit: float | None


def trend(ch: SensorChannel, readings: list[SensorReading], now: datetime | None = None) -> Trend:
    """Least-squares line through recent readings; extrapolate to the nearest alarm limit."""
    now = now or utcnow()
    pts = [(r.at, r.value) for r in readings if not ch.log_scale or r.value > 0]
    if len(pts) < 3:  # a few hand-typed daily readings are already enough for a rough forecast
        return Trend(None, None, None)
    t0 = pts[0][0]
    xs = [(at - t0).total_seconds() / 86400 for at, _ in pts]
    ys = [math.log10(v) if ch.log_scale else v for _, v in pts]
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        return Trend(None, None, None)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    x_now = (now - t0).total_seconds() / 86400
    y_now = my + slope * (x_now - mx)
    limit = ch.alarm_high if slope > 0 else ch.alarm_low if slope < 0 else None
    eta = None
    if limit is not None and (not ch.log_scale or limit > 0):
        y_lim = math.log10(limit) if ch.log_scale else limit
        days = (y_lim - y_now) / slope
        # only meaningful if we are still inside the limit and it's within a year
        if 0 < days <= 365:
            eta = now + timedelta(days=days)
    return Trend(slope, eta, limit)


def owner_of(ch: SensorChannel) -> tuple[str, "object", list[User], str]:
    """(name, lab, people to warn, link) for whatever the channel measures."""
    if ch.equipment is not None:
        eq = ch.equipment
        return eq.name, eq.lab, staff_for(eq), f"/equipment/{eq.id}?tab=maintenance"
    c = ch.container
    lab = ch.lab
    people = lab.users_with("technician") or lab.users_with("head")
    name = f"{c.gas} {c.code}" if c is not None else lab.code
    return name, lab, people, f"/gases/{c.id}" if c is not None else "/gases"


def ingest(db: Session, ch: SensorChannel, value: float, at: datetime, *, source: str = "auto",
           user: User | None = None, note: str = "") -> str:
    """Store a reading (automatic or typed in); notify when a channel leaves its range."""
    db.add(SensorReading(channel_id=ch.id, at=at, value=value, source=source, user_id=user.id if user else None, note=note))
    if ch.last_at is None or at >= ch.last_at:
        ch.last_value, ch.last_at = value, at
        ch.late_notified_at = None
    new = classify(ch, value)
    old = ch.state
    if new != old and (ch.last_at == at):
        ch.state = new
        name, lab, people, link = owner_of(ch)
        params = dict(equipment=name, lab=lab.code, channel=ch.name, value=f"{value:g}", unit=ch.unit)
        if new in ("warn", "alarm"):
            notify(db, people, f"sensor.{new}", link, **params)
        elif old == "alarm":
            notify(db, people, "sensor.recovered", link, **params)
        if new == "alarm" and ch.equipment is not None:
            open_ticket = db.scalar(
                select(MaintenanceTicket).where(
                    MaintenanceTicket.sensor_channel_id == ch.id,
                    MaintenanceTicket.status.in_(OPEN_TICKET_STATUS),
                )
            )
            if open_ticket is None:
                db.add(MaintenanceTicket(
                    equipment_id=ch.equipment.id, severity="high", sensor_channel_id=ch.id,
                    title=f"Alarme: {ch.name} = {value:g} {ch.unit}".strip()[:200],
                    description="Ticket aberto automaticamente pelo sensor.",
                ))
    return ch.state


def recompute_last(db: Session, ch: SensorChannel) -> None:
    """After a reading is deleted (typo), the latest remaining one is the current value."""
    last = db.scalar(select(SensorReading).where(SensorReading.channel_id == ch.id).order_by(SensorReading.at.desc()).limit(1))
    ch.last_value, ch.last_at = (last.value, last.at) if last else (None, None)
    ch.state = classify(ch, last.value) if last else "nodata"


def is_late(ch: SensorChannel, now: datetime | None = None) -> bool:
    if not ch.read_every_hours:
        return False
    now = now or utcnow()
    ref = ch.last_at or ch.created_at
    return now - ref > timedelta(hours=ch.read_every_hours)


def check_late_readings(db: Session, now: datetime | None = None) -> int:
    """Remind once when a routine manual reading (e.g. daily He level) wasn't taken."""
    n = 0
    for ch in db.scalars(select(SensorChannel).where(SensorChannel.read_every_hours.is_not(None))):
        if is_late(ch, now) and ch.late_notified_at is None:
            name, lab, people, link = owner_of(ch)
            notify(db, people, "sensor.late", link, equipment=name, lab=lab.code, channel=ch.name,
                   hours=f"{ch.read_every_hours:g}")
            ch.late_notified_at = now or utcnow()
            n += 1
    return n


# ---------------------------------------------------------------- background job


def start_maintenance_worker(app, every_seconds: int = 600) -> threading.Event:
    stop = threading.Event()

    def loop():
        while not stop.wait(every_seconds):
            try:
                with app.state.sessionmaker() as db:
                    if check_plans(db) + check_late_readings(db):
                        db.commit()
                        deliver_pending_emails(app.state.sessionmaker, app.state.settings)
            except Exception as e:  # keep the worker alive
                log.warning("maintenance check: %s", e)

    threading.Thread(target=loop, name="quanta-maintenance", daemon=True).start()
    return stop

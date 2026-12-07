"""Booking rules shared by local bookings and bookings coming from partner servers."""

from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.models import User
from ..db import utcnow
from .models import Booking, Equipment

ACTIVE = ("pending", "approved")


def validate_new_booking(db: Session, eq: Equipment, start: datetime, end: datetime, staff: bool) -> None:
    now = utcnow()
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


def approvers(eq: Equipment) -> list[User]:
    """Who is asked to approve: the responsible technician, else all technicians, else heads."""
    if eq.responsible and eq.responsible.active:
        return [eq.responsible]
    return eq.lab.users_with("technician") or eq.lab.users_with("head")


def notification_params(b: Booking, **extra) -> dict:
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

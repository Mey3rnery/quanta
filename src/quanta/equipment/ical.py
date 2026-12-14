"""Read-only iCalendar (RFC 5545) feed per user.

Subscribing to the URL in Google Calendar, Outlook or a phone shows the user's bookings and,
for lab heads/technicians, every booking on their labs' equipment. No OAuth needed.
"""

from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import get_db, get_settings
from ..core.models import CalendarToken, User
from ..db import utcnow
from ..labs.models import LabMembership
from .models import Booking, Equipment

router = APIRouter(prefix="/api/calendar")

STATUS = {"approved": "CONFIRMED", "pending": "TENTATIVE", "rejected": "CANCELLED", "cancelled": "CANCELLED"}
LABEL = {
    "pt-BR": {"pending": "aguardando aprovação", "rejected": "recusada", "cancelled": "cancelada", "maybe": "talvez"},
    "en": {"pending": "awaiting approval", "rejected": "rejected", "cancelled": "cancelled", "maybe": "maybe"},
}


def _esc(text: str) -> str:
    return (
        text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """Lines longer than 75 octets are folded (RFC 5545 §3.1)."""
    data = line.encode()
    if len(data) <= 75:
        return line
    parts, chunk = [], b""
    for ch in line:
        b = ch.encode()
        if len(chunk) + len(b) > (75 if not parts else 74):
            parts.append(chunk.decode())
            chunk = b""
        chunk += b
    parts.append(chunk.decode())
    return "\r\n ".join(parts)


def _dt(d: datetime) -> str:
    return d.strftime("%Y%m%dT%H%M%SZ")


def build_ics(bookings: list[Booking], user: User, settings: Settings, host: str, chat_events=(), seminars=(), research=()) -> str:
    labels = LABEL.get(user.locale, LABEL["en"])
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Quanta//Lab bookings//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:Quanta – {_esc(user.display_name)}",
        "X-PUBLISHED-TTL:PT1H",
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
    ]
    stamp = _dt(utcnow())
    for b in bookings:
        eq = b.equipment
        summary = f"{eq.name} [{eq.lab.code}]"
        if b.user_id != user.id:
            summary += f" – {b.user.display_name}"
        if b.status in labels:
            summary += f" ({labels[b.status]})"
        desc = "\n".join(x for x in (b.purpose, f"{settings.public_url}/bookings/{b.id}") if x)
        lines += [
            "BEGIN:VEVENT",
            f"UID:booking-{b.id}@{host}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_dt(b.start)}",
            f"DTEND:{_dt(b.end)}",
            f"SEQUENCE:{b.sequence}",
            f"STATUS:{STATUS[b.status]}",
            f"SUMMARY:{_esc(summary)}",
            f"LOCATION:{_esc(eq.location or eq.lab.location or eq.lab.name)}",
            f"DESCRIPTION:{_esc(desc)}",
            f"URL:{settings.public_url}/bookings/{b.id}",
            "END:VEVENT",
        ]
    for m, status in chat_events:  # events from conversations I said yes/maybe to
        ev = m.meta
        start, end = datetime.fromisoformat(ev["start"]), datetime.fromisoformat(ev["end"])
        desc = "\n".join(x for x in (ev.get("description", ""), ev.get("url", ""), f"{settings.public_url}/chat/{m.conversation_id}") if x)
        summary = ev["title"] + (f" ({LABEL.get(user.locale, LABEL['en'])['maybe']})" if status == "maybe" else "")
        lines += [
            "BEGIN:VEVENT",
            f"UID:chat-event-{m.id}@{host}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_dt(start.astimezone(UTC))}",
            f"DTEND:{_dt(end.astimezone(UTC))}",
            f"STATUS:{'CONFIRMED' if status == 'yes' else 'TENTATIVE'}",
            f"SUMMARY:{_esc(summary)}",
            f"LOCATION:{_esc(ev.get('location', ''))}",
            f"DESCRIPTION:{_esc(desc)}",
            "END:VEVENT",
        ]
    for s in seminars:  # lab seminars I attend
        from ..seminars.api import speaker_label

        desc = "\n".join(x for x in (speaker_label(s), s.online_url, f"{settings.public_url}/seminars/{s.id}") if x)
        lines += [
            "BEGIN:VEVENT",
            f"UID:seminar-{s.id}@{host}",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_dt(s.start.astimezone(UTC))}",
            f"DTEND:{_dt(s.end.astimezone(UTC))}",
            "STATUS:CONFIRMED",
            f"SUMMARY:{_esc(f'{s.title} [{s.lab.code}]')}",
            f"LOCATION:{_esc(s.location or s.online_url)}",
            f"DESCRIPTION:{_esc(desc)}",
            f"URL:{settings.public_url}/seminars/{s.id}",
            "END:VEVENT",
        ]
    for uid, it in research:  # activities, deadlines and meetings
        desc = "\n".join(x for x in (it.description, it.url) if x)
        start, end = it.start.astimezone(UTC), it.end.astimezone(UTC)
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}@{host}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{start:%Y%m%d}" if it.all_day else f"DTSTART:{_dt(start)}",
            f"DTEND;VALUE=DATE:{end:%Y%m%d}" if it.all_day else f"DTEND:{_dt(end)}",
            *(["TRANSP:TRANSPARENT"] if it.all_day else []),
            "STATUS:CONFIRMED",
            f"SUMMARY:{_esc(it.title)}",
            f"DESCRIPTION:{_esc(desc)}",
            f"URL:{it.url}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


@router.get("/{token}.ics", include_in_schema=False)
def calendar_feed(
    token: str, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    row = db.scalar(select(CalendarToken).where(CalendarToken.token == token))
    if row is None:
        raise HTTPException(404, "unknown calendar")
    user = db.get(User, row.user_id)
    if user is None or not user.active:
        raise HTTPException(404, "unknown calendar")

    now = utcnow()
    staff_labs = select(LabMembership.lab_id).where(
        LabMembership.user_id == user.id, LabMembership.role.in_(("head", "technician"))
    )
    stmt = (
        select(Booking)
        .join(Equipment)
        .where(
            or_(Booking.user_id == user.id, Equipment.lab_id.in_(staff_labs)),
            Booking.end > now - timedelta(days=90),
            Booking.start < now + timedelta(days=400),
            # cancelled/rejected stay in the feed for a while so calendars remove them
            or_(Booking.status.in_(("pending", "approved")), Booking.start > now - timedelta(days=30)),
        )
        .order_by(Booking.start)
    )
    host = urlsplit(settings.public_url).hostname or "quanta"
    from ..chat.models import EventRsvp, Message

    chat_events = [
        (m, status)
        for m, status in db.execute(
            select(Message, EventRsvp.status)
            .join(EventRsvp, EventRsvp.message_id == Message.id)
            .where(EventRsvp.user_id == user.id, EventRsvp.status.in_(("yes", "maybe")),
                   Message.kind == "event", Message.deleted_at.is_(None))
        )
        if datetime.fromisoformat(m.meta["end"]) > now - timedelta(days=90)
    ]
    from ..seminars.api import seminars_for

    seminars = seminars_for(db, user, now - timedelta(days=90), now + timedelta(days=400))
    from ..research.agenda import items

    research = items(db, user, settings, now - timedelta(days=90), now + timedelta(days=400)).items()
    body = build_ics(list(db.scalars(stmt)), user, settings, host, chat_events, seminars, research)
    return Response(
        body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'inline; filename="quanta.ics"', "Cache-Control": "no-store"},
    )

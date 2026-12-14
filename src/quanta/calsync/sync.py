"""Sync engine: make the external calendar match what Quanta has, and copy external events in."""

import hashlib
import json
import logging
import threading
from datetime import timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core import crypto
from ..core.models import User
from ..db import utcnow
from .models import CalendarLink, ExternalEvent, SyncedItem
from .providers import CalDAV, CalError, Google, Item, Microsoft

log = logging.getLogger("uvicorn.error")
PULL_BEFORE, PULL_AFTER = timedelta(days=14), timedelta(days=120)
PUSH_AFTER = timedelta(days=180)
_lock = threading.Lock()


def provider_for(link: CalendarLink, settings: Settings, http: httpx.Client, db: Session | None = None):
    secret = crypto.decrypt(settings, link.secret_enc)
    if link.provider == "caldav":
        return CalDAV(link.url, link.username, secret, link.calendar_id, allow_http=settings.mail_allow_private_hosts)

    def save(tokens: dict) -> None:
        link.secret_enc = crypto.encrypt(settings, json.dumps(tokens))
        if db is not None:
            db.commit()

    tokens = json.loads(secret)
    if link.provider == "google":
        return Google(http, tokens, settings.google_client_id, settings.google_client_secret, link.calendar_id, on_tokens=save)
    return Microsoft(http, tokens, settings.microsoft_client_id, settings.microsoft_client_secret, link.calendar_id,
                     tenant=settings.microsoft_tenant, on_tokens=save)


def desired(db: Session, user: User, settings: Settings) -> dict[str, Item]:
    """What should be in this person's calendar: their bookings and events they'll attend."""
    from ..chat.models import EventRsvp, Message
    from ..equipment.models import Booking
    from datetime import datetime

    now = utcnow()
    out: dict[str, Item] = {}
    rows = db.scalars(select(Booking).where(
        Booking.user_id == user.id, Booking.status.in_(("pending", "approved")),
        Booking.end > now - timedelta(days=1), Booking.start < now + PUSH_AFTER))
    for b in rows:
        eq = b.equipment
        pending = " (aguardando aprovação)" if b.status == "pending" else ""
        out[f"quanta-booking-{b.id}"] = Item(
            title=f"{eq.name} [{eq.lab.code}]{pending}", start=b.start, end=b.end,
            location=eq.location or eq.lab.location or eq.lab.name, description=b.purpose,
            url=f"{settings.public_url}/bookings/{b.id}")
    rsvps = db.execute(
        select(Message, EventRsvp.status).join(EventRsvp, EventRsvp.message_id == Message.id).where(
            EventRsvp.user_id == user.id, EventRsvp.status.in_(("yes", "maybe")),
            Message.kind == "event", Message.deleted_at.is_(None)))
    for m, status in rsvps:
        ev = m.meta or {}
        start, end = datetime.fromisoformat(ev["start"]), datetime.fromisoformat(ev["end"])
        if end < now - timedelta(days=1) or start > now + PUSH_AFTER:
            continue
        out[f"quanta-event-{m.id}"] = Item(
            title=ev["title"] + (" (talvez)" if status == "maybe" else ""), start=start, end=end,
            location=ev.get("location", ""), description=ev.get("description", ""),
            url=ev.get("url") or f"{settings.public_url}/chat/{m.conversation_id}")
    from ..seminars.api import seminars_for, speaker_label

    for s in seminars_for(db, user, now - timedelta(days=1), now + PUSH_AFTER):
        out[f"quanta-seminar-{s.id}"] = Item(
            title=f"{s.title} [{s.lab.code}]", start=s.start, end=s.end, location=s.location or s.online_url,
            description="\n".join(x for x in (speaker_label(s), s.online_url) if x), url=f"{settings.public_url}/seminars/{s.id}")
    from ..research.agenda import items

    out.update(items(db, user, settings, now - timedelta(days=1), now + PUSH_AFTER))
    return out


def _fp(item: Item) -> str:
    raw = json.dumps([item.title, item.start.isoformat(), item.end.isoformat(), item.location, item.description, item.url,
                      *(["all_day"] if item.all_day else [])])
    return hashlib.sha256(raw.encode()).hexdigest()


def sync_link(db: Session, link: CalendarLink, settings: Settings, http: httpx.Client) -> dict:
    stats = {"created": 0, "updated": 0, "deleted": 0, "pulled": 0}
    try:
        prov = provider_for(link, settings, http, db)
        user = db.get(User, link.user_id)
        mapping = {s.quanta_uid: s for s in link.items}
        if link.push:
            want = desired(db, user, settings)
            for uid, item in want.items():
                fp = _fp(item)
                have = mapping.get(uid)
                if have is None:
                    rid = prov.put(None, uid, item)
                    link.items.append(SyncedItem(quanta_uid=uid, remote_id=rid, fingerprint=fp))
                    stats["created"] += 1
                elif have.fingerprint != fp:
                    have.remote_id = prov.put(have.remote_id, uid, item)
                    have.fingerprint = fp
                    stats["updated"] += 1
            for uid, have in list(mapping.items()):
                if uid not in want:  # cancelled booking, RSVP withdrawn…
                    prov.delete(have.remote_id)
                    link.items.remove(have)
                    stats["deleted"] += 1
        db.execute(delete(ExternalEvent).where(ExternalEvent.link_id == link.id))
        if link.pull:
            ours = {s.remote_id for s in link.items}
            now = utcnow()
            for e in prov.events(now - PULL_BEFORE, now + PULL_AFTER):
                if e.remote_id in ours or e.remote_id.startswith("quanta-"):
                    continue  # don't echo our own items back
                db.add(ExternalEvent(link_id=link.id, remote_id=e.remote_id[:500], title=e.title[:300], start=e.start,
                                     end=e.end, all_day=e.all_day, location=e.location[:300]))
                stats["pulled"] += 1
        link.last_sync_at, link.last_error = utcnow(), ""
    except (CalError, ValueError) as e:
        link.last_error = str(e)[:500]
        db.commit()
        raise CalError(str(e)) from None
    db.commit()
    return stats


def sync_all(factory, settings: Settings, state) -> None:
    from ..federation.service import http_client

    with _lock, factory() as db, http_client(state) as http:
        for link in db.scalars(select(CalendarLink)).all():
            try:
                sync_link(db, link, settings, http)
            except CalError as e:
                log.warning("calendar sync %s (user %s): %s", link.provider, link.user_id, e)


def start_calendar_worker(app, every_seconds: int = 600) -> threading.Event:
    stop = threading.Event()

    def loop():
        while not stop.wait(every_seconds):
            try:
                sync_all(app.state.sessionmaker, app.state.settings, app.state)
            except Exception as e:
                log.warning("calendar sync: %s", e)

    threading.Thread(target=loop, name="quanta-calsync", daemon=True).start()
    return stop

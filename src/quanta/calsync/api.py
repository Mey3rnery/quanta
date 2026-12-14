import json
import time
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core import crypto
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..federation.service import http_client
from .models import CalendarLink, ExternalEvent
from .providers import CalDAV, CalError, Google, Microsoft, authorize_url, exchange_code
from .sync import desired, provider_for, sync_link

router = APIRouter(prefix="/api/calsync", dependencies=[Depends(current_user)])
STATE_TTL = 600
COLORS = ("grape", "teal", "orange", "cyan", "pink", "lime", "violet", "red")


class CalDavIn(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=1000)
    calendar_id: str = Field("", max_length=500)
    name: str = Field("", max_length=200)


class LinkUpdate(BaseModel):
    push: bool | None = None
    pull: bool | None = None
    calendar_id: str | None = Field(None, max_length=500)
    calendar_name: str | None = Field(None, max_length=200)
    color: str | None = None


def _out(link: CalendarLink) -> dict:
    return {
        "id": link.id, "provider": link.provider, "name": link.name, "calendar_id": link.calendar_id,
        "calendar_name": link.calendar_name, "push": link.push, "pull": link.pull, "color": link.color,
        "last_sync_at": link.last_sync_at, "last_error": link.last_error, "items": len(link.items),
    }


def _link(db: Session, link_id: int, user: User) -> CalendarLink:
    link = db.get(CalendarLink, link_id)
    if link is None or link.user_id != user.id:
        raise HTTPException(404, "calendar connection not found")
    return link


def _run(fn):
    try:
        return fn()
    except CalError as e:
        raise HTTPException(502, str(e)) from None


def _next_color(db: Session, user: User) -> str:
    used = {link.color for link in db.scalars(select(CalendarLink).where(CalendarLink.user_id == user.id))}
    return next((c for c in COLORS if c not in used), "grape")


@router.get("/providers")
def providers(settings: Settings = Depends(get_settings)):
    return {"caldav": True, "google": bool(settings.google_client_id), "microsoft": bool(settings.microsoft_client_id)}


@router.get("/links")
def list_links(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [_out(link) for link in db.scalars(select(CalendarLink).where(CalendarLink.user_id == user.id))]


# ---------------------------------------------------------------- CalDAV


@router.post("/caldav/discover")
def caldav_discover(data: CalDavIn, settings: Settings = Depends(get_settings)):
    """Log in and list the calendars of a CalDAV account."""
    from ..mail.client import MailError, check_host
    from urllib.parse import urlsplit

    try:
        check_host(urlsplit(data.url).hostname or "", settings.mail_allow_private_hosts)
    except MailError as e:
        raise HTTPException(502, str(e).replace("mail ", "")) from None
    return _run(lambda: CalDAV(data.url, data.username, data.password, allow_http=settings.mail_allow_private_hosts).calendars())


@router.post("/caldav", status_code=201)
def caldav_connect(data: CalDavIn, user: User = Depends(current_user), db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    cals = caldav_discover(data, settings)
    cal = next((c for c in cals if c["id"] == data.calendar_id), cals[0] if cals else None)
    if cal is None:
        raise HTTPException(422, "this account has no calendars")
    link = CalendarLink(user_id=user.id, provider="caldav", url=data.url, username=data.username,
                        name=data.name or data.username, secret_enc=crypto.encrypt(settings, data.password),
                        calendar_id=cal["id"], calendar_name=cal["name"], color=_next_color(db, user))
    db.add(link)
    db.flush()
    audit(db, user, "calendar.connect", link, provider="caldav")
    db.commit()
    return _out(link)


# ---------------------------------------------------------------- OAuth (Google / Microsoft)


def _client(settings: Settings, provider: str) -> tuple[str, str]:
    cid = getattr(settings, f"{provider}_client_id")
    secret = getattr(settings, f"{provider}_client_secret")
    if not cid:
        raise HTTPException(404, f"{provider} calendar is not configured on this server")
    return cid, secret


def _redirect_uri(settings: Settings, provider: str) -> str:
    return f"{settings.public_url}/api/calsync/oauth/{provider}/callback"


@router.get("/oauth/{provider}/start")
def oauth_start(provider: Literal["google", "microsoft"], user: User = Depends(current_user),
                settings: Settings = Depends(get_settings)):
    cid, _ = _client(settings, provider)
    # signed + encrypted state: who started it, for which provider, and when (no server-side table)
    state = crypto.encrypt(settings, json.dumps({"u": user.id, "p": provider, "t": time.time()}))
    return {"url": authorize_url(provider, cid, _redirect_uri(settings, provider), state, settings.microsoft_tenant)}


@router.get("/oauth/{provider}/callback")
def oauth_callback(provider: Literal["google", "microsoft"], request: Request, code: str = "", state: str = "",
                   error: str = "", user: User = Depends(current_user), db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    if error:
        return RedirectResponse(f"/calendar?error={error}", status_code=303)
    try:
        st = json.loads(crypto.decrypt(settings, state))
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(400, "invalid state") from None
    if st.get("u") != user.id or st.get("p") != provider or time.time() - st.get("t", 0) > STATE_TTL:
        raise HTTPException(400, "this authorization link expired or belongs to someone else")
    cid, secret = _client(settings, provider)
    with http_client(request) as http:
        tokens = _run(lambda: exchange_code(http, provider, cid, secret, code, _redirect_uri(settings, provider),
                                            settings.microsoft_tenant))
        cls = Google if provider == "google" else Microsoft
        cals = _run(lambda: cls(http, tokens, cid, secret, tenant=settings.microsoft_tenant).calendars())
    primary = next((c for c in cals if c.get("primary")), cals[0] if cals else {"id": "", "name": ""})
    account = primary["id"] if provider == "google" and "@" in primary["id"] else provider.capitalize()
    link = CalendarLink(user_id=user.id, provider=provider, name=account, secret_enc=crypto.encrypt(settings, json.dumps(tokens)),
                        calendar_id=primary["id"], calendar_name=primary["name"], color=_next_color(db, user))
    db.add(link)
    db.flush()
    audit(db, user, "calendar.connect", link, provider=provider)
    db.commit()
    return RedirectResponse(f"/calendar?connected={provider}", status_code=303)


# ---------------------------------------------------------------- manage & sync


@router.get("/links/{link_id}/calendars")
def link_calendars(link_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    link = _link(db, link_id, user)
    with http_client(request) as http:
        return _run(lambda: provider_for(link, settings, http, db).calendars())


@router.patch("/links/{link_id}")
def update_link(link_id: int, data: LinkUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    link = _link(db, link_id, user)
    changes = data.model_dump(exclude_none=True)
    if "color" in changes and changes["color"] not in COLORS:
        raise HTTPException(422, "unknown color")
    if "calendar_id" in changes and changes["calendar_id"] != link.calendar_id:
        link.items.clear()  # new target calendar: push everything again there
    for k, v in changes.items():
        setattr(link, k, v)
    db.commit()
    return _out(link)


@router.post("/links/{link_id}/sync")
def sync_now(link_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db),
             settings: Settings = Depends(get_settings)):
    link = _link(db, link_id, user)
    with http_client(request) as http:
        stats = _run(lambda: sync_link(db, link, settings, http))
    return {**_out(link), "stats": stats}


@router.delete("/links/{link_id}", status_code=204)
def disconnect(link_id: int, request: Request, remove_items: bool = True, user: User = Depends(current_user),
               db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Disconnect; by default also remove from that calendar what Quanta had put there."""
    link = _link(db, link_id, user)
    if remove_items and link.items:
        try:
            with http_client(request) as http:
                prov = provider_for(link, settings, http, db)
                for item in link.items:
                    prov.delete(item.remote_id)
        except (CalError, ValueError):
            pass  # account may already be revoked; still disconnect here
    audit(db, user, "calendar.disconnect", link)
    db.delete(link)
    db.commit()


# ---------------------------------------------------------------- my agenda


@router.get("/agenda")
def agenda(start: datetime, end: datetime, user: User = Depends(current_user), db: Session = Depends(get_db),
           settings: Settings = Depends(get_settings)):
    """Everything in one view: my Quanta items and my external calendars."""
    if end - start > timedelta(days=62):
        raise HTTPException(422, "range too large")
    items = []
    mine = desired(db, user, settings)
    from ..research.agenda import items as research

    mine.update(research(db, user, settings, start, end))  # plans go further than what is sent to other calendars
    for uid, it in mine.items():
        if it.end > start and it.start < end:
            kind = uid.split("-")[1]  # booking, event, seminar, task, project, deadline, meeting
            items.append({"id": uid, "source": "quanta", "kind": kind,
                          "title": it.title, "start": it.start, "end": it.end, "all_day": it.all_day, "location": it.location, "url": it.url})
    links = {link.id: link for link in db.scalars(select(CalendarLink).where(CalendarLink.user_id == user.id))}
    if links:
        for e in db.scalars(select(ExternalEvent).where(
                ExternalEvent.link_id.in_(links), ExternalEvent.end > start, ExternalEvent.start < end)):
            link = links[e.link_id]
            items.append({"id": f"ext-{e.id}", "source": link.provider, "kind": "external", "title": e.title,
                          "start": e.start, "end": e.end, "all_day": e.all_day, "location": e.location,
                          "calendar": link.calendar_name or link.name, "color": link.color})
    return sorted(items, key=lambda x: x["start"])


@router.get("/busy")
def busy(start: datetime, end: datetime, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """My external commitments overlapping a time (warns before booking)."""
    links = db.scalars(select(CalendarLink.id).where(CalendarLink.user_id == user.id, CalendarLink.pull.is_(True))).all()
    if not links:
        return []
    rows = db.scalars(select(ExternalEvent).where(
        ExternalEvent.link_id.in_(links), ExternalEvent.all_day.is_(False),
        ExternalEvent.end > start, ExternalEvent.start < end).order_by(ExternalEvent.start))
    return [{"title": e.title, "start": e.start, "end": e.end} for e in rows]


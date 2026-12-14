"""The lab's hub: the computer that keeps everything, and the devices that connect to it."""

import asyncio
import hmac
import time
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.api import UserCreate, UserOut, _create_user, _set_cookie
from ..core.deps import audit, current_user, get_db, get_settings, require
from ..core.models import User
from ..core.security import create_session
from ..db import utcnow
from ..labs.api import is_lab_staff
from ..labs.models import Lab, LabMembership
from . import service
from .models import Device
from .service import Config, Hub, Invite

router = APIRouter(prefix="/api/hub", tags=["hub"])
# questions of the app itself, never of a person
app_router = APIRouter(prefix="/api/hub/app", include_in_schema=False)


def get_hub(request: Request) -> Hub:
    return request.app.state.hub


# ---------------------------------------------------------------- the page


def _invites(user: User, db: Session) -> list[Lab]:
    """Labs this person may bring somebody new into."""
    return [x for x in db.scalars(select(Lab).order_by(Lab.name)) if is_lab_staff(x, user)]


@router.get("")
def state(user: User = Depends(current_user), db: Session = Depends(get_db), hub: Hub = Depends(get_hub)):
    c, admin = hub.config, user.can("admin")
    q = select(Device).order_by(Device.name, Device.id)
    if not admin:
        q = q.where(Device.user_id == user.id)
    connected = set(hub.status.get("connected", [])) if hub.app else set()
    return {
        "app": hub.app, "on": c.on, "outside": c.outside, "name": c.name, "can_manage": admin,
        "ready": hub.app and c.on and bool(hub.status.get("id")), "reachable": hub.app and bool(hub.status.get("reachable")),
        "error": hub.status.get("error", "") if hub.app and admin else "",
        "firewall": admin and hub.app and c.on and service.firewall(), "port": service.PORT,
        "labs": [{"id": x.id, "name": x.name, "code": x.code} for x in _invites(user, db)],
        "devices": [{"id": d.id, "name": d.name, "person": d.user.display_name if d.user else "", "mine": d.user_id == user.id,
                     "created_at": d.created_at, "last_seen": d.last_seen, "connected": d.key in connected} for d in db.scalars(q)],
    }


class ConfigIn(BaseModel):
    on: bool
    outside: bool = False
    name: str = Field("", max_length=60)


@router.put("")
def configure(data: ConfigIn, admin: User = Depends(require("admin")), db: Session = Depends(get_db), hub: Hub = Depends(get_hub)):
    if data.on and not hub.app:
        raise HTTPException(409, "o hub só funciona pelo aplicativo do Quanta; este é só o servidor")
    name = data.name.strip() or db.scalar(select(Lab.name).order_by(Lab.id)) or "Quanta"
    hub.save(Config(data.on, data.outside, name))
    audit(db, admin, "hub.config", None, on=data.on, outside=data.outside)
    db.commit()
    return state(admin, db, hub)


@router.post("/firewall")
def firewall(admin: User = Depends(require("admin")), hub: Hub = Depends(get_hub)):
    if not hub.app or not service.open_firewall():
        raise HTTPException(409, f"não deu para mudar o firewall por aqui; no terminal: sudo {' '.join(service.RULE)}")
    return {"ok": True}


class CodeIn(BaseModel):
    kind: Literal["me", "person"] = "me"
    lab_id: int | None = None


@router.post("/codes", status_code=201)
def new_code(data: CodeIn, user: User = Depends(current_user), db: Session = Depends(get_db), hub: Hub = Depends(get_hub)):
    """A code for one more device: of whoever asks, or of somebody new who will create an account."""
    if not (hub.app and hub.config.on and hub.status.get("id")):
        raise HTTPException(409, "o hub está desligado")
    if data.kind == "person":
        lab = db.get(Lab, data.lab_id) if data.lab_id else None
        if data.lab_id and lab is None:
            raise HTTPException(404, "laboratório não encontrado")
        if not user.can("admin") and not (lab and is_lab_staff(lab, user)):
            raise HTTPException(403, "só o administrador, o chefe ou o técnico do laboratório pode convidar")
    code = hub.new_code(Invite(data.kind, user.id, data.lab_id if data.kind == "person" else None))
    return {"code": code, "link": f"quanta:{hub.status['id']}:{code}" + ("" if hub.config.outside else ":rede"), "minutes": service.CODE_LIFE // 60}


@router.delete("/devices/{device_id}", status_code=204)
def remove(device_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), hub: Hub = Depends(get_hub)):
    d = db.get(Device, device_id)
    if d is None or (d.user_id != user.id and not user.can("admin")):
        raise HTTPException(404, "aparelho não encontrado")
    audit(db, user, "hub.device_remove", d, name=d.name, person=d.user.username if d.user else "")
    db.delete(d)
    db.commit()
    hub.changed()


# ---------------------------------------------------------------- first visit of a device


@router.get("/hello")
def hello(hub: Hub = Depends(get_hub)):
    """What a device keeps about its hub, asked on every connection."""
    c = hub.config
    return {"name": c.name, "outside": c.outside}


@router.get("/join")
def who_is_it(ticket: str, db: Session = Depends(get_db), hub: Hub = Depends(get_hub)):
    i = hub.ticket(ticket)
    if i is None:
        raise HTTPException(410, "este convite já foi usado ou venceu; peça outro código")
    host = db.get(User, i.user_id)
    lab = db.get(Lab, i.lab_id) if i.lab_id else None
    return {"kind": i.kind, "hub": hub.config.name, "lab": lab.name if lab else "", "by": host.display_name if host else ""}


class JoinIn(BaseModel):
    ticket: str
    person: UserCreate | None = None


@router.post("/join", response_model=UserOut)
def join(data: JoinIn, request: Request, response: Response, db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
         hub: Hub = Depends(get_hub)):
    """The ticket becomes a login: of the person who asked for the code, or of the account created now."""
    i = hub.ticket(data.ticket)
    if i is None:
        raise HTTPException(410, "este convite já foi usado ou venceu; peça outro código")
    if i.kind == "person":
        if data.person is None:
            raise HTTPException(422, "faltam os dados da conta")
        user = _create_user(db, data.person.model_copy(update={"role": "member"}))
        if i.lab_id and db.get(Lab, i.lab_id):
            db.add(LabMembership(lab_id=i.lab_id, user_id=user.id, role="member"))
        audit(db, user, "user.join", user, invited_by=i.user_id)
    else:
        user = db.get(User, i.user_id)
        if user is None or not user.active:
            raise HTTPException(403, "esta conta está desativada")
    if hub.spend(data.ticket) is None:  # two clicks at once
        raise HTTPException(410, "este convite já foi usado")
    if d := db.get(Device, i.device_id):
        d.user_id = user.id
    token = create_session(db, user, settings.session_days, request.headers.get("user-agent", ""))
    audit(db, user, "user.login", user, device=i.device_id)
    db.commit()
    hub.changed()
    _set_cookie(response, token, settings)
    return user


# ---------------------------------------------------------------- the app


def from_app(x_quanta_app: str = Header(""), hub: Hub = Depends(get_hub)) -> Hub:
    if not hub.app_key or not hmac.compare_digest(x_quanta_app.encode(), hub.app_key.encode()):
        raise HTTPException(404, "not found")
    return hub


class SyncIn(BaseModel):
    version: int = 0
    id: str = ""
    port: int | None = None
    reachable: bool = False
    connected: list[str] = []
    error: str = ""


def _allowed(sm, connected: list[str]) -> list[str]:
    now = utcnow()
    with sm() as db:
        if connected:
            for d in db.scalars(select(Device).where(Device.key.in_(connected), or_(Device.last_seen.is_(None), Device.last_seen < now - timedelta(minutes=1)))):
                d.last_seen = now
            db.commit()
        # without an account yet: only while the invitation lasts
        q = select(Device.key).outerjoin(User, User.id == Device.user_id).where(
            or_(User.active.is_(True), Device.user_id.is_(None) & (Device.created_at > now - timedelta(seconds=service.TICKET_LIFE))))
        return list(db.scalars(q))


@app_router.post("/sync")
async def sync(data: SyncIn, request: Request, hub: Hub = Depends(from_app)):
    """The app says how the connections are and waits here for what to do next (it asks again right after)."""
    hub.status, hub.heard = data.model_dump(), time.monotonic()
    until = time.monotonic() + 10
    while data.version == hub.version and time.monotonic() < until and not await request.is_disconnected():
        await asyncio.sleep(0.25)
    hub.heard = time.monotonic()
    version, c = hub.version, hub.config
    devices = await asyncio.to_thread(_allowed, request.app.state.sessionmaker, data.connected)
    return {"version": version, "on": c.on, "outside": c.outside, "name": c.name, "devices": devices}


class PairIn(BaseModel):
    device: str = Field(min_length=64, max_length=64)
    hub: str = Field(min_length=64, max_length=64)
    proof: str = Field(max_length=64)
    name: str = Field("", max_length=200)


@app_router.post("/pair")
def pair(data: PairIn, db: Session = Depends(get_db), hub: Hub = Depends(from_app)):
    used = hub.use_code(data.proof, data.device, data.hub) if hub.config.on else None
    if used is None:
        time.sleep(1)  # guessing has to be slow
        raise HTTPException(403, "código errado ou vencido")
    code, invite = used
    d = db.scalar(select(Device).where(Device.key == data.device))
    if d is None:
        d = Device(key=data.device)
        db.add(d)
    d.name, d.created_at = data.name.strip()[:100] or "Aparelho", utcnow()
    d.user_id = invite.user_id if invite.kind == "me" else None
    db.commit()
    invite.device_id = d.id
    hub.changed()
    c = hub.config
    return {"proof": service.proof(code, "hub", data.hub, data.device), "ticket": hub.new_ticket(invite), "name": c.name, "outside": c.outside}

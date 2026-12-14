"""Federation endpoints.

`router`      — used by people on this server (admins pair servers; members browse and
                book partner equipment).
`peer_router` — called by partner servers; every request is signed (see signing.py),
                except the one-time handshake, which is authorized by the invite token.
"""

import base64
import binascii
import hashlib
import json
import secrets
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings, require, send_notifications_later
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..equipment.api import freed
from ..equipment.models import Booking, Equipment
from ..equipment import rules
from .models import Peer, PeerInvite, RemoteBooking
from .service import (
    PeerError,
    authenticate_peer,
    call_peer,
    http_client,
    instance,
    normalize_url,
)

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
peer_router = APIRouter(prefix="/api/fed")

INVITE_DAYS = 7
INVITE_PREFIX = "quanta-invite:"


# ---------------------------------------------------------------- helpers


async def peer_auth(request: Request, db: Session = Depends(get_db)) -> Peer:
    return await authenticate_peer(request, db)


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def encode_invite(url: str, token: str, name: str) -> str:
    raw = json.dumps({"u": url, "t": token, "n": name}, separators=(",", ":")).encode()
    return INVITE_PREFIX + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_invite(code: str) -> dict:
    code = code.strip()
    if not code.startswith(INVITE_PREFIX):
        raise HTTPException(422, "this is not a Quanta invite code")
    data = code[len(INVITE_PREFIX):]
    try:
        out = json.loads(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)))
        return {"url": normalize_url(out["u"]), "token": str(out["t"]), "name": str(out.get("n", ""))}
    except (ValueError, KeyError, TypeError, binascii.Error):
        raise HTTPException(422, "invite code is damaged; copy it again") from None


def _peer_or_404(db: Session, peer_id: int) -> Peer:
    peer = db.get(Peer, peer_id)
    if peer is None:
        raise HTTPException(404, "partner not found")
    return peer


def _call(request: Request, db: Session, settings: Settings, peer: Peer, method: str, path: str, **kw):
    """Call a partner and turn its errors into HTTP errors for our user."""
    with http_client(request) as client:
        try:
            out = call_peer(client, peer, instance(db, settings), method, path, **kw)
        except PeerError as e:
            peer.last_error = str(e)[:500]
            db.commit()
            code = e.status if e.status in (404, 409, 422) else 502
            raise HTTPException(code, str(e)) from None
    peer.last_seen_at, peer.last_error = utcnow(), ""
    return out


# ---------------------------------------------------------------- schemas


class InstanceOut(BaseModel):
    instance_id: str
    name: str
    public_url: str


class InstanceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class InviteIn(BaseModel):
    note: str = Field("", max_length=200)


class InviteOut(BaseModel):
    id: int
    note: str
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None
    code: str | None = None  # only right after creation


class ConnectIn(BaseModel):
    code: str = Field(min_length=10, max_length=4000)


class PeerOut(BaseModel):
    id: int
    name: str
    url: str
    status: str
    created_at: datetime
    last_seen_at: datetime | None
    last_error: str


class PeerStatusIn(BaseModel):
    status: Literal["active", "suspended"]


class HandshakeIn(BaseModel):
    token: str = Field(max_length=200)
    instance_id: str = Field(min_length=8, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    url: str = Field(max_length=500)


class Requester(BaseModel):
    username: str = Field(max_length=64)
    name: str = Field(max_length=200)
    email: str = Field("", max_length=254)


class FedBookingIn(BaseModel):
    equipment_id: int
    start: datetime
    end: datetime
    purpose: str = Field("", max_length=2000)
    ref: int  # RemoteBooking id on the requesting server
    requester: Requester


class RemoteBookingIn(BaseModel):
    equipment_id: int
    start: datetime
    end: datetime
    purpose: str = Field("", max_length=2000)


class NoteIn(BaseModel):
    note: str = Field("", max_length=500)


class BookingUpdateIn(BaseModel):
    booking_id: int
    ref: int
    status: Literal["pending", "approved", "rejected", "cancelled"]
    note: str = ""
    by: str = ""


class RemoteBookingOut(BaseModel):
    id: int
    peer_id: int
    peer_name: str
    remote_id: int | None
    equipment_remote_id: int
    equipment_name: str
    lab_code: str
    start: datetime
    end: datetime
    purpose: str
    status: str
    decided_by_name: str
    decision_note: str
    can_cancel: bool


def _peer_out(p: Peer) -> PeerOut:
    return PeerOut(
        id=p.id, name=p.name, url=p.url, status=p.status, created_at=p.created_at,
        last_seen_at=p.last_seen_at, last_error=p.last_error,
    )


def _rb_out(rb: RemoteBooking) -> RemoteBookingOut:
    return RemoteBookingOut(
        id=rb.id, peer_id=rb.peer_id, peer_name=rb.peer.name, remote_id=rb.remote_id,
        equipment_remote_id=rb.equipment_remote_id, equipment_name=rb.equipment_name,
        lab_code=rb.lab_code, start=rb.start, end=rb.end, purpose=rb.purpose, status=rb.status,
        decided_by_name=rb.decided_by_name, decision_note=rb.decision_note,
        can_cancel=rb.status in ("pending", "approved") and rb.end > utcnow(),
    )


# ================================================================ local: admin pairing


@router.get("/federation/instance", response_model=InstanceOut)
def get_instance(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    me = instance(db, settings)
    return InstanceOut(instance_id=me.instance_id, name=me.name, public_url=settings.public_url)


@router.put("/federation/instance", response_model=InstanceOut)
def rename_instance(
    data: InstanceIn,
    user: User = Depends(require("admin")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    me = instance(db, settings)
    me.name = data.name
    audit(db, user, "federation.rename", me, name=data.name)
    db.commit()
    return InstanceOut(instance_id=me.instance_id, name=me.name, public_url=settings.public_url)


@router.get("/federation/invites", response_model=list[InviteOut])
def list_invites(_: User = Depends(require("admin")), db: Session = Depends(get_db)):
    rows = db.scalars(select(PeerInvite).order_by(PeerInvite.id.desc()).limit(50))
    return [InviteOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/federation/invites", response_model=InviteOut, status_code=201)
def create_invite(
    data: InviteIn,
    user: User = Depends(require("admin")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    token = secrets.token_urlsafe(32)
    inv = PeerInvite(
        token_hash=_sha(token), note=data.note, created_by_id=user.id,
        expires_at=utcnow() + timedelta(days=INVITE_DAYS),
    )
    db.add(inv)
    db.flush()
    audit(db, user, "federation.invite", inv, note=data.note)
    db.commit()
    me = instance(db, settings)
    out = InviteOut.model_validate(inv, from_attributes=True)
    out.code = encode_invite(settings.public_url, token, me.name)
    return out


@router.delete("/federation/invites/{invite_id}", status_code=204)
def revoke_invite(invite_id: int, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    inv = db.get(PeerInvite, invite_id)
    if inv and inv.used_at is None:
        inv.expires_at = utcnow()
        audit(db, user, "federation.invite_revoke", inv)
        db.commit()


@router.post("/federation/connect", response_model=PeerOut, status_code=201)
def connect(
    data: ConnectIn,
    request: Request,
    user: User = Depends(require("admin")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Use an invite code from another server's admin to pair the two servers."""
    invite = decode_invite(data.code)
    me = instance(db, settings)
    if invite["url"].rstrip("/") == settings.public_url.rstrip("/"):
        raise HTTPException(422, "this invite was created on this same server")
    payload = {"token": invite["token"], "instance_id": me.instance_id, "name": me.name, "url": settings.public_url}
    with http_client(request) as client:
        try:
            r = client.post(invite["url"] + "/api/fed/handshake", json=payload)
        except Exception as e:
            raise HTTPException(502, f"partner unreachable at {invite['url']}: {e.__class__.__name__}") from None
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text[:200]
        raise HTTPException(409 if r.status_code == 409 else 502, f"partner refused: {detail}")
    answer = r.json()
    existing = db.scalar(select(Peer).where(Peer.instance_id == answer["instance_id"]))
    if existing:
        existing.secret, existing.url, existing.name, existing.status = (
            answer["secret"], invite["url"], answer["name"], "active",
        )
        peer = existing
    else:
        peer = Peer(instance_id=answer["instance_id"], name=answer["name"], url=invite["url"], secret=answer["secret"])
        db.add(peer)
    peer.last_seen_at = utcnow()
    db.flush()
    audit(db, user, "federation.connect", peer, url=peer.url)
    db.commit()
    return _peer_out(peer)


@router.get("/peers", response_model=list[PeerOut])
def list_peers(db: Session = Depends(get_db)):
    return [_peer_out(p) for p in db.scalars(select(Peer).order_by(Peer.name))]


@router.patch("/peers/{peer_id}", response_model=PeerOut)
def set_peer_status(
    peer_id: int, data: PeerStatusIn, user: User = Depends(require("admin")), db: Session = Depends(get_db)
):
    peer = _peer_or_404(db, peer_id)
    peer.status = data.status
    audit(db, user, "federation.peer_status", peer, status=data.status)
    db.commit()
    return _peer_out(peer)


# ================================================================ local: partner equipment


@router.get("/peers/{peer_id}/equipment")
def peer_equipment(
    peer_id: int, request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    peer = _peer_or_404(db, peer_id)
    items = _call(request, db, settings, peer, "GET", "/api/fed/equipment")
    db.commit()
    return [{**e, "peer_id": peer.id, "peer_name": peer.name} for e in items]


@router.get("/peers/{peer_id}/equipment/{eq_id}")
def peer_equipment_detail(
    peer_id: int, eq_id: int, request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    peer = _peer_or_404(db, peer_id)
    e = _call(request, db, settings, peer, "GET", f"/api/fed/equipment/{eq_id}")
    db.commit()
    return {**e, "peer_id": peer.id, "peer_name": peer.name}


@router.get("/peers/{peer_id}/equipment/{eq_id}/busy")
def peer_busy(
    peer_id: int,
    eq_id: int,
    start: datetime,
    end: datetime,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Busy slots of partner equipment. Our own users' slots get their names back."""
    peer = _peer_or_404(db, peer_id)
    slots = _call(request, db, settings, peer, "GET", f"/api/fed/equipment/{eq_id}/busy",
                  params={"start": start.isoformat(), "end": end.isoformat()})
    db.commit()
    refs = [s["ref"] for s in slots if s.get("ref")]
    ours = {rb.id: rb for rb in db.scalars(select(RemoteBooking).where(RemoteBooking.id.in_(refs)))} if refs else {}
    out = []
    for s in slots:
        rb = ours.get(s.get("ref"))
        out.append({
            "start": s["start"], "end": s["end"], "status": s["status"],
            "user_name": rb.user.display_name if rb else None,
            "remote_booking_id": rb.id if rb else None,
            "mine": bool(rb and rb.user_id == user.id),
        })
    return out


@router.post("/peers/{peer_id}/bookings", response_model=RemoteBookingOut, status_code=201)
def book_peer_equipment(
    peer_id: int,
    data: RemoteBookingIn,
    request: Request,
    user: User = Depends(require("member")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    peer = _peer_or_404(db, peer_id)
    if data.start.tzinfo is None or data.end.tzinfo is None:
        raise HTTPException(422, "start and end must include a time zone")
    rb = RemoteBooking(
        peer_id=peer.id, user_id=user.id, equipment_remote_id=data.equipment_id, equipment_name="",
        lab_code="", start=data.start, end=data.end, purpose=data.purpose, status="pending",
    )
    db.add(rb)
    db.flush()
    payload = {
        **data.model_dump(mode="json"), "ref": rb.id,
        "requester": {"username": user.username, "name": user.display_name, "email": user.email},
    }
    try:
        answer = _call(request, db, settings, peer, "POST", "/api/fed/bookings", payload=payload)
    except HTTPException:
        db.rollback()
        raise
    rb.remote_id = answer["id"]
    rb.equipment_name, rb.lab_code, rb.status = answer["equipment_name"], answer["lab_code"], answer["status"]
    audit(db, user, "federation.book", rb, peer_id=peer.id, remote_id=rb.remote_id)
    db.commit()
    db.refresh(rb)
    return _rb_out(rb)


@router.get("/remote-bookings", response_model=list[RemoteBookingOut])
def my_remote_bookings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(RemoteBooking)
        .where(RemoteBooking.user_id == user.id, RemoteBooking.remote_id.is_not(None))
        .order_by(RemoteBooking.start.desc())
    )
    return [_rb_out(r) for r in rows]


@router.get("/remote-bookings/{rb_id}", response_model=RemoteBookingOut)
def get_remote_booking(rb_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rb = db.get(RemoteBooking, rb_id)
    if rb is None or (rb.user_id != user.id and not user.can("admin")):
        raise HTTPException(404, "booking not found")
    return _rb_out(rb)


@router.post("/remote-bookings/{rb_id}/cancel", response_model=RemoteBookingOut)
def cancel_remote_booking(
    rb_id: int,
    data: NoteIn,
    request: Request,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    rb = db.get(RemoteBooking, rb_id)
    if rb is None or rb.user_id != user.id:
        raise HTTPException(404, "booking not found")
    if not _rb_out(rb).can_cancel:
        raise HTTPException(409, f"booking is {rb.status}")
    _call(request, db, settings, rb.peer, "POST", f"/api/fed/bookings/{rb.remote_id}/cancel",
          payload={"note": data.note})
    rb.status, rb.decision_note, rb.updated_at = "cancelled", data.note, utcnow()
    audit(db, user, "federation.cancel", rb)
    db.commit()
    return _rb_out(rb)


# ================================================================ server-to-server


@peer_router.post("/handshake")
def handshake(data: HandshakeIn, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """A server that received our invite code pairs with us. Token is single-use."""
    inv = db.scalar(select(PeerInvite).where(PeerInvite.token_hash == _sha(data.token)))
    if inv is None or inv.used_at is not None or inv.expires_at < utcnow():
        raise HTTPException(403, "invite code is invalid, expired or already used")
    me = instance(db, settings)
    if data.instance_id == me.instance_id:
        raise HTTPException(422, "a server cannot pair with itself")
    try:
        url = normalize_url(data.url)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    secret = secrets.token_hex(32)
    peer = db.scalar(select(Peer).where(Peer.instance_id == data.instance_id))
    if peer is None:
        peer = Peer(instance_id=data.instance_id, name=data.name, url=url, secret=secret)
        db.add(peer)
    else:  # re-pairing (e.g. the other side lost its data): rotate the secret
        peer.name, peer.url, peer.secret, peer.status = data.name, url, secret, "active"
    peer.last_seen_at = utcnow()
    db.flush()
    inv.used_at, inv.used_by_peer_id = utcnow(), peer.id
    audit(db, None, "federation.paired", peer, url=url, invite_id=inv.id)
    db.commit()
    return {"instance_id": me.instance_id, "name": me.name, "secret": secret}


def _shared_or_404(db: Session, eq_id: int) -> Equipment:
    eq = db.get(Equipment, eq_id)
    if eq is None or not eq.shared_with_partners:
        raise HTTPException(404, "equipment not found")
    return eq


def _public_eq(eq: Equipment) -> dict:
    return {
        "id": eq.id, "name": eq.name, "category": eq.category, "manufacturer": eq.manufacturer,
        "model": eq.model, "location": eq.location, "description": eq.description,
        "lab_code": eq.lab.code, "lab_name": eq.lab.name, "status": eq.status,
        "status_note": eq.status_note, "requires_training": eq.requires_training,
        "max_booking_hours": eq.max_booking_hours, "min_notice_hours": eq.min_notice_hours,
    }


@peer_router.get("/equipment")
def fed_list_equipment(peer: Peer = Depends(peer_auth), db: Session = Depends(get_db)):
    rows = db.scalars(select(Equipment).where(Equipment.shared_with_partners.is_(True)).order_by(Equipment.name))
    return [_public_eq(e) for e in rows]


@peer_router.get("/equipment/{eq_id}")
def fed_equipment(eq_id: int, peer: Peer = Depends(peer_auth), db: Session = Depends(get_db)):
    return _public_eq(_shared_or_404(db, eq_id))


@peer_router.get("/equipment/{eq_id}/busy")
def fed_busy(
    eq_id: int, start: datetime, end: datetime, peer: Peer = Depends(peer_auth), db: Session = Depends(get_db)
):
    """Busy slots only — no names or purposes, except a `ref` for the asking peer's own bookings."""
    eq = _shared_or_404(db, eq_id)
    if end - start > timedelta(days=62):
        raise HTTPException(422, "range too large")
    rows = db.scalars(
        select(Booking).where(
            Booking.equipment_id == eq.id, Booking.status.in_(("pending", "approved")),
            Booking.start < end, Booking.end > start,
        ).order_by(Booking.start)
    )
    return [
        {"start": b.start, "end": b.end, "status": b.status,
         "ref": b.origin_ref if b.origin_peer_id == peer.id else None}
        for b in rows
    ]


def _shadow_user(db: Session, peer: Peer, who: Requester) -> User:
    username = f"{who.username}@p{peer.id}"[:64]
    user = db.scalar(select(User).where(User.username == username))
    label = f"{who.name or who.username} ({peer.name})"[:200]
    if user is None:
        user = User(
            username=username, full_name=label, email=who.email, password_hash="!",
            role="guest", peer_id=peer.id, remote_username=who.username,
        )
        db.add(user)
        db.flush()
    else:
        user.full_name, user.email = label, who.email
    return user


@peer_router.post("/bookings", status_code=201)
def fed_create_booking(
    data: FedBookingIn,
    peer: Peer = Depends(peer_auth),
    _notify=Depends(send_notifications_later),
    db: Session = Depends(get_db),
):
    """A person on a partner server asks for our equipment. Always needs a technician's OK."""
    eq = _shared_or_404(db, data.equipment_id)
    requester = _shadow_user(db, peer, data.requester)
    rules.validate_new_booking(db, eq, data.start, data.end, staff=False)
    b = Booking(
        equipment=eq, user=requester, start=data.start, end=data.end, purpose=data.purpose,
        status="pending", origin_peer_id=peer.id, origin_ref=data.ref,
    )
    db.add(b)
    db.flush()
    notify(db, rules.approvers(eq), "booking.requested", f"/bookings/{b.id}",
           **rules.notification_params(b, trained=False, partner=peer.name))
    audit(db, requester, "booking.create", b, equipment_id=eq.id, peer_id=peer.id)
    db.commit()
    return {"id": b.id, "status": b.status, "equipment_name": eq.name, "lab_code": eq.lab.code}


@peer_router.post("/bookings/{booking_id}/cancel")
def fed_cancel_booking(
    booking_id: int,
    data: NoteIn,
    peer: Peer = Depends(peer_auth),
    _notify=Depends(send_notifications_later),
    db: Session = Depends(get_db),
):
    b = db.get(Booking, booking_id)
    if b is None or b.origin_peer_id != peer.id:
        raise HTTPException(404, "booking not found")
    if b.status not in ("pending", "approved"):
        raise HTTPException(409, f"booking is {b.status}")
    was = b.status
    b.status, b.decision_note = "cancelled", data.note
    b.sequence += 1
    if was == "approved":
        notify(db, rules.approvers(b.equipment), "booking.cancelled", f"/bookings/{b.id}",
               **rules.notification_params(b, by=b.user.display_name, note=data.note))
    freed(db, [b], b.user)
    audit(db, b.user, "booking.cancel", b, was=was, peer_id=peer.id)
    db.commit()
    return {"id": b.id, "status": b.status}


@peer_router.post("/booking-updates")
def fed_booking_update(
    data: BookingUpdateIn,
    peer: Peer = Depends(peer_auth),
    _notify=Depends(send_notifications_later),
    db: Session = Depends(get_db),
):
    """The partner decided on a booking one of our users requested."""
    rb = db.get(RemoteBooking, data.ref)
    if rb is None or rb.peer_id != peer.id or rb.remote_id != data.booking_id:
        raise HTTPException(404, "booking not found")
    changed = rb.status != data.status
    rb.status, rb.decision_note, rb.decided_by_name, rb.updated_at = data.status, data.note, data.by, utcnow()
    if changed and data.status in ("approved", "rejected", "cancelled"):
        notify(db, [rb.user], f"booking.{data.status}", f"/bookings/remote/{rb.id}",
               equipment=rb.equipment_name, lab=f"{rb.lab_code} · {peer.name}", user=rb.user.display_name,
               start=rb.start, end=rb.end, purpose=rb.purpose, by=data.by, note=data.note)
    db.commit()
    return {"ok": True}


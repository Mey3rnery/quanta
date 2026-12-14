"""Talking to partner servers: identity, signed HTTP calls, inbound auth, outbox delivery."""

import json
import logging
import threading
import uuid
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from fastapi import BackgroundTasks, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from ..config import Settings
from ..db import utcnow
from . import signing
from .models import Instance, OutboxMessage, Peer, UsedNonce

log = logging.getLogger("uvicorn.error")
TIMEOUT = httpx.Timeout(15.0, connect=5.0)
_outbox_lock = threading.Lock()


class PeerError(Exception):
    """The partner could not be reached or refused the request."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- identity


def instance(db: Session, settings: Settings) -> Instance:
    row = db.scalar(select(Instance))
    if row is None:
        host = urlsplit(settings.public_url).hostname or "quanta"
        row = Instance(instance_id=uuid.uuid4().hex, name=f"Quanta {host}")
        db.add(row)
        db.commit()
    return row


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("partner address must start with http:// or https://")
    return f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}"


# ---------------------------------------------------------------- outgoing calls


def signed_part(raw_path_and_query: str) -> str:
    """The signed string starts at /api/ so a reverse-proxy prefix doesn't break it."""
    i = raw_path_and_query.find("/api/")
    return raw_path_and_query[i:] if i >= 0 else raw_path_and_query


def http_client(request_or_state) -> httpx.Client:
    """httpx client; tests inject a transport that routes to in-process apps."""
    state = getattr(request_or_state, "app", request_or_state)
    state = getattr(state, "state", state)
    transport = getattr(state, "federation_transport", None)
    return httpx.Client(timeout=TIMEOUT, transport=transport, follow_redirects=False)


def call_peer(
    client: httpx.Client,
    peer: Peer,
    me: Instance,
    method: str,
    path: str,
    payload: dict | None = None,
    params: dict | None = None,
) -> dict | list:
    if peer.status != "active":
        raise PeerError("partner is suspended")
    body = json.dumps(payload, default=str).encode() if payload is not None else b""
    req = client.build_request(
        method, peer.url + path, params=params, content=body or None,
        headers={"Content-Type": "application/json"} if body else {},
    )
    signed_path = signed_part(req.url.raw_path.decode())
    req.headers.update(signing.sign(peer.secret, method, signed_path, body, me.instance_id))
    try:
        r = client.send(req)
    except httpx.HTTPError as e:
        raise PeerError(f"partner unreachable: {e.__class__.__name__}") from e
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text[:200]
        raise PeerError(str(detail), r.status_code)
    return r.json() if r.content else {}


# ---------------------------------------------------------------- incoming calls


async def authenticate_peer(request: Request, db: Session) -> Peer:
    """Verify a signed request from a partner server. Returns the peer."""
    peer = db.scalar(
        select(Peer).where(Peer.instance_id == request.headers.get(signing.H_PEER, ""))
    )
    if peer is None or peer.status != "active":
        raise HTTPException(401, "unknown or suspended partner")
    body = await request.body()
    raw = request.scope.get("raw_path") or request.url.path.encode()
    query = request.scope.get("query_string", b"")
    path = signed_part(raw.decode() + (f"?{query.decode()}" if query else ""))
    if error := signing.check(peer.secret, request.method, path, body, request.headers):
        raise HTTPException(401, error)
    nonce = request.headers[signing.H_NONCE]
    if db.scalar(select(UsedNonce).where(UsedNonce.peer_id == peer.id, UsedNonce.nonce == nonce)):
        raise HTTPException(401, "replayed request")
    db.add(UsedNonce(peer_id=peer.id, nonce=nonce))
    db.execute(delete(UsedNonce).where(UsedNonce.at < utcnow() - timedelta(seconds=2 * signing.MAX_SKEW)))
    peer.last_seen_at = utcnow()
    db.commit()
    return peer


# ---------------------------------------------------------------- outbox


def enqueue(db: Session, peer_id: int, path: str, payload: dict) -> None:
    db.add(OutboxMessage(peer_id=peer_id, path=path, payload=payload))


def deliver_outbox(factory: sessionmaker[Session], settings: Settings, state) -> int:
    """Send pending messages to partners; back off exponentially on failure."""
    with _outbox_lock:
        sent = 0
        with factory() as db, http_client(state) as client:
            me = instance(db, settings)
            due = db.scalars(
                select(OutboxMessage)
                .where(OutboxMessage.delivered_at.is_(None), OutboxMessage.next_attempt_at <= utcnow())
                .order_by(OutboxMessage.id)
                .limit(100)
            ).all()
            for msg in due:
                peer = db.get(Peer, msg.peer_id)
                msg.attempts += 1
                try:
                    call_peer(client, peer, me, "POST", msg.path, msg.payload)
                    msg.delivered_at = utcnow()
                    msg.last_error = ""
                    sent += 1
                except PeerError as e:
                    msg.last_error = str(e)[:500]
                    if e.status is not None and 400 <= e.status < 500 and e.status not in (401, 408, 429):
                        msg.delivered_at = utcnow()  # permanent refusal; don't retry forever
                    else:
                        delay = min(60 * 2 ** min(msg.attempts, 8), 6 * 3600)
                        msg.next_attempt_at = utcnow() + timedelta(seconds=delay)
                    if peer:
                        peer.last_error = msg.last_error
                db.commit()
        return sent


def start_outbox_worker(app) -> threading.Event:
    """Background thread retrying undelivered messages (partners may be offline)."""
    stop = threading.Event()

    def loop():
        while not stop.wait(30):
            try:
                deliver_outbox(app.state.sessionmaker, app.state.settings, app.state)
            except Exception as e:  # keep the worker alive
                log.warning("federation outbox: %s", e)

    threading.Thread(target=loop, name="quanta-outbox", daemon=True).start()
    return stop


def send_federation_later(request: Request, background: BackgroundTasks) -> None:
    """Deliver queued partner messages right after the response (the worker retries)."""
    app = request.app
    background.add_task(deliver_outbox, app.state.sessionmaker, app.state.settings, app.state)


def booking_changed(db: Session, b, by) -> None:
    """Called when a booking that came from a partner is decided or cancelled here."""
    if b.origin_peer_id and b.origin_ref:
        enqueue(db, b.origin_peer_id, "/api/fed/booking-updates", {
            "booking_id": b.id, "ref": b.origin_ref, "status": b.status,
            "note": b.decision_note, "by": by.display_name,
        })

"""Electronic signatures on notebook entries: the author signs a revision, then may ask a colleague to witness
(co-sign) it. Signing asks for the password again (and the 2FA code when the person uses it). Each signature is
hashed together with the revision hash, so it is bound to that exact content; with QUANTA_TSA_URL set, the
signature hash also gets an RFC 3161 trusted timestamp (notebook/timestamp.py)."""

import hashlib
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core import twofactor
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..core.notify import notify
from ..core.security import verify_password
from ..db import utcnow
from . import timestamp
from .integrity import timestamp as iso
from .access import get_entry, level
from .models import Entry, Revision, Signature

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


def signature_hash(s: Signature) -> str:
    fields = {"entry_id": s.entry_id, "revision": s.revision_number, "revision_hash": s.revision_hash, "role": s.role,
              "username": s.username, "meaning": s.meaning, "signed_at": iso(s.signed_at)}
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def verify_signatures(entry: Entry) -> list[str]:
    """Problems with the entry's signatures (empty = all fine). Used by the integrity check."""
    from sqlalchemy.orm import object_session

    db = object_session(entry)
    revs = {r.number: r for r in entry.revisions}
    problems = []
    for s in db.scalars(select(Signature).where(Signature.entry_id == entry.id, Signature.status == "signed")):
        who = f"assinatura de {s.username} (rev {s.revision_number})"
        rev = revs.get(s.revision_number)
        if rev is None or rev.hash != s.revision_hash:
            problems.append(f"{who}: não corresponde mais à revisão assinada")
        if s.sig_hash != signature_hash(s):
            problems.append(f"{who}: dados da assinatura foram alterados")
        if s.tsa_token:
            try:
                stamped, _ = timestamp.info(s.tsa_token)
            except Exception:  # noqa: BLE001
                stamped = ""
            if stamped != s.sig_hash:
                problems.append(f"{who}: o carimbo de tempo não confere")
    return problems


def _out(s: Signature) -> dict:
    return {"id": s.id, "entry_id": s.entry_id, "revision": s.revision_number, "revision_hash": s.revision_hash,
            "role": s.role, "status": s.status, "user_id": s.user_id, "username": s.username,
            "name": s.full_name or s.username, "meaning": s.meaning, "note": s.note, "created_at": s.created_at,
            "signed_at": s.signed_at, "sig_hash": s.sig_hash, "timestamped": s.tsa_token is not None,
            "tsa_time": s.tsa_time, "tsa_url": s.tsa_url}


class SignIn(BaseModel):
    password: str
    code: str = Field("", max_length=40)
    meaning: str = Field("", max_length=200)


def _reauth(settings: Settings, user: User, data: SignIn) -> None:
    if not verify_password(user, data.password):
        raise HTTPException(403, "senha errada")
    if user.totp_enabled and not twofactor.check_second_factor(settings, user, data.code):
        raise HTTPException(403, "código de verificação inválido")


def _seal(db: Session, settings: Settings, s: Signature) -> str | None:
    """Fill in time and hash; ask the time-stamping authority when there is one. Returns a warning, if any."""
    s.status, s.signed_at = "signed", utcnow()
    s.sig_hash = signature_hash(s)
    if not settings.tsa_url:
        return None
    s.tsa_url = settings.tsa_url
    try:
        s.tsa_token, s.tsa_time = timestamp.request(settings.tsa_url, s.sig_hash)
    except timestamp.TimestampError as e:
        log.warning("timestamp failed: %s", e)
        return f"assinado, mas sem carimbo de tempo: {e}"
    return None


@router.get("/entries/{entry_id}/signatures")
def list_signatures(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_entry(db, user, entry_id)
    rows = db.scalars(select(Signature).where(Signature.entry_id == entry_id).order_by(Signature.id))
    return [_out(s) for s in rows]


@router.post("/entries/{entry_id}/sign", status_code=201)
def sign_entry(entry_id: int, data: SignIn, user: User = Depends(current_user), db: Session = Depends(get_db),
               settings: Settings = Depends(get_settings)):
    """The author signs the current revision."""
    e = get_entry(db, user, entry_id)
    if e.created_by_id != user.id:
        raise HTTPException(403, "só quem escreveu a entrada a assina como autor (outros podem ser testemunhas)")
    _reauth(settings, user, data)
    head = e.head
    if db.scalar(select(Signature).where(Signature.entry_id == e.id, Signature.revision_number == head.number,
                                         Signature.role == "author", Signature.status == "signed")):
        raise HTTPException(409, "esta revisão já está assinada")
    s = Signature(entry_id=e.id, revision_number=head.number, revision_hash=head.hash, role="author",
                  user_id=user.id, username=user.username, full_name=user.full_name,
                  meaning=data.meaning.strip() or "Autor: confirmo que o registro é verdadeiro e completo")
    db.add(s)
    warning = _seal(db, settings, s)
    db.flush()
    audit(db, user, "entry.sign", e, revision=head.number)
    db.commit()
    return {**_out(s), "warning": warning}


class WitnessIn(BaseModel):
    user_id: int


@router.post("/entries/{entry_id}/witnesses", status_code=201)
def request_witness(entry_id: int, data: WitnessIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The author asks a colleague to read and co-sign the revision they signed."""
    e = get_entry(db, user, entry_id)
    if e.created_by_id != user.id:
        raise HTTPException(403, "só o autor pede testemunha")
    head = e.head
    signed = db.scalar(select(Signature).where(Signature.entry_id == e.id, Signature.revision_number == head.number,
                                              Signature.role == "author", Signature.status == "signed"))
    if signed is None:
        raise HTTPException(409, "assine a revisão atual antes de pedir testemunha")
    w = db.get(User, data.user_id)
    if w is None or not w.active or w.is_remote or not w.can("member"):
        raise HTTPException(422, "escolha um membro ativo deste servidor")
    if w.id == user.id:
        raise HTTPException(422, "a testemunha precisa ser outra pessoa")
    if db.scalar(select(Signature).where(Signature.entry_id == e.id, Signature.revision_number == head.number,
                                         Signature.user_id == w.id, Signature.status.in_(("pending", "signed")))):
        raise HTTPException(409, "essa pessoa já foi chamada para esta revisão")
    s = Signature(entry_id=e.id, revision_number=head.number, revision_hash=head.hash, role="witness", status="pending",
                  user_id=w.id, username=w.username, full_name=w.full_name, requested_by_id=user.id)
    db.add(s)
    db.flush()
    notify(db, [w], "entry.witness_requested", f"/notebook/entries/{e.id}", title=head.title, by=user.display_name)
    audit(db, user, "entry.witness_request", e, witness=w.username)
    db.commit()
    return _out(s)


def _pending_for(db: Session, sid: int, user: User) -> Signature:
    s = db.get(Signature, sid)
    if s is None or s.user_id != user.id or s.role != "witness":
        raise HTTPException(404, "pedido de assinatura não encontrado")
    if s.status != "pending":
        raise HTTPException(409, "este pedido já foi respondido")
    return s


@router.post("/signatures/{sid}/sign")
def witness_sign(sid: int, data: SignIn, user: User = Depends(current_user), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings)):
    s = _pending_for(db, sid, user)
    _reauth(settings, user, data)
    s.username, s.full_name = user.username, user.full_name
    s.meaning = data.meaning.strip() or "Testemunha: li e entendi o registro"
    warning = _seal(db, settings, s)
    e = db.get(Entry, s.entry_id)
    if s.requested_by_id:
        notify(db, [db.get(User, s.requested_by_id)], "entry.witnessed", f"/notebook/entries/{e.id}",
               title=e.head.title, by=user.display_name)
    audit(db, user, "entry.witness_sign", e, revision=s.revision_number)
    db.commit()
    return {**_out(s), "warning": warning}


class DeclineIn(BaseModel):
    note: str = Field("", max_length=500)


@router.post("/signatures/{sid}/decline")
def witness_decline(sid: int, data: DeclineIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _pending_for(db, sid, user)
    s.status, s.note = "declined", data.note.strip()
    e = db.get(Entry, s.entry_id)
    if s.requested_by_id:
        notify(db, [db.get(User, s.requested_by_id)], "entry.witness_declined", f"/notebook/entries/{e.id}",
               title=e.head.title, by=user.display_name, note=s.note)
    audit(db, user, "entry.witness_decline", e, revision=s.revision_number)
    db.commit()
    return _out(s)


@router.get("/signatures/pending")
def my_pending(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Signature).where(Signature.user_id == user.id, Signature.status == "pending")
                      .order_by(Signature.created_at))
    out = []
    for s in rows:
        rev = db.scalar(select(Revision).where(Revision.entry_id == s.entry_id, Revision.number == s.revision_number))
        out.append({**_out(s), "title": rev.title if rev else ""})
    return out


@router.get("/signatures/{sid}/tsr")
def download_token(sid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The RFC 3161 token: `openssl ts -verify -digest <sig_hash> -in file.tsr -token_in -CApath /etc/ssl/certs`."""
    s = db.get(Signature, sid)
    if s is None or not s.tsa_token or not level(db, user, db.get(Entry, s.entry_id)):
        raise HTTPException(404, "sem carimbo de tempo")
    return Response(s.tsa_token, media_type="application/timestamp-reply",
                    headers={"Content-Disposition": f'attachment; filename="assinatura-{s.id}.tsr"'})

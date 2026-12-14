"""Asking suppliers for prices: one message for each (nobody sees who else was asked), from the mailbox of the person; who answered; the
proposal, checked against what IN 65/2021 (art. 5, § 2, II) wants in it."""

import io
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..db import utcnow
from ..mail import client as mc
from ..mail.api import _creds
from ..mail.models import MailAccount
from ..notebook import storage
from ..notebook.render import render_markdown
from . import calc, papers, proposal
from .api import Papers, _budget, _out, _saved, _today, item_out, request_out
from .models import Budget, BudgetPrice, QuoteRequest
from .suppliers import supplier_or_404

router = APIRouter(prefix="/api/budgets", dependencies=[Depends(current_user)])
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
UFES = "32479123000143"
DAYS = 7  # to answer, unless the person says otherwise
MAX_FILE = 30 * 1024 * 1024


def _request(db: Session, rid: int, user: User, change: bool = True) -> QuoteRequest:
    r = db.get(QuoteRequest, rid)
    if r is None:
        raise HTTPException(404, "pedido de cotação não encontrado")
    _budget(db, r.budget_id, user, change)
    return r


def _mailbox(db: Session, user: User, settings: Settings) -> mc.Account:
    acc = db.get(MailAccount, user.id)
    if acc is None:
        raise HTTPException(409, "conecte o seu e-mail em Comunicação › E-mail para enviar por aqui")
    return _creds(acc, settings)


def _items(b: Budget, ids: list[int]) -> list:
    return [i for i in b.items if not ids or i.id in ids]


# ---------------------------------------------------------------- asking


@router.get("/{bid}/letter")
def letter(bid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The message, ready to be read and changed."""
    b = _budget(db, bid, user)
    f, due, acc = Papers(**(b.form or {})), _today(settings) + timedelta(days=DAYS), db.get(MailAccount, user.id)
    who = "\n".join(x for x in (f.contact or user.display_name, f.unit or b.lab.name, "Universidade Federal do Espírito Santo (UFES)" if b.uasg == "153046" else "", f.phone) if x)
    return {"subject": f"Solicitação de orçamento: {b.title}"[:300], "due": due, "from": acc.email if acc else None,
            "body": f"Prezados,\n\nSolicitamos orçamento para os itens do documento em anexo, para instruir um processo de contratação ({b.title}).\n\n"
                    "A proposta precisa trazer: valor unitário e total de cada item, marca e modelo, CNPJ, razão social, endereço, telefone, nome do responsável, "
                    f"prazo de entrega, validade, data e assinatura, já com frete e impostos.\n\nPedimos a gentileza de responder a este e-mail até {{prazo}}. "
                    "Se não puderem fornecer algum item, respondam mesmo assim, dizendo quais.\n\nAtenciosamente,\n\n" + who}


class AskIn(BaseModel):
    id: int
    reason: Text = ""


class RequestsIn(BaseModel):
    suppliers: list[AskIn] = Field(min_length=1, max_length=30)
    how: Literal["mail", "other"] = "mail"
    subject: Short = ""
    body: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)] = ""
    due: date | None = None
    item_ids: list[int] = Field([], max_length=500)  # empty: all


@router.post("/{bid}/requests", status_code=201)
def ask(bid: int, data: RequestsIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    b = _budget(db, bid, user, change=True)
    today, items = _today(settings), _items(b, data.item_ids)
    if not items or len(items) < len(set(data.item_ids)):
        raise HTTPException(422, "escolha itens da lista")
    if data.due and data.due < today:
        raise HTTPException(422, "o prazo para responder já passou")
    chosen = {s.id: (supplier_or_404(db, s.id), s.reason) for s in data.suppliers}
    open_ = {r.supplier_id for r in b.requests if r.state == "waiting"}
    if again := [s.name for s, _ in chosen.values() if s.id in open_]:
        raise HTTPException(409, f"já há um pedido esperando resposta de {', '.join(again)}")
    creds = None
    if data.how == "mail":
        if no := [s.name for s, _ in chosen.values() if not s.email]:
            raise HTTPException(422, f"falta o e-mail de {', '.join(no)}")
        if not data.subject or not data.body:
            raise HTTPException(422, "escreva o assunto e a mensagem")
        creds = _mailbox(db, user, settings)
        paper = papers.request(b, [item_out(i, today) for i in items], today, settings)
    body = data.body.replace("{prazo}", f"{data.due:%d/%m/%Y}" if data.due else "o mais breve possível")
    failed = []
    for s, reason in chosen.values():
        r = QuoteRequest(supplier_id=s.id, name=s.name, email=s.email, reason=reason, how=data.how, item_ids=[i.id for i in items], due=data.due, subject=data.subject, body=body, sent_by_id=user.id)
        if creds:
            msg = mc.build(creds, [s.email], [], [], data.subject, body, render_markdown(body), [("solicitacao-de-orcamento.docx", papers.DOCX, paper)])
            try:
                mc.post(creds, msg)
            except mc.MailError as e:
                failed.append({"name": s.name, "error": str(e)})
                continue
            r.message_id = msg["Message-ID"]
            r.sent_sha, _ = storage.store(settings.attachments_dir, io.BytesIO(msg.as_bytes()))
        b.requests.append(r)
        db.commit()  # one by one: what went out is on record even if the next one fails
    audit(db, user, "budget.ask", b, n=len(chosen) - len(failed))
    return {**_saved(db, b, user, settings), "failed": failed}


class RemindIn(BaseModel):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]


@router.post("/requests/{rid}/remind")
def remind(rid: int, data: RemindIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    r = _request(db, rid, user)
    if r.how != "mail" or r.state != "waiting" or not r.email:
        raise HTTPException(409, "este pedido não está esperando resposta por e-mail")
    if r.reminded_at and utcnow() - r.reminded_at < timedelta(hours=12):
        raise HTTPException(409, "um lembrete já foi enviado hoje")
    creds = _mailbox(db, user, settings)
    msg = mc.build(creds, [r.email], [], [], f"Re: {r.subject}", data.body, render_markdown(data.body), [], r.message_id)
    try:
        mc.post(creds, msg)
    except mc.MailError as e:
        raise HTTPException(502, str(e)) from None
    r.reminded_at = utcnow()
    return _saved(db, r.budget, user, settings)


@router.post("/{bid}/requests/check")
def check(bid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Looks in the inbox of the person for answers to what they sent. Nothing is marked as read."""
    b = _budget(db, bid, user, change=True)
    waiting, new = [r for r in b.requests if r.state == "waiting" and r.how == "mail" and r.sent_by_id == user.id], 0
    if waiting:
        creds = _mailbox(db, user, settings)
        try:
            with mc.imap(creds) as c:
                for r in waiting:
                    uids = mc.answers(c, r.message_id, r.email, r.sent_at)
                    if not uids or (r.reply and r.reply["uid"] == uids[-1]):
                        continue
                    m = mc.parse(mc.fetch_raw(c, "INBOX", uids[-1], mark_seen=False), lambda cid: "")
                    r.reply = {"uid": uids[-1], "folder": "INBOX", "subject": m["subject"][:300], "date": m["date"], "from": (m["from"] or [{}])[0].get("email", ""), "text": (m["text"] or "").strip()[:600],
                               "files": [{"index": a["index"], "filename": a["filename"]} for a in m["attachments"]]}
                    new += 1
        except mc.MailError as e:
            raise HTTPException(502, str(e)) from None
        db.commit()
    return {**_out(b, user, db, settings), "new": new}


# ---------------------------------------------------------------- the answer


@router.post("/requests/{rid}/file")
def attach(rid: int, file: UploadFile | None = None, index: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Keeps the proposal, sent from here or taken from the answer in the mailbox, and says what could be read in it."""
    r = _request(db, rid, user)
    if file is not None and file.filename:
        name, media, data = file.filename.replace("\\", "/").rsplit("/", 1)[-1], file.content_type, file.file.read(MAX_FILE + 1)
    elif index is not None and r.reply and r.sent_by_id == user.id:
        try:
            with mc.imap(_mailbox(db, user, settings)) as c:
                name, media, data = mc.attachment(mc.fetch_raw(c, r.reply["folder"], r.reply["uid"], mark_seen=False), index)
        except mc.MailError as e:
            raise HTTPException(502, str(e)) from None
    else:
        raise HTTPException(422, "escolha o arquivo da proposta")
    if len(data) > MAX_FILE:
        raise HTTPException(413, "arquivo grande demais (até 30 MB)")
    r.sha256, _ = storage.store(settings.attachments_dir, io.BytesIO(data))
    r.filename, r.media_type = name[:255], (media or "application/octet-stream")[:100]
    db.commit()
    found = proposal.read(proposal.text_of(data, name), [{"id": i.id, "name": i.name, "quantity": i.quantity} for i in _items(r.budget, r.item_ids)], _today(settings), (UFES,))
    return {"filename": r.filename, "found": found}


class ProposalIn(BaseModel):
    cnpj: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""
    day: date
    valid: date | None = None
    person: Short = ""
    phone: Short = ""
    address: Short = ""
    delivery: Short = ""
    notes: Text = ""
    total: float | None = Field(None, ge=0, le=1e12)  # as written there, to compare
    prices: dict[int, Annotated[float, Field(gt=0, le=1e10)]] = Field(min_length=1, max_length=500)  # item -> unit price


@router.put("/requests/{rid}/proposal")
def answer(rid: int, data: ProposalIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Writes the proposal down: its prices go to each item, with the file as proof. Again, it replaces what it had written."""
    r = _request(db, rid, user)
    if data.cnpj and not calc.cnpj_valid(data.cnpj):
        raise HTTPException(422, "CNPJ ou CPF inválido: confira os números")
    if data.day > _today(settings):
        raise HTTPException(422, "a data da proposta está no futuro")
    items = {i.id: i for i in r.budget.items}
    if data.prices.keys() - items.keys():
        raise HTTPException(409, "a lista mudou; abra de novo")
    digits = "".join(c for c in data.cnpj if c.isalnum()).upper()
    for i in items.values():
        old = next((p for p in i.prices if p.request_id == r.id), None)
        v = data.prices.get(i.id)
        if v is None:
            if old:
                i.prices.remove(old)
            continue
        if old is None:
            i.prices.append(old := BudgetPrice(kind="supplier", request_id=r.id, supplier=r.name))
        old.price, old.day, old.cnpj, old.reason, old.about, old.user_id, old.seen_at = v, data.day, digits, r.reason, data.notes, user.id, utcnow()
        old.filename, old.sha256, old.media_type = r.filename, r.sha256, r.media_type
    r.proposal = data.model_dump(mode="json", exclude={"prices"}) | {"cnpj": digits}
    r.state, r.answered_at = "answered", r.answered_at or utcnow()
    if (s := r.supplier) and not s.archived:  # what was missing in the register is learned from the proposal
        for k, v in (("cnpj", digits), ("phone", data.phone), ("address", data.address), ("contact", data.person)):
            if v and not getattr(s, k):
                setattr(s, k, v[:60] if k == "phone" else v[:200] if k == "contact" else v)
    return _saved(db, r.budget, user, settings)


class StateIn(BaseModel):
    state: Literal["waiting", "declined"] | None = None
    reason: Text | None = None


@router.put("/requests/{rid}")
def change(rid: int, data: StateIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    r = _request(db, rid, user)
    if data.state and r.state == "answered":
        raise HTTPException(409, "este fornecedor já respondeu com uma proposta")
    if data.state:
        r.state, r.answered_at = data.state, utcnow() if data.state == "declined" else None
    if data.reason is not None:
        r.reason = data.reason
        for p in (p for i in r.budget.items for p in i.prices if p.request_id == r.id):
            p.reason = data.reason
    return _saved(db, r.budget, user, settings)


@router.delete("/requests/{rid}")
def remove(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The request and the prices that came from it."""
    r = _request(db, rid, user)
    b = r.budget
    for i in b.items:
        for p in [p for p in i.prices if p.request_id == r.id]:
            i.prices.remove(p)
    db.flush()
    b.requests.remove(r)
    audit(db, user, "budget.request_delete", b, name=r.name)
    return _saved(db, b, user, settings)


@router.get("/requests/{rid}/{what}")
def files(rid: int, what: Literal["file", "sent"], user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    r = _request(db, rid, user, change=False)
    sha, name, media = (r.sha256, r.filename, r.media_type) if what == "file" else (r.sent_sha, f"pedido-{r.id}.eml", "message/rfc822")
    if not sha:
        raise HTTPException(404, "não há arquivo")
    inline = media in ("application/pdf", "image/png", "image/jpeg")
    return FileResponse(storage.path_for(settings.attachments_dir, sha), media_type=media if inline else "application/octet-stream", filename=name,
                        content_disposition_type="inline" if inline else "attachment", headers={"X-Content-Type-Options": "nosniff"})


__all__ = ["router", "request_out"]

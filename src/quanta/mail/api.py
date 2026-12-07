"""Personal mailbox inside Quanta (IMAP/SMTP)."""

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from ..chat.api import attachment_header
from ..config import Settings
from ..core import crypto
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..notebook.render import render_markdown
from . import client as mc
from .models import MailAccount

router = APIRouter(prefix="/api/mail", dependencies=[Depends(current_user)])
Security = Literal["ssl", "starttls", "none"]
MAX_SEND_MB = 25  # what most providers accept


class AccountIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field("", max_length=200)
    username: str = Field("", max_length=254)  # defaults to the address
    password: str | None = Field(None, max_length=1000)  # None = keep the stored one
    imap_host: str = Field(min_length=1, max_length=253)
    imap_port: int = Field(993, ge=1, le=65535)
    imap_security: Security = "ssl"
    smtp_host: str = Field(min_length=1, max_length=253)
    smtp_port: int = Field(587, ge=1, le=65535)
    smtp_security: Security = "starttls"
    save_sent: bool = True

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip()
        if "@" not in v or v.startswith("@") or v.endswith("@"):
            raise ValueError("invalid e-mail address")
        return v


class AccountOut(BaseModel):
    email: str
    display_name: str
    username: str
    imap_host: str
    imap_port: int
    imap_security: str
    smtp_host: str
    smtp_port: int
    smtp_security: str
    save_sent: bool
    last_error: str


class FlagsIn(BaseModel):
    seen: bool | None = None
    flagged: bool | None = None


class MoveIn(BaseModel):
    to: str = Field(min_length=1, max_length=300)  # "trash" | "archive" | "junk" | "inbox" | folder name


class ToChatIn(BaseModel):
    conversation_id: int
    note: str = Field("", max_length=2000)


def _account(db: Session, user: User) -> MailAccount:
    acc = db.get(MailAccount, user.id)
    if acc is None:
        raise HTTPException(404, "no mail account connected")
    return acc


def _creds(acc: MailAccount, settings: Settings) -> mc.Account:
    try:
        password = crypto.decrypt(settings, acc.password_enc)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    return mc.Account(
        email=acc.email, display_name=acc.display_name, username=acc.username, password=password,
        imap_host=acc.imap_host, imap_port=acc.imap_port, imap_security=acc.imap_security,
        smtp_host=acc.smtp_host, smtp_port=acc.smtp_port, smtp_security=acc.smtp_security, save_sent=acc.save_sent,
    )


def _run(fn):
    """Mail server problems become clear 502s for the UI instead of 500s."""
    try:
        return fn()
    except mc.MailError as e:
        raise HTTPException(502, str(e)) from None


def _out(acc: MailAccount) -> AccountOut:
    return AccountOut(**{k: getattr(acc, k) for k in AccountOut.model_fields})


def _folder(c, name: str) -> str:
    if name in ("trash", "archive", "junk", "sent", "drafts"):
        found = mc.find_special(c, name)
        if not found:
            raise mc.MailError(f"this mailbox has no {name} folder")
        return found
    return "INBOX" if name == "inbox" else name


# ---------------------------------------------------------------- account


@router.get("/suggest")
def suggest(email: str):
    """Server settings for an address (Gmail, Outlook, iCloud, Yahoo or imap.<domain>)."""
    return mc.suggest(email)


@router.get("/account", response_model=AccountOut | None)
def get_account(user: User = Depends(current_user), db: Session = Depends(get_db)):
    acc = db.get(MailAccount, user.id)
    return _out(acc) if acc else None


@router.put("/account", response_model=AccountOut)
def put_account(
    data: AccountIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Connect (or update) my mailbox. The connection is tested before saving."""
    acc = db.get(MailAccount, user.id)
    password = data.password
    if password is None:
        if acc is None:
            raise HTTPException(422, "password is required")
        password = crypto.decrypt(settings, acc.password_enc)
    for host in (data.imap_host, data.smtp_host):
        _run(lambda h=host: mc.check_host(h, settings.mail_allow_private_hosts))
    creds = mc.Account(
        email=data.email, display_name=data.display_name, username=data.username or data.email, password=password,
        imap_host=data.imap_host, imap_port=data.imap_port, imap_security=data.imap_security,
        smtp_host=data.smtp_host, smtp_port=data.smtp_port, smtp_security=data.smtp_security, save_sent=data.save_sent,
    )
    _run(lambda: mc.test_connection(creds))
    if acc is None:
        acc = MailAccount(user_id=user.id)
        db.add(acc)
    for k, v in data.model_dump(exclude={"password"}).items():
        setattr(acc, k, v)
    acc.username = creds.username
    acc.password_enc = crypto.encrypt(settings, password)
    acc.last_error = ""
    audit(db, user, "mail.connect", None, host=data.imap_host)
    db.commit()
    return _out(acc)


@router.delete("/account", status_code=204)
def delete_account(user: User = Depends(current_user), db: Session = Depends(get_db)):
    acc = db.get(MailAccount, user.id)
    if acc:
        db.delete(acc)
        audit(db, user, "mail.disconnect", None)
        db.commit()


# ---------------------------------------------------------------- reading


@router.get("/folders")
def folders(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    creds = _creds(_account(db, user), settings)

    def go():
        with mc.imap(creds) as c:
            out = mc.list_folders(c)
            for f in out:
                if f["special"] in ("inbox", "junk", None):
                    try:
                        f["unseen"] = mc.unseen_count(c, f["name"])
                    except Exception:
                        f["unseen"] = 0
            return out

    return _run(go)


@router.get("/unread")
def unread(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    acc = db.get(MailAccount, user.id)
    if acc is None:
        return {"count": None}
    creds = _creds(acc, settings)
    try:
        with mc.imap(creds) as c:
            return {"count": mc.unseen_count(c)}
    except mc.MailError as e:
        acc.last_error = str(e)[:500]
        db.commit()
        return {"count": None, "error": str(e)}


@router.get("/messages")
def messages(
    folder: str = "INBOX",
    page: int = 1,
    q: str | None = None,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    creds = _creds(_account(db, user), settings)

    def go():
        with mc.imap(creds) as c:
            return mc.list_messages(c, folder, max(page, 1), q)

    return _run(go)


@router.get("/messages/{uid}")
def read_message(
    uid: int,
    folder: str = "INBOX",
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Full message. HTML is sanitized; remote images come back as data-remote-src."""
    from urllib.parse import quote

    creds = _creds(_account(db, user), settings)

    def go():
        with mc.imap(creds) as c:
            raw = mc.fetch_raw(c, folder, uid, mark_seen=True)
        out = mc.parse(raw, lambda cid: f"/api/mail/messages/{uid}/cid/{quote(cid)}?folder={quote(folder)}")
        out.update(uid=uid, folder=folder)
        return out

    return _run(go)


def _raw(db, user, settings, folder, uid) -> bytes:
    creds = _creds(_account(db, user), settings)

    def go():
        with mc.imap(creds) as c:
            return mc.fetch_raw(c, folder, uid, mark_seen=False)

    return _run(go)


@router.get("/messages/{uid}/attachments/{index}")
def message_attachment(
    uid: int, index: int, folder: str = "INBOX", user: User = Depends(current_user),
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
):
    name, ctype, data = _run(lambda: mc.attachment(_raw(db, user, settings, folder, uid), index))
    return Response(data, media_type="application/octet-stream",
                    headers={"Content-Disposition": attachment_header(name), "X-Content-Type-Options": "nosniff"})


@router.get("/messages/{uid}/cid/{cid}")
def inline_image(
    uid: int, cid: str, folder: str = "INBOX", user: User = Depends(current_user),
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
):
    ctype, data = _run(lambda: mc.inline_by_cid(_raw(db, user, settings, folder, uid), cid))
    if not ctype.startswith("image/") or ctype == "image/svg+xml":
        raise HTTPException(415, "not an image")
    return Response(data, media_type=ctype, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"})


@router.post("/messages/{uid}/flags", status_code=204)
def flags(
    uid: int, data: FlagsIn, folder: str = "INBOX", user: User = Depends(current_user),
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
):
    creds = _creds(_account(db, user), settings)

    def go():
        with mc.imap(creds) as c:
            mc.set_flags(c, folder, uid, data.seen, data.flagged)

    _run(go)


@router.post("/messages/{uid}/move", status_code=204)
def move(
    uid: int, data: MoveIn, folder: str = "INBOX", user: User = Depends(current_user),
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
):
    creds = _creds(_account(db, user), settings)

    def go():
        with mc.imap(creds) as c:
            mc.move(c, folder, uid, _folder(c, data.to))

    _run(go)


# ---------------------------------------------------------------- sending


def _split(v: str) -> list[str]:
    return [a.strip() for a in v.replace(";", ",").split(",") if a.strip()]


@router.post("/send", status_code=201)
async def send(
    request: Request,
    to: str = Form(...),
    cc: str = Form(""),
    bcc: str = Form(""),
    subject: str = Form("", max_length=998),
    body: str = Form("", max_length=500_000),
    reply_uid: int | None = Form(None),
    reply_folder: str = Form("INBOX"),
    forward_attachments: bool = Form(False),
    files: list[UploadFile] = File(default_factory=list),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Send from my own address. Body is Markdown: sent as plain text + HTML."""
    from starlette.concurrency import run_in_threadpool

    acc = _account(db, user)
    creds = _creds(acc, settings)
    rcpt_to, rcpt_cc, rcpt_bcc = _split(to), _split(cc), _split(bcc)
    if not rcpt_to:
        raise HTTPException(422, "add at least one recipient")
    if any("@" not in a for a in rcpt_to + rcpt_cc + rcpt_bcc):
        raise HTTPException(422, "invalid recipient address")
    attachments = [(f.filename or "anexo", f.content_type or "application/octet-stream", await f.read()) for f in files]

    def go():
        in_reply_to = references = ""
        if reply_uid is not None:
            with mc.imap(creds) as c:
                raw = mc.fetch_raw(c, reply_folder, reply_uid, mark_seen=False)
            orig = mc.parse(raw, lambda cid: "")
            in_reply_to, references = orig["message_id"], orig["references"]
            if forward_attachments:
                for i in range(len(orig["attachments"])):
                    attachments.append(mc.attachment(raw, i))
        if sum(len(d) for _, _, d in attachments) > MAX_SEND_MB * 1024 * 1024:
            raise mc.MailError(f"attachments exceed {MAX_SEND_MB} MB")
        msg = mc.build(creds, rcpt_to, rcpt_cc, rcpt_bcc, subject, body, render_markdown(body) if body else None,
                       attachments, in_reply_to, references)
        mc.smtp_send(creds, msg)
        if creds.save_sent:
            try:
                with mc.imap(creds) as c:
                    sent = mc.find_special(c, "sent")
                    if sent:
                        mc.append(c, sent, msg)
            except mc.MailError:
                pass  # sent anyway; keeping a copy is best effort
        return {"message_id": msg["Message-ID"]}

    try:
        out = await run_in_threadpool(go)
    except mc.MailError as e:
        raise HTTPException(502, str(e)) from None
    audit(db, user, "mail.send", None, to=len(rcpt_to) + len(rcpt_cc) + len(rcpt_bcc))
    db.commit()
    return out


@router.post("/messages/{uid}/to-chat", status_code=201)
def to_chat(
    uid: int, data: ToChatIn, request: Request, background: BackgroundTasks, folder: str = "INBOX",
    user: User = Depends(current_user),
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
):
    """Share an e-mail (text + attachments) in a Quanta conversation."""
    import io

    from starlette.datastructures import Headers, UploadFile as StarletteUpload

    from ..chat.api import send_message

    raw = _raw(db, user, settings, folder, uid)
    msg = mc.parse(raw, lambda cid: "")
    sender = ", ".join(a["name"] or a["email"] for a in msg["from"])
    text = (msg["text"] or "").strip()
    body = (f"{data.note}\n\n" if data.note else "") + f"**E-mail de {sender}: {msg['subject']}**\n\n" + "\n".join(
        "> " + line for line in text[:6000].splitlines())
    uploads = []
    for i, a in enumerate(msg["attachments"][:10]):
        name, ctype, blob = mc.attachment(raw, i)
        uploads.append(StarletteUpload(io.BytesIO(blob), size=len(blob), filename=name,
                                       headers=Headers({"content-type": ctype})))
    return send_message(conv_id=data.conversation_id, request=request, background=background, body=body,
                        kind="text", meta="", code_language="", code_filename="", reply_to_id=None, files=uploads,
                        user=user, db=db, settings=settings)

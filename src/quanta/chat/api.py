import asyncio
import json
import logging
import re
import unicodedata
from datetime import datetime, timedelta
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import COOKIE, current_user, get_db, get_settings
from ..core.models import Notification, User
from ..core.notify import notify, send_email
from ..core.security import user_for_token
from ..db import utcnow
from ..notebook import storage
from ..notebook.render import render_markdown
from . import rich
from .models import (
    ChatSettings,
    Conversation,
    ConversationMember,
    EventRsvp,
    LineComment,
    Message,
    MessageAttachment,
    MessageReaction,
    PollVote,
    UserImage,
)

ACCENTS = ("indigo", "blue", "cyan", "teal", "green", "lime", "yellow", "orange", "red", "pink", "grape", "violet", "gray")
WALLPAPERS = ("default", "graph", "notebook", "blackboard", "aurora", "stars", "waves", "dots", "plain")

REACTIONS = ("👍", "❤️", "😂", "🎉", "👀", "✅", "🙏", "😮", "😢", "🔥")
EVERYONE = ("todos", "all")

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/chat")
authed = [Depends(current_user)]

EMAIL_COOLDOWN = timedelta(minutes=10)
TEXT_PREVIEW_LIMIT = 1_000_000  # bytes of a shared file shown as code
MAX_FILES = 20


# ---------------------------------------------------------------- schemas


class Person(BaseModel):
    id: int
    username: str
    name: str
    online: bool = False


class AttachmentOut(BaseModel):
    id: int
    filename: str
    size: int
    media_type: str
    sha256: str


class CommentOut(BaseModel):
    id: int
    attachment_id: int | None
    line: int
    author: Person | None
    body: str
    created_at: datetime


class MessageOut(BaseModel):
    id: int
    conversation_id: int
    author: Person | None
    kind: str
    body: str
    html: str
    code_language: str
    code_filename: str
    reply_to: dict | None
    created_at: datetime
    edited_at: datetime | None
    deleted: bool
    attachments: list[AttachmentOut]
    comments: list[CommentOut]
    poll: dict | None = None
    event: dict | None = None
    voice: dict | None = None
    sticker: dict | None = None
    reactions: list[dict] = []
    pinned: bool = False


class MemberOut(Person):
    role: str


class ConversationOut(BaseModel):
    id: int
    kind: str
    title: str
    description: str
    members: list[MemberOut]
    last_message_at: datetime
    last_message: str
    unread: int
    muted: bool
    my_role: str
    wallpaper: str  # this conversation only ("" = my general setting)
    accent: str


class DirectIn(BaseModel):
    user_id: int


class GroupIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    member_ids: list[int] = []


class GroupUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = None


class MembersIn(BaseModel):
    user_ids: list[int]


class MeIn(BaseModel):
    muted: bool | None = None
    wallpaper: str | None = Field(None, max_length=80)
    accent: str | None = Field(None, max_length=16)


class EditIn(BaseModel):
    body: str = Field(max_length=200_000)


class ReadIn(BaseModel):
    message_id: int


class ReactIn(BaseModel):
    emoji: Literal[REACTIONS]


class PinIn(BaseModel):
    pinned: bool


class LineCommentIn(BaseModel):
    line: int = Field(ge=1)
    body: str = Field(min_length=1, max_length=10_000)
    attachment_id: int | None = None


class VoteIn(BaseModel):
    option_ids: list[int] = Field(max_length=20)


class RsvpIn(BaseModel):
    status: Literal["yes", "maybe", "no"] | None


class SettingsIn(BaseModel):
    email_mode: Literal["never", "offline", "always"] | None = None
    layout: Literal["bubbles", "list"] | None = None
    accent: str | None = Field(None, max_length=16)
    wallpaper: str | None = Field(None, max_length=80)
    wallpaper_dim: int | None = Field(None, ge=0, le=80)
    font_size: int | None = Field(None, ge=12, le=20)


# ---------------------------------------------------------------- helpers


def attachment_header(filename: str) -> str:
    """Content-Disposition that works with accents (RFC 5987) and an ASCII fallback."""
    import unicodedata
    from urllib.parse import quote

    ascii_name = unicodedata.normalize("NFKD", filename).encode("ascii", "ignore").decode() or "arquivo"
    ascii_name = ascii_name.replace('"', "").replace("\\", "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


def hub(request_or_ws):
    return request_or_ws.app.state.chat_hub


def _person(u: User | None, h=None) -> Person | None:
    if u is None:
        return None
    return Person(id=u.id, username=u.username, name=u.display_name, online=bool(h and h.online(u.id)))


def _member_or_404(db: Session, conv_id: int, user: User) -> ConversationMember:
    m = db.scalar(
        select(ConversationMember).where(
            ConversationMember.conversation_id == conv_id, ConversationMember.user_id == user.id
        )
    )
    if m is None:
        raise HTTPException(404, "conversation not found")
    return m


def _reactions(m: Message, me_id: int | None) -> list[dict]:
    by: dict[str, dict] = {}
    for r in m.reactions:
        one = by.setdefault(r.emoji, {"emoji": r.emoji, "names": [], "mine": False})
        one["names"].append(r.user.display_name)
        one["mine"] = one["mine"] or r.user_id == me_id
    return list(by.values())


def mentioned(m: Message, c: Conversation) -> list[User]:
    """Who the message calls by @username, or everybody with @todos. Only people of the group: the others can't read it."""
    if m.kind != "text" or c.kind != "group" or "@" not in m.body:
        return []
    # never inside code: `@decorator` calls nobody
    text = re.sub(r"```.*?(```|$)|`[^`\n]*`", " ", m.body, flags=re.S)
    said = {x.rstrip(".-").lower() for x in re.findall(r"(?<![\w@.])@([\w.\-]+)", text)}
    return [x.user for x in c.members if x.user_id != m.author_id and (x.user.username.lower() in said or said & set(EVERYONE))]


def _message_out(m: Message, h=None, replies: dict[int, dict] | None = None, me_id: int | None = None) -> MessageOut:
    deleted = m.deleted_at is not None
    reply = (replies or {}).get(m.reply_to_id) if m.reply_to_id else None
    return MessageOut(
        id=m.id,
        conversation_id=m.conversation_id,
        author=_person(m.author, h),
        kind=m.kind,
        body="" if deleted else m.body,
        html="" if deleted or m.kind != "text" else render_markdown(m.body),
        code_language=m.code_language,
        code_filename=m.code_filename,
        reply_to=reply,
        created_at=m.created_at,
        edited_at=m.edited_at,
        deleted=deleted,
        attachments=[] if deleted else [
            AttachmentOut(id=a.id, filename=a.filename, size=a.size, media_type=a.media_type, sha256=a.sha256)
            for a in m.attachments
        ],
        comments=[] if deleted else [
            CommentOut(id=c.id, attachment_id=c.attachment_id, line=c.line, author=_person(c.author),
                       body=c.body, created_at=c.created_at)
            for c in m.comments
        ],
        reactions=[] if deleted else _reactions(m, me_id),
        pinned=m.pinned_at is not None and not deleted,
        **rich.extras(m, me_id),
    )


def _reply_map(db: Session, msgs: list[Message]) -> dict[int, dict]:
    """Short excerpt of each message being replied to."""
    ids = {m.reply_to_id for m in msgs if m.reply_to_id}
    if not ids:
        return {}
    return {
        p.id: {
            "id": p.id,
            "author": p.author.display_name if p.author else "",
            "excerpt": "" if p.deleted_at else (p.code_filename or p.body)[:140],
        }
        for p in db.scalars(select(Message).where(Message.id.in_(ids)))
    }


def _preview(m: Message | None, locale: str = "pt-BR") -> str:
    if m is None:
        return ""
    if m.deleted_at:
        return "…"
    if m.kind == "code":
        return f"</> {m.code_filename or m.code_language or 'code'}"
    if m.kind == "system":
        return ""
    pt = locale == "pt-BR"
    if m.kind == "poll":
        return ("Enquete: " if pt else "Poll: ") + (m.meta or {}).get("question", "")[:110]
    if m.kind == "event":
        return ("Evento: " if pt else "Event: ") + (m.meta or {}).get("title", "")[:110]
    if m.kind == "voice":
        return ("Áudio" if pt else "Voice") + f" ({(m.meta or {}).get('duration', 0):.0f} s)"
    if m.kind == "sticker":
        return "Figurinha" if pt else "Sticker"
    text = " ".join(m.body.split())[:120]
    if not text and m.attachments:
        return ", ".join(a.filename for a in m.attachments)[:120]
    return text


def _conv_out(db: Session, c: Conversation, me: User, h=None) -> ConversationOut:
    mine = next(m for m in c.members if m.user_id == me.id)
    last = db.scalar(
        select(Message).where(Message.conversation_id == c.id, Message.kind != "system")
        .order_by(Message.id.desc()).limit(1)
    )
    unread = db.scalar(
        select(func.count()).select_from(Message).where(
            Message.conversation_id == c.id, Message.id > mine.last_read_id,
            Message.author_id != me.id, Message.kind != "system", Message.deleted_at.is_(None),
        )
    )
    title = c.title
    if c.kind == "direct":
        other = next((m.user for m in c.members if m.user_id != me.id), me)
        title = other.display_name
    return ConversationOut(
        id=c.id, kind=c.kind, title=title, description=c.description,
        members=[MemberOut(**_person(m.user, h).model_dump(), role=m.role) for m in c.members],
        last_message_at=c.last_message_at, last_message=_preview(last, me.locale), unread=unread,
        muted=mine.muted, my_role=mine.role, wallpaper=mine.wallpaper, accent=mine.accent,
    )


def _member_ids(c: Conversation) -> list[int]:
    return [m.user_id for m in c.members]


def _system(db: Session, c: Conversation, actor: User, event: str, **params) -> Message:
    m = Message(conversation_id=c.id, author_id=actor.id, kind="system",
                body=json.dumps({"event": event, **params}, ensure_ascii=False))
    db.add(m)
    return m


def _publish_message(request: Request, db: Session, c: Conversation, m: Message, event: str = "message") -> None:
    h, replies = hub(request), _reply_map(db, [m])
    for uid in _member_ids(c):
        if h.online(uid):
            out = _message_out(m, h, replies, me_id=uid)
            h.publish([uid], {"type": event, "conversation_id": c.id, "message": out.model_dump(mode="json")})


def _check_users(db: Session, ids: list[int]) -> list[User]:
    users = db.scalars(select(User).where(User.id.in_(ids), User.peer_id.is_(None), User.active.is_(True))).all()
    if len(users) != len(set(ids)):
        raise HTTPException(404, "user not found")
    return list(users)


# ---------------------------------------------------------------- e-mail for people not in the app


def email_new_message(factory, settings: Settings, hub_, message_id: int) -> int:
    """E-mail other members according to their preference (never / offline / always)."""
    if not settings.email_enabled:
        return 0
    sent = 0
    with factory() as db:
        m = db.get(Message, message_id)
        if m is None or m.kind == "system":
            return 0
        conv = db.get(Conversation, m.conversation_id)
        modes = {s.user_id: s.email_mode for s in db.scalars(select(ChatSettings))}
        author = m.author.display_name if m.author else "?"
        called = {u.id for u in mentioned(m, conv)}
        where = conv.title if conv.kind == "group" else author
        for mem in conv.members:
            u = mem.user
            mode = modes.get(u.id, "offline")
            if u.id == m.author_id or not u.email or (mem.muted and u.id not in called) or mode == "never":
                continue
            if mode == "offline" and hub_.online(u.id):
                continue
            if u.id not in called and mem.last_emailed_at and utcnow() - mem.last_emailed_at < EMAIL_COOLDOWN:
                continue  # don't flood the inbox in a busy conversation
            text = {
                "text": m.body,
                "code": f"[código: {m.code_filename or m.code_language}]",
                "voice": "[mensagem de voz]",
                "sticker": "[figurinha]",
                "poll": f"[enquete] {(m.meta or {}).get('question', '')}",
                "event": f"[evento] {(m.meta or {}).get('title', '')} — {(m.meta or {}).get('start', '')[:16]}"
                         f" {(m.meta or {}).get('location', '')}",
            }.get(m.kind, m.body)
            files = "".join(f"\n📎 {a.filename}" for a in m.attachments)
            body = (f"{author} escreveu em \"{where}\":\n\n{text[:4000]}{files}\n\n"
                    f"Responda no Quanta: {settings.public_url}/chat/{conv.id}\n\n— Quanta")
            try:
                send_email(settings, u.email, f"Quanta: mensagem de {author}", body)
                mem.last_emailed_at = utcnow()
                sent += 1
            except Exception as e:
                log.warning("chat e-mail to %s failed: %s", u.email, e)
        db.commit()
    return sent


# ---------------------------------------------------------------- conversations


@router.get("/conversations", response_model=list[ConversationOut], dependencies=authed)
def list_conversations(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    convs = db.scalars(
        select(Conversation).join(ConversationMember)
        .where(ConversationMember.user_id == user.id)
        .order_by(Conversation.last_message_at.desc())
    ).all()
    h = hub(request)
    return [_conv_out(db, c, user, h) for c in convs]


@router.get("/unread", dependencies=authed)
def unread_total(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(func.count()).select_from(Message)
        .join(ConversationMember, ConversationMember.conversation_id == Message.conversation_id)
        .where(
            ConversationMember.user_id == user.id, ConversationMember.muted.is_(False),
            Message.id > ConversationMember.last_read_id, Message.author_id != user.id,
            Message.kind != "system", Message.deleted_at.is_(None),
        )
    ).scalar()
    return {"count": rows}


@router.post("/direct", response_model=ConversationOut, dependencies=authed)
def open_direct(data: DirectIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Get or create the one-to-one conversation with another person."""
    if data.user_id == user.id:
        raise HTTPException(422, "pick someone else")
    other = _check_users(db, [data.user_id])[0]
    key = f"{min(user.id, other.id)}:{max(user.id, other.id)}"
    c = db.scalar(select(Conversation).where(Conversation.direct_key == key))
    if c is None:
        c = Conversation(kind="direct", direct_key=key, created_by_id=user.id)
        c.members = [ConversationMember(user_id=user.id, role="member"),
                     ConversationMember(user_id=other.id, role="member")]
        db.add(c)
        db.commit()
        db.refresh(c)
    return _conv_out(db, c, user, hub(request))


@router.post("/groups", response_model=ConversationOut, status_code=201, dependencies=authed)
def create_group(data: GroupIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    others = _check_users(db, [i for i in set(data.member_ids) if i != user.id])
    c = Conversation(kind="group", title=data.title, description=data.description, created_by_id=user.id)
    c.members = [ConversationMember(user_id=user.id, role="owner")] + [
        ConversationMember(user_id=u.id) for u in others
    ]
    db.add(c)
    db.flush()
    _system(db, c, user, "created", title=c.title)
    db.commit()
    db.refresh(c)
    hub(request).publish(_member_ids(c), {"type": "conversation", "conversation_id": c.id})
    return _conv_out(db, c, user, hub(request))


@router.get("/conversations/{conv_id}", response_model=ConversationOut, dependencies=authed)
def get_conversation(conv_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _member_or_404(db, conv_id, user)
    return _conv_out(db, m.conversation, user, hub(request))


@router.patch("/conversations/{conv_id}", response_model=ConversationOut, dependencies=authed)
def update_group(conv_id: int, data: GroupUpdate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _member_or_404(db, conv_id, user)
    c = m.conversation
    if c.kind != "group" or m.role != "owner":
        raise HTTPException(403, "only the group owner can edit it")
    if data.title is not None and data.title != c.title:
        _system(db, c, user, "renamed", title=data.title)
        c.title = data.title
    if data.description is not None:
        c.description = data.description
    db.commit()
    hub(request).publish(_member_ids(c), {"type": "conversation", "conversation_id": c.id})
    return _conv_out(db, c, user, hub(request))


@router.post("/conversations/{conv_id}/members", response_model=ConversationOut, dependencies=authed)
def add_members(conv_id: int, data: MembersIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _member_or_404(db, conv_id, user)
    c = m.conversation
    if c.kind != "group" or m.role != "owner":
        raise HTTPException(403, "only the group owner can add people")
    present = set(_member_ids(c))
    for u in _check_users(db, [i for i in set(data.user_ids) if i not in present]):
        c.members.append(ConversationMember(user_id=u.id))
        _system(db, c, user, "added", name=u.display_name)
    db.commit()
    db.refresh(c)
    hub(request).publish(_member_ids(c), {"type": "conversation", "conversation_id": c.id})
    return _conv_out(db, c, user, hub(request))


@router.delete("/conversations/{conv_id}/members/{user_id}", status_code=204, dependencies=authed)
def remove_member(conv_id: int, user_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Owner removes someone, or anyone leaves (user_id = own id)."""
    m = _member_or_404(db, conv_id, user)
    c = m.conversation
    if c.kind != "group":
        raise HTTPException(422, "direct conversations have no members to remove")
    if user_id != user.id and m.role != "owner":
        raise HTTPException(403, "only the group owner can remove people")
    target = next((x for x in c.members if x.user_id == user_id), None)
    if target is None:
        raise HTTPException(404, "not a member")
    before = _member_ids(c)
    _system(db, c, user, "left" if user_id == user.id else "removed", name=target.user.display_name)
    c.members.remove(target)
    if target.role == "owner" and c.members and not any(x.role == "owner" for x in c.members):
        min(c.members, key=lambda x: x.joined_at).role = "owner"  # group keeps an owner
    db.commit()
    hub(request).publish(before, {"type": "conversation", "conversation_id": c.id})


@router.patch("/conversations/{conv_id}/me", response_model=ConversationOut, dependencies=authed)
def my_settings(conv_id: int, data: MeIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _member_or_404(db, conv_id, user)
    if data.muted is not None:
        m.muted = data.muted
    if data.wallpaper is not None:
        m.wallpaper = data.wallpaper and _check_wallpaper(db, user, data.wallpaper)
    if data.accent is not None:
        if data.accent and data.accent not in ACCENTS:
            raise HTTPException(422, "unknown color")
        m.accent = data.accent
    db.commit()
    return _conv_out(db, m.conversation, user, hub(request))


# ---------------------------------------------------------------- messages


@router.get("/conversations/{conv_id}/messages", response_model=list[MessageOut], dependencies=authed)
def list_messages(
    conv_id: int,
    request: Request,
    before: int | None = None,
    after: int | None = None,
    around: int | None = None,
    limit: int = 50,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _member_or_404(db, conv_id, user)
    stmt, limit = select(Message).where(Message.conversation_id == conv_id), min(max(limit, 1), 200)
    older, newer = stmt.order_by(Message.id.desc()), stmt.order_by(Message.id)
    if around:
        msgs = [*reversed(db.scalars(older.where(Message.id < around).limit(limit // 2)).all()), *db.scalars(newer.where(Message.id >= around).limit(limit - limit // 2))]
    elif after:
        msgs = list(db.scalars(newer.where(Message.id > after).limit(limit)))
    else:
        msgs = list(reversed(db.scalars((older.where(Message.id < before) if before else older).limit(limit)).all()))
    h, replies = hub(request), _reply_map(db, msgs)
    return [_message_out(m, h, replies, me_id=user.id) for m in msgs]


@router.post("/conversations/{conv_id}/messages", response_model=MessageOut, status_code=201, dependencies=authed)
def send_message(
    conv_id: int,
    request: Request,
    background: BackgroundTasks,
    body: str = Form(""),
    kind: Literal["text", "code", "voice", "poll", "event", "sticker"] = Form("text"),
    meta: str = Form("", max_length=20_000),
    code_language: str = Form("", max_length=40),
    code_filename: str = Form("", max_length=255),
    reply_to_id: int | None = Form(None),
    files: list[UploadFile] = File(default_factory=list),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Text (Markdown + LaTeX), code, voice note, poll or event — plus files."""
    m = _member_or_404(db, conv_id, user)
    c = m.conversation
    if len(body) > 200_000:
        raise HTTPException(413, "message too long")
    structured = _sticker_meta(db, user, meta) if kind == "sticker" else rich.validate_meta(kind, meta, files)
    if not body.strip() and not files and structured is None:
        raise HTTPException(422, "empty message")
    if kind == "code" and not body.strip():
        raise HTTPException(422, "code is empty")
    if len(files) > MAX_FILES:
        raise HTTPException(413, f"at most {MAX_FILES} files per message")
    limit = settings.max_upload_mb * 1024 * 1024
    for f in files:
        if f.size is not None and f.size > limit:
            raise HTTPException(413, f"{f.filename}: larger than {settings.max_upload_mb} MB")
    if reply_to_id is not None:
        parent = db.get(Message, reply_to_id)
        if parent is None or parent.conversation_id != c.id:
            raise HTTPException(422, "reply_to_id is not in this conversation")

    msg = Message(conversation_id=c.id, author_id=user.id, kind=kind, body=body,
                  code_language=code_language if kind == "code" else "",
                  code_filename=code_filename if kind == "code" else "", reply_to_id=reply_to_id,
                  meta=structured)
    for f in files:
        sha, size = storage.store(settings.attachments_dir, f.file)
        if size > limit:  # size unknown up-front (chunked upload)
            raise HTTPException(413, f"{f.filename}: larger than {settings.max_upload_mb} MB")
        name = (f.filename or "file").replace("\\", "/").rsplit("/", 1)[-1][:255]
        msg.attachments.append(MessageAttachment(filename=name, sha256=sha, size=size,
                                                 media_type=f.content_type or "application/octet-stream"))
    db.add(msg)
    c.last_message_at = utcnow()
    db.flush()
    m.last_read_id = msg.id  # my own message is read
    if called := mentioned(msg, c):
        for n in notify(db, called, "chat.mention", f"/chat/{c.id}?at={msg.id}", by=user.display_name, where=c.title, text=" ".join(body.split())[:200]):
            n.emailed_at = utcnow()  # the e-mail is the chat's own, which follows each person's choice
    db.commit()
    db.refresh(msg)
    _publish_message(request, db, c, msg)
    background.add_task(email_new_message, request.app.state.sessionmaker, settings, hub(request), msg.id)
    return _message_out(msg, hub(request), _reply_map(db, [msg]), me_id=user.id)


def _plain(s: str) -> str:
    """Lower case, without accents: "ação" is found by "acao"."""
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).lower()


@router.get("/search", dependencies=authed)
def search_messages(q: str, conversation_id: int | None = None, limit: int = 40, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every word typed, in the messages and file names of the conversations I am in; newest first."""
    words = _plain(q).split()
    if not words or len("".join(words)) < 2:
        return []
    mine = select(ConversationMember.conversation_id).where(ConversationMember.user_id == user.id)
    stmt = select(Message.id, Message.body, Message.code_filename, Message.meta).where(Message.conversation_id.in_(mine), Message.kind != "system", Message.deleted_at.is_(None))
    if conversation_id is not None:
        stmt = stmt.where(Message.conversation_id == conversation_id)
    names: dict[int, str] = {}
    for mid, name in db.execute(select(MessageAttachment.message_id, MessageAttachment.filename).join(Message).where(Message.conversation_id.in_(mine))):
        names[mid] = f"{names.get(mid, '')} {name}".strip()
    found: dict[int, str] = {}
    for mid, body, filename, meta in db.execute(stmt.order_by(Message.id.desc())):
        meta = meta or {}
        text = " ".join(str(x) for x in (body, filename, names.get(mid, ""), meta.get("question", ""), meta.get("title", ""), meta.get("location", ""), *(o.get("text", "") for o in meta.get("options", []))) if x)
        low = _plain(text)
        if all(w in low for w in words):
            flat = " ".join(text.split())
            at = max(_plain(flat).find(words[0]) - 50, 0)
            found[mid] = ("…" if at else "") + flat[at:at + 180] + ("…" if len(flat) > at + 180 else "")
            if len(found) >= min(max(limit, 1), 100):
                break
    msgs = db.scalars(select(Message).where(Message.id.in_(found)).order_by(Message.id.desc())).all()
    titles: dict[int, str] = {}
    for c in db.scalars(select(Conversation).where(Conversation.id.in_({m.conversation_id for m in msgs}))):
        titles[c.id] = c.title if c.kind == "group" else next((x.user for x in c.members if x.user_id != user.id), user).display_name
    return [{"id": m.id, "conversation_id": m.conversation_id, "conversation": titles[m.conversation_id], "author": m.author.display_name if m.author else "", "created_at": m.created_at, "text": found[m.id]} for m in msgs]


def _live_message(db: Session, message_id: int, user: User) -> Message:
    msg = db.get(Message, message_id)
    if msg is None:
        raise HTTPException(404, "mensagem não encontrada")
    _member_or_404(db, msg.conversation_id, user)
    if msg.deleted_at or msg.kind == "system":
        raise HTTPException(409, "esta mensagem foi apagada")
    return msg


def _changed(request: Request, db: Session, msg: Message, user: User) -> MessageOut:
    db.commit()
    db.refresh(msg)
    _publish_message(request, db, db.get(Conversation, msg.conversation_id), msg, "message_updated")
    return _message_out(msg, hub(request), _reply_map(db, [msg]), me_id=user.id)


@router.post("/messages/{message_id}/react", response_model=MessageOut, dependencies=authed)
def react(message_id: int, data: ReactIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The same one again takes it back."""
    msg = _live_message(db, message_id, user)
    had = db.get(MessageReaction, (msg.id, user.id, data.emoji))
    if had:
        db.delete(had)
    else:
        db.add(MessageReaction(message_id=msg.id, user_id=user.id, emoji=data.emoji))
    return _changed(request, db, msg, user)


@router.put("/messages/{message_id}/pin", response_model=MessageOut, dependencies=authed)
def pin(message_id: int, data: PinIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    msg = _live_message(db, message_id, user)
    msg.pinned_at = utcnow() if data.pinned else None
    return _changed(request, db, msg, user)


@router.get("/conversations/{conv_id}/pinned", response_model=list[MessageOut], dependencies=authed)
def pinned_messages(conv_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _member_or_404(db, conv_id, user)
    msgs = db.scalars(select(Message).where(Message.conversation_id == conv_id, Message.pinned_at.is_not(None), Message.deleted_at.is_(None)).order_by(Message.pinned_at.desc()).limit(50)).all()
    return [_message_out(m, hub(request), me_id=user.id) for m in msgs]


def _own_message(db: Session, message_id: int, user: User) -> Message:
    msg = db.get(Message, message_id)
    if msg is None:
        raise HTTPException(404, "message not found")
    _member_or_404(db, msg.conversation_id, user)
    if msg.author_id != user.id or msg.kind == "system":
        raise HTTPException(403, "you can only change your own messages")
    if msg.deleted_at:
        raise HTTPException(409, "message was deleted")
    return msg


@router.patch("/messages/{message_id}", response_model=MessageOut, dependencies=authed)
def edit_message(message_id: int, data: EditIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    msg = _own_message(db, message_id, user)
    if not data.body.strip() and not msg.attachments:
        raise HTTPException(422, "empty message")
    msg.body, msg.edited_at = data.body, utcnow()
    db.commit()
    c = db.get(Conversation, msg.conversation_id)
    _publish_message(request, db, c, msg, "message_updated")
    return _message_out(msg, hub(request), _reply_map(db, [msg]), me_id=user.id)


@router.delete("/messages/{message_id}", status_code=204, dependencies=authed)
def delete_message(message_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    msg = _own_message(db, message_id, user)
    msg.deleted_at = utcnow()
    db.commit()
    _publish_message(request, db, db.get(Conversation, msg.conversation_id), msg, "message_updated")


@router.post("/conversations/{conv_id}/read", status_code=204, dependencies=authed)
def mark_read(conv_id: int, data: ReadIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = _member_or_404(db, conv_id, user)
    if data.message_id > m.last_read_id:
        m.last_read_id = data.message_id
        db.execute(update(Notification).where(Notification.user_id == user.id, Notification.kind == "chat.mention", Notification.read_at.is_(None),
                                              Notification.link.like(f"/chat/{conv_id}?%")).values(read_at=utcnow()))
        db.commit()
        hub(request).publish([user.id], {"type": "read", "conversation_id": conv_id})


@router.post("/messages/{message_id}/comments", response_model=MessageOut, status_code=201, dependencies=authed)
def comment_line(message_id: int, data: LineCommentIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Comment a line of a code message, or of a shared text/code file (attachment_id)."""
    msg = db.get(Message, message_id)
    if msg is None:
        raise HTTPException(404, "message not found")
    _member_or_404(db, msg.conversation_id, user)
    if msg.deleted_at:
        raise HTTPException(409, "message was deleted")
    if data.attachment_id is None:
        if msg.kind != "code":
            raise HTTPException(422, "only code can be commented line by line")
        if data.line > msg.body.count("\n") + 1:
            raise HTTPException(422, "line out of range")
    elif not any(a.id == data.attachment_id for a in msg.attachments):
        raise HTTPException(422, "attachment is not in this message")
    msg.comments.append(LineComment(attachment_id=data.attachment_id, line=data.line, author_id=user.id, body=data.body))
    db.commit()
    db.refresh(msg)
    _publish_message(request, db, db.get(Conversation, msg.conversation_id), msg, "message_updated")
    return _message_out(msg, hub(request), _reply_map(db, [msg]), me_id=user.id)


@router.delete("/comments/{comment_id}", status_code=204, dependencies=authed)
def delete_comment(comment_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cm = db.get(LineComment, comment_id)
    if cm is None:
        raise HTTPException(404, "comment not found")
    if cm.author_id != user.id:
        raise HTTPException(403, "you can only delete your own comments")
    msg = cm.message
    db.delete(cm)
    db.commit()
    db.refresh(msg)
    _publish_message(request, db, db.get(Conversation, msg.conversation_id), msg, "message_updated")


# ---------------------------------------------------------------- files


def _attachment(db: Session, att_id: int, user: User) -> MessageAttachment:
    a = db.get(MessageAttachment, att_id)
    if a is None or a.message.deleted_at:
        raise HTTPException(404, "file not found")
    _member_or_404(db, a.message.conversation_id, user)
    return a


SAFE_INLINE = ("image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf", "text/plain", *rich.AUDIO_TYPES)


@router.get("/attachments/{att_id}", dependencies=authed)
def download_attachment(
    att_id: int, inline: bool = False, user: User = Depends(current_user),
    db: Session = Depends(get_db), settings: Settings = Depends(get_settings),
):
    a = _attachment(db, att_id, user)
    path = storage.path_for(settings.attachments_dir, a.sha256)
    if not path.exists():
        raise HTTPException(410, "file is missing from storage")
    # only render known-safe types in the browser (an uploaded .html/.svg could run scripts)
    show = inline and a.media_type.split(";")[0] in SAFE_INLINE
    return FileResponse(
        path, media_type=a.media_type if show else "application/octet-stream",
        filename=a.filename, content_disposition_type="inline" if show else "attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/attachments/{att_id}/text", dependencies=authed)
def attachment_text(att_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Contents of a text/code file, to show it highlighted and comment on lines."""
    a = _attachment(db, att_id, user)
    path = storage.path_for(settings.attachments_dir, a.sha256)
    raw = path.read_bytes()[:TEXT_PREVIEW_LIMIT]
    if b"\x00" in raw[:8192]:
        raise HTTPException(415, "not a text file")
    for enc in ("utf-8", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return {"text": text, "truncated": a.size > TEXT_PREVIEW_LIMIT}


EXT = {"python": "py", "c": "c", "cpp": "cpp", "fortran": "f90", "julia": "jl", "matlab": "m", "latex": "tex",
       "bash": "sh", "javascript": "js", "typescript": "ts", "rust": "rs", "go": "go", "r": "R", "java": "java",
       "json": "json", "yaml": "yaml", "ini": "ini", "plaintext": "txt", "makefile": "mk", "cmake": "cmake"}


@router.get("/messages/{message_id}/download", dependencies=authed)
def download_code(message_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    msg = db.get(Message, message_id)
    if msg is None or msg.kind != "code" or msg.deleted_at:
        raise HTTPException(404, "code not found")
    _member_or_404(db, msg.conversation_id, user)
    name = msg.code_filename or f"codigo-{msg.id}.{EXT.get(msg.code_language, 'txt')}"
    return Response(msg.body.encode(), media_type="application/octet-stream",
                    headers={"Content-Disposition": attachment_header(name)})


# ---------------------------------------------------------------- settings


SETTING_FIELDS = ("email_mode", "layout", "accent", "wallpaper", "wallpaper_dim", "font_size")
SETTING_DEFAULTS = {"email_mode": "offline", "layout": "bubbles", "accent": "indigo", "wallpaper": "default",
                    "wallpaper_dim": 0, "font_size": 15}


def _check_wallpaper(db: Session, user: User, value: str) -> str:
    if value in WALLPAPERS:
        return value
    if value.startswith("img:") and value[4:].isdigit():
        img = db.get(UserImage, int(value[4:]))
        if img and img.user_id == user.id:
            return value
    raise HTTPException(422, "unknown wallpaper")


@router.get("/settings", dependencies=authed)
def get_chat_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(ChatSettings, user.id)
    return {k: getattr(s, k) for k in SETTING_FIELDS} if s else dict(SETTING_DEFAULTS)


@router.put("/settings", dependencies=authed)
def put_chat_settings(data: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(ChatSettings, user.id)
    if s is None:
        s = ChatSettings(user_id=user.id, **SETTING_DEFAULTS)
        db.add(s)
    changes = data.model_dump(exclude_none=True)
    if "accent" in changes and changes["accent"] not in ACCENTS:
        raise HTTPException(422, "unknown color")
    if "wallpaper" in changes:
        changes["wallpaper"] = _check_wallpaper(db, user, changes["wallpaper"])
    for k, v in changes.items():
        setattr(s, k, v)
    db.commit()
    return {k: getattr(s, k) for k in SETTING_FIELDS}


@router.post("/wallpapers", status_code=201, dependencies=authed)
def upload_wallpaper(file: UploadFile, user: User = Depends(current_user), db: Session = Depends(get_db),
                     settings: Settings = Depends(get_settings)):
    """My own background picture for conversations (only I can see it)."""
    from ..stickers.api import sniff

    data = file.file.read(15 * 1024 * 1024 + 1)
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, "image larger than 15 MB")
    found = sniff(data)
    if found is None or not found[1].startswith("image/"):
        raise HTTPException(415, "use a PNG, JPEG, WebP or GIF image")
    import io as _io

    sha, _ = storage.store(settings.attachments_dir, _io.BytesIO(data))
    img = UserImage(user_id=user.id, sha256=sha, media_type=found[1])
    db.add(img)
    db.commit()
    return {"value": f"img:{img.id}", "url": f"/api/chat/wallpapers/{img.id}"}


@router.get("/wallpapers/{image_id}", dependencies=authed)
def wallpaper_file(image_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    img = db.get(UserImage, image_id)
    if img is None or img.user_id != user.id:
        raise HTTPException(404, "image not found")
    from ..stickers.api import serve

    return serve(settings, img.sha256, img.media_type)


# ---------------------------------------------------------------- stickers in messages


def _sticker_meta(db: Session, user: User, raw: str) -> dict:
    from ..stickers.models import Sticker

    try:
        sticker_id = int(json.loads(raw or "{}")["sticker_id"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(422, "invalid sticker") from None
    st = db.get(Sticker, sticker_id)
    if st is None or not (st.pack.owner_id == user.id or st.pack.shared):
        raise HTTPException(404, "sticker not found")
    # copy what's needed so the message survives the pack being deleted
    return {"sticker_id": st.id, "sha256": st.sha256, "media_type": st.media_type, "kind": st.kind, "name": st.name}


@router.get("/messages/{message_id}/sticker", dependencies=authed)
def message_sticker(message_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                    settings: Settings = Depends(get_settings)):
    msg = db.get(Message, message_id)
    if msg is None or msg.kind != "sticker" or msg.deleted_at:
        raise HTTPException(404, "sticker not found")
    _member_or_404(db, msg.conversation_id, user)
    from ..stickers.api import serve

    return serve(settings, msg.meta["sha256"], msg.meta["media_type"])


# ---------------------------------------------------------------- real time


@router.websocket("/ws")
async def chat_socket(ws: WebSocket):
    """Pushes chat events to the browser. Authenticated by the session cookie."""
    token = ws.cookies.get(COOKIE)
    with ws.app.state.sessionmaker() as db:
        user = user_for_token(db, token) if token else None
        user_id = user.id if user else None
    if user_id is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    h = ws.app.state.chat_hub
    q = h.connect(user_id)
    async def pump():
        while True:
            await ws.send_json(await q.get())

    sender = asyncio.create_task(pump())
    try:
        while True:  # we only listen for close / pings from the client
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        sender.cancel()
        h.disconnect(user_id, q)


# ---------------------------------------------------------------- polls & events


def _rich_message(db: Session, message_id: int, user: User, kind: str) -> Message:
    msg = db.get(Message, message_id)
    if msg is None or msg.kind != kind or msg.deleted_at:
        raise HTTPException(404, f"{kind} not found")
    _member_or_404(db, msg.conversation_id, user)
    return msg


@router.post("/messages/{message_id}/vote", response_model=MessageOut, dependencies=authed)
def vote(message_id: int, data: VoteIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Replace my votes in a poll (empty list = withdraw)."""
    msg = _rich_message(db, message_id, user, "poll")
    meta = msg.meta or {}
    if rich.poll_closed(meta):
        raise HTTPException(409, "poll is closed")
    valid = {o["id"] for o in meta.get("options", [])}
    chosen = set(data.option_ids)
    if not chosen <= valid:
        raise HTTPException(422, "unknown option")
    if len(chosen) > 1 and not meta.get("multiple"):
        raise HTTPException(422, "this poll allows a single choice")
    for v in [v for v in msg.votes if v.user_id == user.id]:
        msg.votes.remove(v)
    for oid in sorted(chosen):
        msg.votes.append(PollVote(user_id=user.id, option_id=oid))
    db.commit()
    db.refresh(msg)
    _publish_message(request, db, db.get(Conversation, msg.conversation_id), msg, "message_updated")
    return _message_out(msg, hub(request), _reply_map(db, [msg]), me_id=user.id)


@router.post("/messages/{message_id}/close", response_model=MessageOut, dependencies=authed)
def close_poll(message_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    msg = _rich_message(db, message_id, user, "poll")
    if msg.author_id != user.id:
        raise HTTPException(403, "only who created the poll can close it")
    msg.meta = {**(msg.meta or {}), "closed": True}  # reassign so the JSON change is saved
    db.commit()
    db.refresh(msg)
    _publish_message(request, db, db.get(Conversation, msg.conversation_id), msg, "message_updated")
    return _message_out(msg, hub(request), _reply_map(db, [msg]), me_id=user.id)


@router.post("/messages/{message_id}/rsvp", response_model=MessageOut, dependencies=authed)
def rsvp(message_id: int, data: RsvpIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Going / maybe / not going (null clears). Yes and maybe show up in my calendar feed."""
    msg = _rich_message(db, message_id, user, "event")
    mine = next((r for r in msg.rsvps if r.user_id == user.id), None)
    if data.status is None:
        if mine:
            msg.rsvps.remove(mine)
    elif mine:
        mine.status, mine.updated_at = data.status, utcnow()
    else:
        msg.rsvps.append(EventRsvp(user_id=user.id, status=data.status))
    db.commit()
    db.refresh(msg)
    _publish_message(request, db, db.get(Conversation, msg.conversation_id), msg, "message_updated")
    return _message_out(msg, hub(request), _reply_map(db, [msg]), me_id=user.id)


@router.get("/messages/{message_id}/event.ics", dependencies=authed)
def event_ics(message_id: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The event as a calendar file — opens in Apple Calendar, Outlook, Thunderbird, phones…"""
    msg = _rich_message(db, message_id, user, "event")
    from urllib.parse import urlsplit

    host = urlsplit(settings.public_url).hostname or "quanta"
    safe = "".join(ch for ch in msg.meta["title"] if ch.isalnum() or ch in " -_")[:60].strip() or "evento"
    return Response(rich.event_ics(msg, host, settings.public_url), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": attachment_header(f"{safe}.ics")})

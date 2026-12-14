import re
import secrets
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import Settings
from .deps import COOKIE, audit, current_user, get_db, get_settings, require
from ..db import utcnow
from . import crypto, twofactor
from .models import CalendarToken, Notification, User
from .security import (
    MIN_PASSWORD,
    create_session,
    end_all_sessions,
    end_session,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api")

Role = Literal["admin", "manager", "member", "guest"]
Locale = Literal["pt-BR", "en"]
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    full_name: str
    email: str
    role: Role
    locale: Locale
    active: bool
    totp_enabled: bool = False


class UserCreate(BaseModel):
    username: str
    password: str = Field(min_length=MIN_PASSWORD, max_length=256)
    full_name: str = Field("", max_length=200)
    email: str = Field("", max_length=254)
    role: Role = "member"
    locale: Locale = "pt-BR"

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        v = v.strip().lower()
        if not USERNAME_RE.match(v):
            raise ValueError("2–64 chars: lowercase letters, digits, '.', '_' or '-'")
        return v


class UserAdminUpdate(BaseModel):
    full_name: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=254)
    role: Role | None = None
    active: bool | None = None
    password: str | None = Field(None, min_length=MIN_PASSWORD, max_length=256)


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=254)
    locale: Locale | None = None


class PasswordChange(BaseModel):
    current: str
    new: str = Field(min_length=MIN_PASSWORD, max_length=256)


class LoginIn(BaseModel):
    username: str
    password: str
    code: str = Field("", max_length=40)  # 6-digit code from the authenticator app, or a recovery code


def _set_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def _create_user(db: Session, data: UserCreate) -> User:
    if db.scalar(select(User).where(User.username == data.username)):
        raise HTTPException(409, "username already taken")
    user = User(**data.model_dump(exclude={"password"}), password_hash=hash_password(data.password))
    db.add(user)
    db.flush()
    return user


# ---------------------------------------------------------------- auth


@router.get("/auth/status")
def auth_status(db: Session = Depends(get_db)):
    """Lets the UI know whether first-run setup is needed."""
    local = select(func.count()).select_from(User).where(User.peer_id.is_(None))
    return {"needs_setup": db.scalar(local) == 0}


@router.post("/auth/setup", response_model=UserOut, status_code=201)
def first_run_setup(
    data: UserCreate,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Create the first admin. Only works while the database has no users."""
    if db.scalar(select(func.count()).select_from(User)):
        raise HTTPException(403, "setup already done")
    user = _create_user(db, data.model_copy(update={"role": "admin"}))
    audit(db, user, "user.setup", user)
    token = create_session(db, user, settings.session_days, request.headers.get("user-agent", ""))
    db.commit()
    _set_cookie(response, token, settings)
    return user


@router.post("/auth/login", response_model=UserOut)
def login(
    data: LoginIn,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    username = data.username.strip().lower()
    ip = request.client.host if request.client else "?"
    if wait := twofactor.blocked_for(username, ip):
        raise HTTPException(429, f"muitas tentativas erradas: tente de novo em {max(1, round(wait / 60))} min")
    user = db.scalar(select(User).where(User.username == username))
    if not verify_password(user, data.password):
        twofactor.failed(username, ip)
        raise HTTPException(401, "invalid username or password")
    if user.totp_enabled:
        if not data.code.strip():
            raise HTTPException(401, "totp_required")  # the login page then asks for the code
        if not twofactor.check_second_factor(settings, user, data.code):
            twofactor.failed(username, ip)
            audit(db, user, "user.login_bad_code", user)
            db.commit()
            raise HTTPException(401, "código inválido")
    twofactor.succeeded(username)
    token = create_session(db, user, settings.session_days, request.headers.get("user-agent", ""))
    audit(db, user, "user.login", user)
    db.commit()
    _set_cookie(response, token, settings)
    return user


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    if token := request.cookies.get(COOKIE):
        end_session(db, token)
        db.commit()
    response.delete_cookie(COOKIE, path="/")


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.patch("/auth/me", response_model=UserOut)
def update_profile(
    data: ProfileUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(user, k, v)
    db.commit()
    return user


@router.post("/auth/password", status_code=204)
def change_password(
    data: PasswordChange,
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    user = db.get(User, user.id)
    if not verify_password(user, data.current):
        raise HTTPException(400, "current password is wrong")
    user.password_hash = hash_password(data.new)
    end_all_sessions(db, user.id)  # log out everywhere else
    token = create_session(db, user, settings.session_days, request.headers.get("user-agent", ""))
    audit(db, user, "user.password_change", user)
    db.commit()
    _set_cookie(response, token, settings)


# ---------------------------------------------------------------- users


@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(current_user), db: Session = Depends(get_db)):
    # people from partner servers are not local accounts
    return db.scalars(select(User).where(User.peer_id.is_(None)).order_by(User.username)).all()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    data: UserCreate, admin: User = Depends(require("admin")), db: Session = Depends(get_db)
):
    user = _create_user(db, data)
    audit(db, admin, "user.create", user, role=user.role)
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def admin_update_user(
    user_id: int,
    data: UserAdminUpdate,
    admin: User = Depends(require("admin")),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "user not found")
    changes = data.model_dump(exclude_none=True)
    if user.id == admin.id and (changes.get("role", "admin") != "admin" or changes.get("active") is False):
        raise HTTPException(400, "you cannot demote or deactivate yourself")
    if password := changes.pop("password", None):
        user.password_hash = hash_password(password)
        end_all_sessions(db, user.id)
    if changes.get("active") is False:
        end_all_sessions(db, user.id)
    for k, v in changes.items():
        setattr(user, k, v)
    audit(db, admin, "user.update", user, fields=sorted(data.model_dump(exclude_none=True)))
    db.commit()
    return user


# ---------------------------------------------------------------- two-factor login


class CodeIn(BaseModel):
    code: str = Field(max_length=40)


class PasswordIn(BaseModel):
    password: str


@router.post("/auth/2fa/setup")
def totp_setup(user: User = Depends(current_user), db: Session = Depends(get_db),
               settings: Settings = Depends(get_settings)):
    """Step 1: a new secret for the authenticator app (QR code). Only turned on after a correct code."""
    if user.totp_enabled:
        raise HTTPException(409, "a verificação em duas etapas já está ligada")
    secret = twofactor.new_secret()
    user.totp_secret = crypto.encrypt(settings, secret)
    db.commit()
    return {"secret": secret, "uri": twofactor.uri(secret, user)}


@router.post("/auth/2fa/enable")
def totp_enable(data: CodeIn, user: User = Depends(current_user), db: Session = Depends(get_db),
                settings: Settings = Depends(get_settings)):
    """Step 2: the first code from the app proves it was set up right. Returns the recovery codes (shown once)."""
    if user.totp_enabled:
        raise HTTPException(409, "a verificação em duas etapas já está ligada")
    if not twofactor.code_ok(twofactor.secret_of(settings, user), data.code):
        raise HTTPException(400, "código inválido: confira a hora do celular e digite o código atual")
    plain, hashed = twofactor.new_recovery_codes()
    user.totp_enabled, user.recovery_codes = True, hashed
    audit(db, user, "user.2fa_on", user)
    db.commit()
    return {"recovery_codes": plain}


@router.post("/auth/2fa/disable", status_code=204)
def totp_disable(data: PasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(user, data.password):
        raise HTTPException(403, "senha errada")
    user.totp_enabled, user.totp_secret, user.recovery_codes = False, "", []
    audit(db, user, "user.2fa_off", user)
    db.commit()


@router.post("/users/{user_id}/2fa/reset", status_code=204)
def totp_reset(user_id: int, admin: User = Depends(require("admin")), db: Session = Depends(get_db)):
    """For someone who lost the phone and the recovery codes."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "user not found")
    user.totp_enabled, user.totp_secret, user.recovery_codes = False, "", []
    end_all_sessions(db, user.id)
    audit(db, admin, "user.2fa_reset", user)
    db.commit()


# ---------------------------------------------------------------- backups (admin)


@router.get("/admin/backups")
def get_backups(_: User = Depends(require("admin")), settings: Settings = Depends(get_settings)):
    from . import backup
    import os as _os

    sqlite = settings.database_url.startswith("sqlite:///")
    return {"backups": backup.list_backups(settings) if sqlite else [], "sqlite": sqlite,
            "folder": str(backup.backups_dir(settings)),
            "every_hours": float(_os.environ.get("QUANTA_BACKUP_HOURS", "24")),
            "keep": int(_os.environ.get("QUANTA_BACKUP_KEEP", "7"))}


@router.post("/admin/backups", status_code=201)
def create_backup(admin: User = Depends(require("admin")), db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings)):
    from . import backup

    try:
        p = backup.make_backup(settings)
    except backup.BackupError as e:
        raise HTTPException(400, str(e)) from e
    audit(db, admin, "backup.create", None, file=p.name)
    db.commit()
    return {"name": p.name, "size": p.stat().st_size}


@router.get("/admin/backups/{name}")
def download_backup(name: str, admin: User = Depends(require("admin")), db: Session = Depends(get_db),
                    settings: Settings = Depends(get_settings)):
    from fastapi.responses import FileResponse

    from . import backup

    try:
        p = backup.backup_file(settings, name)
    except backup.BackupError as e:
        raise HTTPException(404, str(e)) from e
    audit(db, admin, "backup.download", None, file=name)
    db.commit()
    return FileResponse(p, media_type="application/zip", filename=name)


@router.delete("/admin/backups/{name}", status_code=204)
def delete_backup(name: str, admin: User = Depends(require("admin")), db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings)):
    from . import backup

    try:
        backup.backup_file(settings, name).unlink()
    except backup.BackupError as e:
        raise HTTPException(404, str(e)) from e
    audit(db, admin, "backup.delete", None, file=name)
    db.commit()


# ---------------------------------------------------------------- notifications


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    params: dict
    link: str
    created_at: datetime
    read_at: datetime | None


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    unread: bool = False,
    limit: int = 50,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    return db.scalars(stmt.order_by(Notification.id.desc()).limit(min(limit, 200))).all()


@router.get("/notifications/phone")
def for_the_phone(after: int = -1, after_message: int = -1, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """What the Android app shows while closed (mobile/android/.../Bells.java): what came after the last ones it saw and wasn't read yet.
    Without `after` it only learns where to start, so the old ones don't all ring on the first day."""
    from ..chat.models import Conversation, ConversationMember, Message
    from .notify import render

    stmt = select(Notification).where(Notification.user_id == user.id)
    last = db.scalar(select(func.max(Notification.id)).where(Notification.user_id == user.id)) or 0
    items = []
    if after >= 0:
        for n in db.scalars(stmt.where(Notification.id > after, Notification.read_at.is_(None)).order_by(Notification.id.desc()).limit(8)):
            title, text = render(n, user, settings)
            if n.kind == "chat.mention":
                text = str(n.params.get("where", ""))
            items.append({"id": n.id, "title": title, "text": text, "link": n.link})
    called = {i["link"].split("?")[0] for i in items}
    # one line for each conversation; the text of the messages stays in the app, out of the locked screen
    rows = db.execute(
        select(Conversation, func.count(Message.id), func.max(Message.id))
        .join(ConversationMember, ConversationMember.conversation_id == Conversation.id).join(Message, Message.conversation_id == Conversation.id)
        .where(ConversationMember.user_id == user.id, ConversationMember.muted.is_(False), Message.id > ConversationMember.last_read_id, Message.author_id != user.id,
               Message.kind != "system", Message.deleted_at.is_(None))
        .group_by(Conversation.id)).all()
    last_message, pt, chats = max([after_message, *(r[2] for r in rows)]), user.locale == "pt-BR", []
    if after_message >= 0:
        for c, n, newest in rows:
            if newest > after_message and f"/chat/{c.id}" not in called:
                title = c.title if c.kind == "group" else next((m.user.display_name for m in c.members if m.user_id != user.id), "Quanta")
                chats.append({"id": c.id, "title": title, "text": ("1 mensagem nova" if n == 1 else f"{n} mensagens novas") if pt else ("1 new message" if n == 1 else f"{n} new messages"), "link": f"/chat/{c.id}"})
    return {"last": last, "last_message": max(last_message, 0), "items": items[::-1], "chats": chats}


@router.get("/notifications/unread-count")
def unread_count(user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
    )
    return {"count": n}


class MarkReadIn(BaseModel):
    ids: list[int] = []


@router.post("/notifications/read", status_code=204)
def mark_read(
    data: MarkReadIn, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    """Mark the given notifications (or all, when no ids are sent) as read."""
    stmt = (
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    if data.ids:
        stmt = stmt.where(Notification.id.in_(data.ids))
    db.execute(stmt)
    db.commit()


# ---------------------------------------------------------------- calendar feed token


def _calendar_url(settings: Settings, token: str) -> str:
    return f"{settings.public_url}/api/calendar/{token}.ics"


@router.get("/calendar-link")
def calendar_link(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Personal iCal URL (created on first use). Paste it in Google Calendar / Outlook."""
    row = db.get(CalendarToken, user.id)
    if row is None:
        row = CalendarToken(user_id=user.id, token=secrets.token_urlsafe(24))
        db.add(row)
        db.commit()
    return {"url": _calendar_url(settings, row.token)}


@router.post("/calendar-link/reset")
def reset_calendar_link(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """New secret URL; the old one stops working (use if it leaked)."""
    row = db.get(CalendarToken, user.id)
    token = secrets.token_urlsafe(24)
    if row is None:
        db.add(CalendarToken(user_id=user.id, token=token))
    else:
        row.token = token
    db.commit()
    return {"url": _calendar_url(settings, token)}

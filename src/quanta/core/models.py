from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base, utcnow

# admin: everything, incl. users. manager: lab technician / lab manager (equipment,
# inventory, approvals). member: researcher/student. guest: read-only.
ROLES = ("admin", "manager", "member", "guest")
LOCALES = ("pt-BR", "en")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="member")
    locale: Mapped[str] = mapped_column(String(8), default="pt-BR")
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # Set for "shadow" users that represent a person from a partner server. They can't log
    # in here; they exist so bookings from partners reuse the normal approval flow.
    peer_id: Mapped[int | None] = mapped_column(ForeignKey("peers.id", ondelete="SET NULL"))
    remote_username: Mapped[str] = mapped_column(String(64), default="")
    # two-factor login (core/twofactor.py): secret encrypted with the server key; recovery codes as SHA-256 hashes
    totp_secret: Mapped[str] = mapped_column(String(300), default="")
    totp_enabled: Mapped[bool] = mapped_column(default=False)
    recovery_codes: Mapped[list] = mapped_column(JSON, default=list)

    @property
    def is_remote(self) -> bool:
        return self.peer_id is not None

    @property
    def display_name(self) -> str:
        return self.full_name or self.username

    def can(self, role: str) -> bool:
        """True if the user's role is at least `role`."""
        return ROLES.index(self.role) <= ROLES.index(role)


class AuthSession(Base):
    """Login session. Only a SHA-256 of the cookie token is stored."""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    user_agent: Mapped[str] = mapped_column(String(300), default="")

    user: Mapped[User] = relationship()


class Notification(Base):
    """In-app notification; also e-mailed when SMTP is configured."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(64))
    # i18n key + params, so each user sees it in their own language
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    link: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    read_at: Mapped[datetime | None]
    emailed_at: Mapped[datetime | None]


class CalendarToken(Base):
    """Secret token for a user's read-only iCal feed (Google Calendar, Outlook, phones)."""

    __tablename__ = "calendar_tokens"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AuditLog(Base):
    """Who did what, when. Written by every module for important actions."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(64))
    object_type: Mapped[str] = mapped_column(String(64), default="")
    object_id: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)

"""FastAPI dependencies shared by all modules."""

from collections.abc import Callable

from fastapi import BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..config import Settings
from .models import AuditLog, User
from .security import user_for_token

COOKIE = "quanta_session"


def get_db(request: Request):
    with request.app.state.sessionmaker() as db:
        yield db


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    user = user_for_token(db, token) if token else None
    if user is None:
        raise HTTPException(401, "not authenticated")
    return user


def require(role: str) -> Callable[..., User]:
    """Dependency: the current user must have at least `role` (admin > manager > member > guest)."""

    def _dep(user: User = Depends(current_user)) -> User:
        if not user.can(role):
            raise HTTPException(403, "insufficient permissions")
        return user

    return _dep


def audit(db: Session, user: User | None, action: str, obj=None, **details) -> None:
    db.add(
        AuditLog(
            user_id=user.id if user else None,
            action=action,
            object_type=type(obj).__name__ if obj is not None else "",
            object_id=str(getattr(obj, "id", "") or ""),
            details=details,
        )
    )


def send_notifications_later(request: Request, background: BackgroundTasks) -> None:
    """Call after committing notifications: e-mails go out once the response is sent."""
    from .notify import deliver_pending_emails

    background.add_task(
        deliver_pending_emails, request.app.state.sessionmaker, request.app.state.settings
    )

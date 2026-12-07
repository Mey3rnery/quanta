import hashlib
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import utcnow
from .models import AuthSession, User

_hasher = PasswordHasher()
# Used to spend the same time verifying when the user doesn't exist (no username probing).
_DUMMY_HASH = _hasher.hash("not-a-real-password")

MIN_PASSWORD = 8


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(user: User | None, password: str) -> bool:
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return user is not None and user.active and user.peer_id is None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, days: int, user_agent: str = "") -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        AuthSession(
            token_hash=_hash_token(token),
            user_id=user.id,
            expires_at=utcnow() + timedelta(days=days),
            user_agent=user_agent[:300],
        )
    )
    # opportunistic cleanup of expired sessions
    db.execute(delete(AuthSession).where(AuthSession.expires_at < utcnow()))
    return token


def user_for_token(db: Session, token: str) -> User | None:
    s = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(token)))
    if s is None or s.expires_at < utcnow() or not s.user.active:
        return None
    return s.user


def end_session(db: Session, token: str) -> None:
    db.execute(delete(AuthSession).where(AuthSession.token_hash == _hash_token(token)))


def end_all_sessions(db: Session, user_id: int) -> None:
    db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from .deps import COOKIE, audit, current_user, get_db, get_settings, require
from .models import User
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
    return {"needs_setup": db.scalar(select(func.count()).select_from(User)) == 0}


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
    user = db.scalar(select(User).where(User.username == data.username.strip().lower()))
    if not verify_password(user, data.password):
        raise HTTPException(401, "invalid username or password")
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
    return db.scalars(select(User).order_by(User.username)).all()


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

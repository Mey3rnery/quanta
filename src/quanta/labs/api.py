from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db, require
from ..core.models import User
from .models import Lab, LabMembership

router = APIRouter(prefix="/api/labs", dependencies=[Depends(current_user)])

LabRole = Literal["head", "technician", "member"]


class LabIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=32)
    description: str = ""
    location: str = Field("", max_length=200)
    email: str = Field("", max_length=254)

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        return v.strip().upper()


class MemberOut(BaseModel):
    user_id: int
    username: str
    name: str
    email: str
    role: LabRole


class LabOut(LabIn):
    id: int
    members: list[MemberOut]
    my_role: LabRole | None


class MemberIn(BaseModel):
    user_id: int
    role: LabRole = "member"


def lab_role(lab: Lab, user: User) -> str | None:
    return next((m.role for m in lab.memberships if m.user_id == user.id), None)


def can_manage_lab(lab: Lab, user: User) -> bool:
    return user.can("admin") or lab_role(lab, user) == "head"


def is_lab_staff(lab: Lab, user: User) -> bool:
    """Head or technician of the lab (or a global admin)."""
    return user.can("admin") or lab_role(lab, user) in ("head", "technician")


def _out(lab: Lab, user: User) -> LabOut:
    order = {"head": 0, "technician": 1, "member": 2}
    members = sorted(lab.memberships, key=lambda m: (order[m.role], m.user.display_name.lower()))
    return LabOut(
        id=lab.id,
        name=lab.name,
        code=lab.code,
        description=lab.description,
        location=lab.location,
        email=lab.email,
        my_role=lab_role(lab, user),
        members=[
            MemberOut(
                user_id=m.user_id,
                username=m.user.username,
                name=m.user.display_name,
                email=m.user.email,
                role=m.role,
            )
            for m in members
        ],
    )


def _lab_or_404(db: Session, lab_id: int) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(404, "lab not found")
    return lab


def _check_unique(db: Session, data: LabIn, exclude_id: int | None = None) -> None:
    for field in ("name", "code"):
        other = db.scalar(select(Lab).where(getattr(Lab, field) == getattr(data, field)))
        if other and other.id != exclude_id:
            raise HTTPException(409, f"a lab with this {field} already exists")


@router.get("", response_model=list[LabOut])
def list_labs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [_out(lab, user) for lab in db.scalars(select(Lab).order_by(Lab.name))]


@router.get("/{lab_id}", response_model=LabOut)
def get_lab(lab_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _out(_lab_or_404(db, lab_id), user)


@router.post("", response_model=LabOut, status_code=201)
def create_lab(data: LabIn, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    _check_unique(db, data)
    lab = Lab(**data.model_dump())
    db.add(lab)
    db.flush()
    audit(db, user, "lab.create", lab)
    db.commit()
    return _out(lab, user)


@router.put("/{lab_id}", response_model=LabOut)
def update_lab(
    lab_id: int, data: LabIn, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    lab = _lab_or_404(db, lab_id)
    if not can_manage_lab(lab, user):
        raise HTTPException(403, "only the lab head or an admin can edit the lab")
    _check_unique(db, data, exclude_id=lab.id)
    for k, v in data.model_dump().items():
        setattr(lab, k, v)
    audit(db, user, "lab.update", lab)
    db.commit()
    return _out(lab, user)


@router.put("/{lab_id}/members", response_model=LabOut)
def set_member(
    lab_id: int, data: MemberIn, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    """Add a user to the lab or change their role in it."""
    lab = _lab_or_404(db, lab_id)
    if not can_manage_lab(lab, user):
        raise HTTPException(403, "only the lab head or an admin can manage members")
    target = db.get(User, data.user_id)
    if target is None:
        raise HTTPException(404, "user not found")
    membership = next((m for m in lab.memberships if m.user_id == target.id), None)
    if membership and membership.role == "head" and data.role != "head":
        _ensure_other_head(lab, target, user)
    if membership is None:
        lab.memberships.append(LabMembership(user=target, role=data.role))
    else:
        membership.role = data.role
    audit(db, user, "lab.member_set", lab, user_id=target.id, role=data.role)
    db.commit()
    db.refresh(lab)
    return _out(lab, user)


@router.delete("/{lab_id}/members/{user_id}", response_model=LabOut)
def remove_member(
    lab_id: int, user_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    lab = _lab_or_404(db, lab_id)
    if not can_manage_lab(lab, user):
        raise HTTPException(403, "only the lab head or an admin can manage members")
    membership = next((m for m in lab.memberships if m.user_id == user_id), None)
    if membership is None:
        raise HTTPException(404, "not a member")
    if membership.role == "head":
        _ensure_other_head(lab, membership.user, user)
    lab.memberships.remove(membership)
    audit(db, user, "lab.member_remove", lab, user_id=user_id)
    db.commit()
    db.refresh(lab)
    return _out(lab, user)


def _ensure_other_head(lab: Lab, leaving: User, actor: User) -> None:
    """A lab must keep a head, unless an admin is doing the change."""
    others = [m for m in lab.memberships if m.role == "head" and m.user_id != leaving.id]
    if not others and not actor.can("admin"):
        raise HTTPException(400, "the lab needs at least one head")

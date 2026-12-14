"""Organizing the notebook: the side tree, moving, sharing, favorites, recents, trash, icon and cover.

Nothing here touches the revisions: moving, sharing or trashing a page leaves its hash chain as it was."""

import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db, require
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..labs.models import Lab, LabMembership
from . import access
from .access import EDIT, FULL, NAMES, Pages, access_root, get_entry
from .api import _summary
from .models import Entry, EntryGroupShare, EntryMark, EntryShare, Project, ProjectMember, Revision

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
writer = require("member")

COVER = re.compile(r"c[1-8]|/api/notebook-files/\d+/[0-9a-f]{16}/[\w.%~-]+")


@router.get("/notebook/tree")
def tree(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every page you can see. `parent_id` is null when the page above is not yours to see."""
    pages = Pages(db, user)
    last = select(Revision.entry_id, func.max(Revision.number).label("n")).group_by(Revision.entry_id).subquery()
    titles = dict(db.execute(select(Revision.entry_id, Revision.title).join(
        last, (last.c.entry_id == Revision.entry_id) & (last.c.n == Revision.number))).all())
    marks = db.scalars(select(EntryMark).where(EntryMark.user_id == user.id)).all()
    ids = sorted(pages.level, key=lambda i: (pages.rows[i].position, i))
    return {
        "pages": [{"id": i, "parent_id": pages.parent(i), "title": titles.get(i, ""), "icon": pages.rows[i].icon,
                   "level": NAMES[pages.level[i]], "section": pages.section[i],
                   "mine": pages.rows[i].created_by_id == user.id} for i in ids],
        "favorites": [m.entry_id for m in marks if m.favorite and m.entry_id in pages],
        "recent": [m.entry_id for m in sorted((m for m in marks if m.seen_at and m.entry_id in pages),
                                              key=lambda m: m.seen_at, reverse=True)][:8],
        "trash": len(_trash_tops(db, user)),
    }


# ---------------------------------------------------------------- moving


class MoveIn(BaseModel):
    id: int
    parent_id: int | None = None  # None: outside any page
    after_id: int | None = None  # sibling it goes right after; None: first
    last: bool = False  # or simply at the end
    section: Literal["private", "server"] | None = None  # when dropped on a section of the side bar


@router.post("/notebook/move", status_code=204)
def move(data: MoveIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    e = get_entry(db, user, data.id)
    parent = get_entry(db, user, data.parent_id, EDIT) if data.parent_id is not None else None
    if e.trashed_at is not None:
        raise HTTPException(409, "esta página está na lixeira: restaure antes de mudar")
    moved = data.parent_id != e.parent_id
    if moved or data.section:
        get_entry(db, user, e.id, FULL)
    elif parent is None and e.created_by_id != user.id:
        raise HTTPException(403, "só quem criou a página muda a ordem dela aqui")
    if moved:
        up = parent
        while up is not None:
            if up.id == e.id:
                raise HTTPException(422, "não dá para pôr uma página dentro dela mesma")
            up = db.get(Entry, up.parent_id) if up.parent_id else None
        if parent is None and e.created_by_id != user.id:
            raise HTTPException(403, "só quem criou a página pode tirá-la daqui")
        # inside another page it follows that page's access; outside, it is private again unless told otherwise
        _set_access(db, e, "inherit" if parent else data.section or "private", "view", {})
        e.parent_id = data.parent_id
    elif data.section and parent is None:
        if access_root(db, e).scope != data.section or data.section == "private":
            _set_access(db, e, data.section, e.server_role, {})

    siblings = select(Entry).where(Entry.id != e.id, Entry.trashed_at.is_(None)).order_by(Entry.position, Entry.id)
    siblings = siblings.where(Entry.parent_id == parent.id) if parent else \
        siblings.where(Entry.parent_id.is_(None), Entry.created_by_id == user.id)
    row = list(db.scalars(siblings))
    at = next((i + 1 for i, s in enumerate(row) if s.id == data.after_id), None)
    if at is None:
        at = len(row) if data.last or data.after_id is not None else 0
    row.insert(at, e)
    for i, s in enumerate(row):
        s.position = i
    if moved or data.section:
        audit(db, user, "entry.move", e, parent_id=data.parent_id, scope=e.scope)
    db.commit()


# ---------------------------------------------------------------- sharing


def _set_access(db: Session, e: Entry, scope: str, server_role: str, people: dict[int, str], groups: dict[tuple[str, int], str] | None = None) -> None:
    db.execute(delete(EntryShare).where(EntryShare.entry_id == e.id))
    db.execute(delete(EntryGroupShare).where(EntryGroupShare.entry_id == e.id))
    for (kind, gid), role in (groups or {}).items():
        db.add(EntryGroupShare(entry_id=e.id, role=role, **{f"{kind}_id": gid}))
    e.scope, e.server_role = scope, server_role
    for uid, role in people.items():
        db.add(EntryShare(entry_id=e.id, user_id=uid, role=role))
    db.flush()


def _groups(db: Session, eid: int) -> dict[tuple[str, int], str]:
    return {("lab", g.lab_id) if g.lab_id else ("project", g.project_id): g.role
            for g in db.scalars(select(EntryGroupShare).where(EntryGroupShare.entry_id == eid).order_by(EntryGroupShare.id))}


def _group_people(db: Session, kind: str, gid: int) -> list[User]:
    m = LabMembership if kind == "lab" else ProjectMember
    return list(db.scalars(select(User).join(m, m.user_id == User.id).where(getattr(m, f"{kind}_id") == gid, User.active.is_(True)).order_by(User.username)))


def _in_project(db: Session, p: Project, user: User) -> bool:
    return any(m.user_id == user.id for m in p.team) or access.level(db, user, p.page) > access.NONE


def _group_out(db: Session, user: User, kind: str, gid: int, role: str) -> dict:
    g = db.get(Lab if kind == "lab" else Project, gid)
    name = g.name if kind == "lab" or _in_project(db, g, user) else ""  # a private project keeps its name to itself
    return {"kind": kind, "id": gid, "name": name, "role": role, "n": len(_group_people(db, kind, gid))}


def _person(u: User) -> dict:
    return {"id": u.id, "name": u.display_name, "username": u.username}


@router.get("/entries/{entry_id}/access")
def get_access(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    e = get_entry(db, user, entry_id)
    root = access_root(db, e)
    people = db.execute(select(User, EntryShare.role).join(EntryShare, EntryShare.user_id == User.id)
                        .where(EntryShare.entry_id == root.id).order_by(User.username)).all()
    seen = root.id != e.id and access.level(db, user, root)
    return {
        "scope": root.scope, "server_role": root.server_role, "inherited": root.id != e.id,
        "from": {"id": root.id, "title": root.head.title} if seen else None,
        "has_parent": e.parent_id is not None,
        "owner": _person(root.created_by), "author": _person(e.created_by),
        "people": [{**_person(u), "role": role} for u, role in people],
        "groups": [_group_out(db, user, k, i, role) for (k, i), role in _groups(db, root.id).items()],
        # the teams of the projects this page belongs to also open it
        "teams": [{"id": p.id, "page_id": p.page_id, "name": p.name, "people": [{**_person(m.user), "role": m.role} for m in p.team]}
                  for p in access.projects_over(db, e) if p.team and access.level(db, user, p.page)],
        "can_share": access.level(db, user, e) >= FULL and e.trashed_at is None,
    }


class ShareIn(BaseModel):
    user_id: int
    role: Literal["view", "edit"] = "view"


class GroupIn(BaseModel):
    kind: Literal["lab", "project"]
    id: int
    role: Literal["view", "edit"] = "view"


class AccessIn(BaseModel):
    scope: Literal["inherit", "private", "server"]
    server_role: Literal["view", "edit"] = "view"
    people: list[ShareIn] = Field([], max_length=500)
    groups: list[GroupIn] | None = Field(None, max_length=100)  # None: as they are (a screen from before they existed)


@router.put("/entries/{entry_id}/access", status_code=204)
def set_access(entry_id: int, data: AccessIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    """Replaces who can open the page (and the pages inside it that follow it)."""
    e = get_entry(db, user, entry_id, FULL)
    if data.scope == "inherit" and e.parent_id is None:
        raise HTTPException(422, "esta página não está dentro de outra")
    people = {} if data.scope == "inherit" else {p.user_id: p.role for p in data.people if p.user_id != e.created_by_id}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(people), User.active.is_(True), User.peer_id.is_(None)))}
    if len(users) != len(people):
        raise HTTPException(422, "escolha pessoas ativas deste servidor")
    old = _groups(db, e.id)
    groups = {} if data.scope == "inherit" else old if data.groups is None else {(g.kind, g.id): g.role for g in data.groups}
    for kind, gid in groups.keys() - old.keys():
        g = db.get(Lab if kind == "lab" else Project, gid)
        if g is None or kind == "project" and not _in_project(db, g, user):
            raise HTTPException(422, "escolha laboratórios deste servidor ou projetos de que você participa")
        users |= {u.id: u for u in _group_people(db, kind, gid)}
    had = {uid for uid, u in users.items() if access.level(db, u, e)}
    _set_access(db, e, data.scope, data.server_role, people, groups)
    if access.level(db, user, e) < FULL:  # a page written by someone else, inside yours
        db.rollback()
        raise HTTPException(403, "só quem criou a página pode separar o acesso dela")
    new = [u for uid, u in users.items() if uid not in had and uid != user.id]
    if new:
        notify(db, new, "entry.shared", f"/notebook/entries/{e.id}", title=e.head.title or "Sem título", by=user.display_name)
    audit(db, user, "entry.share", e, scope=data.scope, server_role=data.server_role, people=sorted(people),
          groups=[f"{k}:{i}" for k, i in groups])
    db.commit()


# ---------------------------------------------------------------- icon and cover


class LookIn(BaseModel):
    icon: str = Field("", max_length=16)
    cover: str = Field("", max_length=400)

    @field_validator("cover")
    @classmethod
    def _cover(cls, v: str) -> str:
        if v and not COVER.fullmatch(v):
            raise ValueError("capa inválida")
        return v


@router.put("/entries/{entry_id}/look", status_code=204)
def set_look(entry_id: int, data: LookIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    e = get_entry(db, user, entry_id, EDIT)
    e.icon, e.cover = data.icon, data.cover
    db.commit()


# ---------------------------------------------------------------- favorites and recents


def _mark(db: Session, user: User, entry_id: int, **values) -> None:
    get_entry(db, user, entry_id)
    for attempt in (1, 2):  # two tabs may create the row at the same time
        m = db.get(EntryMark, (user.id, entry_id))
        if m is None:
            m = EntryMark(user_id=user.id, entry_id=entry_id)
            db.add(m)
        for k, v in values.items():
            setattr(m, k, v)
        try:
            db.commit()
            return
        except IntegrityError:
            db.rollback()
            if attempt == 2:
                raise


@router.post("/entries/{entry_id}/seen", status_code=204)
def seen(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _mark(db, user, entry_id, seen_at=utcnow())


class FavoriteIn(BaseModel):
    on: bool


@router.put("/entries/{entry_id}/favorite", status_code=204)
def favorite(entry_id: int, data: FavoriteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _mark(db, user, entry_id, favorite=data.on)


# ---------------------------------------------------------------- trash


def _trash_tops(db: Session, user: User) -> list[int]:
    """Trashed pages you can see, without the ones that only went along with the page above."""
    pages = Pages(db, user, trashed=True)
    when = {i: pages.rows[i].trashed_at for i in pages.level}
    return [i for i in when if when.get(pages.rows[i].parent_id) != when[i]]


@router.get("/notebook/trash")
def list_trash(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Entry).where(Entry.id.in_(_trash_tops(db, user))).order_by(Entry.trashed_at.desc()))
    return [_summary(e, access.level(db, user, e), None) for e in rows]


def _inside(db: Session, eid: int) -> list[int]:
    out, level = [eid], [eid]
    while level:
        level = list(db.scalars(select(Entry.id).where(Entry.parent_id.in_(level))))
        out += level
    return out


@router.post("/entries/{entry_id}/trash", status_code=204)
def trash(entry_id: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    """Hides the page and what is inside it. Revisions, signatures and attachments stay; it can always be restored."""
    e = get_entry(db, user, entry_id, FULL)
    db.execute(update(Entry).where(Entry.id.in_(_inside(db, e.id)), Entry.trashed_at.is_(None)).values(trashed_at=utcnow()))
    audit(db, user, "entry.trash", e)
    db.commit()


@router.post("/entries/{entry_id}/restore", status_code=204)
def restore(entry_id: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    e = get_entry(db, user, entry_id)
    if access.level(db, user, e) < FULL:
        raise HTTPException(403, "só quem criou a página pode restaurá-la")
    if e.trashed_at is None:
        return
    db.execute(update(Entry).where(Entry.id.in_(_inside(db, e.id)), Entry.trashed_at == e.trashed_at).values(trashed_at=None))
    db.refresh(e)
    parent = db.get(Entry, e.parent_id) if e.parent_id else None
    if parent is not None and parent.trashed_at is not None:  # the page above is still in the trash
        e.parent_id = None
        if e.scope == "inherit":
            e.scope = "private"
    audit(db, user, "entry.restore", e)
    db.commit()

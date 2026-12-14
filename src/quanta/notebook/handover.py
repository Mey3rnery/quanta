"""Passing pages to somebody else, when who wrote them leaves the laboratory. Only the person can do it: nobody opens, nor gives away, a private notebook for them.

What changes is whose page it is. The revisions, and who wrote each, stay as they were."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db, require, send_notifications_later
from ..core.models import User
from ..core.notify import notify
from .models import Entry, EntryShare, Project, ProjectMember, ReviewRequest
from .pages import _inside

router = APIRouter(prefix="/api/notebook", dependencies=[Depends(current_user)])
writer = require("member")


@router.get("/handover")
def to_give(user: User = Depends(writer), db: Session = Depends(get_db)):
    """My pages, each with how many of mine go along. A page of mine inside another of mine isn't listed: it goes with that one."""
    mine = {e.id: e for e in db.scalars(select(Entry).where(Entry.created_by_id == user.id, Entry.trashed_at.is_(None)))}
    out = []
    for e in sorted(mine.values(), key=lambda e: (e.parent_id is not None, e.position, e.id)):
        up, under = db.get(Entry, e.parent_id) if e.parent_id else None, False
        while up is not None and not under:
            under = up.id in mine
            up = db.get(Entry, up.parent_id) if up.parent_id else None
        if under:
            continue
        inside = [mine[i] for i in _inside(db, e.id) if i in mine and i != e.id]
        out.append({"id": e.id, "title": e.head.title, "icon": e.icon, "inside": len(inside), "private_inside": [x.head.title for x in inside if x.scope == "private"][:20], "nested": e.parent_id is not None})
    return out


class GiveIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5000)
    to_id: int
    keep: bool = True  # I can still read them


@router.post("/handover")
def give(data: GiveIn, background=Depends(send_notifications_later), user: User = Depends(writer), db: Session = Depends(get_db)):
    to = db.get(User, data.to_id)
    if to is None or not to.active or to.peer_id is not None or to.id == user.id or not to.can("member"):
        raise HTTPException(422, "escolha outra pessoa ativa deste servidor, que possa escrever no caderno")
    tops = [db.get(Entry, i) for i in dict.fromkeys(data.ids)]
    if any(e is None or e.created_by_id != user.id or e.trashed_at is not None for e in tops):
        raise HTTPException(404, "uma destas páginas não é sua ou não existe mais")
    ids = {i for e in tops for i in _inside(db, e.id)}
    pages = [e for e in db.scalars(select(Entry).where(Entry.id.in_(ids), Entry.created_by_id == user.id))]
    last = db.scalar(select(func.max(Entry.position)).where(Entry.parent_id.is_(None), Entry.created_by_id == to.id)) or 0
    for e in sorted(pages, key=lambda e: (e.position, e.id)):
        e.created_by_id = to.id
        if e.parent_id is None:
            last += 1
            e.position = last
        db.execute(delete(EntryShare).where(EntryShare.entry_id == e.id, EntryShare.user_id.in_((to.id, user.id))))
        if data.keep and e.scope != "inherit":  # one that follows the page above is read through it
            db.add(EntryShare(entry_id=e.id, user_id=user.id, role="view"))
    moved = [e.id for e in pages]
    db.execute(update(ReviewRequest).where(ReviewRequest.entry_id.in_(moved), ReviewRequest.author_id == user.id, ReviewRequest.status == "pending").values(status="cancelled"))
    for p in db.scalars(select(Project).where(Project.page_id.in_(moved))):  # a project goes with its page: somebody has to lead it
        m = next((m for m in p.team if m.user_id == to.id), None)
        if m is None:
            p.team.append(ProjectMember(user_id=to.id, role="lead"))
        else:
            m.role = "lead"
    notify(db, [to], "entry.given", f"/notebook/{tops[0].id}", by=user.display_name, n=len(moved), title=tops[0].head.title)
    audit(db, user, "entry.handover", tops[0], to_id=to.id, pages=moved)
    db.commit()
    return {"moved": len(moved)}

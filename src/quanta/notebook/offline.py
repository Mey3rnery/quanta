"""What a device needs to keep a copy of the notebook and go on writing without the hub (frontend/src/offline/)."""

import hashlib

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.deps import current_user, get_db
from ..core.models import User
from .access import Pages
from .api import _full
from .models import Entry, EntryDraft, Revision, Tag, entry_tags
from .signing import Signature, _out

router = APIRouter(prefix="/api/notebook", dependencies=[Depends(current_user)])
AT_ONCE = 40


class Have(BaseModel):
    have: dict[int, str] = {}  # page -> the stamp it came with


@router.post("/offline")
def copies(data: Have, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The pages that changed since the device last asked, the latest first and a few at a time, and the ones that are no longer yours to see."""
    pages = Pages(db, user)
    looks = {i: (at, icon, cover) for i, at, icon, cover in db.execute(select(Entry.id, Entry.updated_at, Entry.icon, Entry.cover))}
    last = dict(db.execute(select(Revision.entry_id, func.max(Revision.number)).group_by(Revision.entry_id)).all())
    drafts = dict(db.execute(select(EntryDraft.entry_id, EntryDraft.updated_at).where(EntryDraft.user_id == user.id)).all())
    signed = dict(db.execute(select(Signature.entry_id, func.count()).where(Signature.status == "signed").group_by(Signature.entry_id)).all())
    tags: dict[int, list[str]] = {}
    for eid, name in db.execute(select(entry_tags.c.entry_id, Tag.name).join(Tag, entry_tags.c.tag_id == Tag.id).order_by(Tag.name)):
        tags.setdefault(eid, []).append(name)

    def stamp(i: int) -> str:
        said = (last.get(i), *looks[i], drafts.get(i), signed.get(i), tags.get(i), pages.parent(i), pages.level[i])
        return hashlib.sha256(repr(said).encode()).hexdigest()[:16]

    stamps = {i: stamp(i) for i in pages.level}
    want = sorted((i for i, s in stamps.items() if data.have.get(i) != s), key=lambda i: looks[i][0], reverse=True)
    out = []
    for i in want[:AT_ONCE]:
        e = db.get(Entry, i)
        signatures = db.scalars(select(Signature).where(Signature.entry_id == i).order_by(Signature.id))
        out.append({"stamp": stamps[i], "entry": _full(db, user, e), "signatures": [_out(s) for s in signatures]})
    return {"pages": out, "gone": [i for i in data.have if i not in stamps], "more": len(want) > AT_ONCE}

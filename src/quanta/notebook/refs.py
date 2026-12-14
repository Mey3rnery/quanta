"""Links between the notebook and the rest of the lab.

An entry cites things with `@` in the block editor (a chip that is a link to the page of the sample, equipment,
dataset, booking or entry) or with a plain link pasted in the text. Both end up as a URL in the entry's Markdown,
so the references are read back from there on every revision: no second source of truth to keep in sync.
"""

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from ..core.deps import current_user, get_db
from ..core.models import User
from ..db import utcnow
from .access import Pages
from .models import Entry, EntryRef, Revision

KINDS = ("item", "equipment", "dataset", "booking", "entry", "measure")
# page address of each kind (same as the interface routes); a host before it is fine, another path segment is not
_START = r"(?:^|(?<=[\s(\[\"'<>])|https?://[^/\s]+)"
PATTERNS = {
    "item": re.compile(_START + r"/inventory/(\d+)\b"),
    "equipment": re.compile(_START + r"/equipment/(\d+)\b"),
    "dataset": re.compile(_START + r"/(?:api/)?data/(\d+)\b"),
    "booking": re.compile(_START + r"/bookings/(\d+)\b"),
    "measure": re.compile(_START + r"/measures/(\d+)\b"),
    "entry": re.compile(_START + r"/notebook/entries/(\d+)\b"),
}


def extract_refs(body: str) -> set[tuple[str, int]]:
    out: set[tuple[str, int]] = set()
    for kind, rx in PATTERNS.items():
        for m in rx.finditer(body or ""):
            out.add((kind, int(m.group(1))))
    return out


def set_entry_refs(db: Session, entry_id: int, body: str) -> None:
    db.execute(delete(EntryRef).where(EntryRef.entry_id == entry_id))
    for kind, tid in sorted(extract_refs(body)):
        if (kind, tid) != ("entry", entry_id):
            db.add(EntryRef(entry_id=entry_id, kind=kind, target_id=tid))


# ---------------------------------------------------------------- API

router = APIRouter(prefix="/api/refs", dependencies=[Depends(current_user)])


def _entry_title(e: Entry) -> str:
    return e.head.title if e.revisions else f"#{e.id}"


def _fmt(dt) -> str:
    return dt.strftime("%d/%m/%Y %H:%M") if dt else ""


@router.get("/search")
def search(q: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What `@` offers in the editor: a few of each kind, matching the text typed after the @."""
    from ..data.api import can_see
    from ..data.models import Dataset
    from ..equipment.models import Booking, Equipment
    from ..inventory.models import Item

    q = q.strip()
    like = f"%{q}%"
    n = 6 if q else 4
    out: list[dict] = []

    items = select(Item).where(Item.status == "active")
    items = items.where(or_(Item.name.ilike(like), Item.code.ilike(like), Item.formula.ilike(like))) if q \
        else items.where(Item.kind == "sample")
    for it in db.scalars(items.order_by(Item.updated_at.desc()).limit(n)):
        out.append({"kind": "item", "id": it.id, "label": it.name, "sub": it.code, "item_kind": it.kind})

    eq = select(Equipment)
    if q:
        eq = eq.where(Equipment.name.ilike(like))
    for e in db.scalars(eq.order_by(Equipment.name).limit(n)):
        out.append({"kind": "equipment", "id": e.id, "label": e.name, "sub": e.lab.code if e.lab else ""})

    ds = select(Dataset)
    if q:
        ds = ds.where(or_(Dataset.title.ilike(like), Dataset.filename.ilike(like)))
    shown = 0
    for d in db.scalars(ds.order_by(Dataset.created_at.desc()).limit(60)):
        if shown < n and can_see(d, user):
            out.append({"kind": "dataset", "id": d.id, "label": d.title, "sub": d.filename, "data_kind": d.kind})
            shown += 1

    if q:
        hits = db.scalars(select(Revision).where(Revision.title.ilike(like)).order_by(Revision.id.desc()))
        pages = Pages(db, user)
        seen: set[int] = set()
        for r in hits:
            if len(seen) >= n:
                break
            if r.entry_id in seen or r.entry_id not in pages or r.entry.head.id != r.id:
                continue
            seen.add(r.entry_id)
            out.append({"kind": "entry", "id": r.entry_id, "label": r.title, "sub": r.author})
    else:
        for e in db.scalars(select(Entry).where(Entry.created_by_id == user.id, Entry.trashed_at.is_(None))
                            .order_by(Entry.updated_at.desc()).limit(n)):
            out.append({"kind": "entry", "id": e.id, "label": _entry_title(e), "sub": e.created_by.username})

    if q:  # people: typing @ana in the editor warns Ana (notebook/comments.py)
        for u in db.scalars(select(User).where(User.active.is_(True), User.peer_id.is_(None),
                                               or_(User.username.ilike(like), User.full_name.ilike(like)))
                            .order_by(User.username).limit(n)):
            out.append({"kind": "user", "id": u.id, "label": u.display_name, "sub": f"@{u.username}",
                        "username": u.username})

    bk = select(Booking).join(Equipment).where(Booking.status.in_(("approved", "pending")))
    if q:
        bk = bk.where(or_(Equipment.name.ilike(like), Booking.id == int(q)) if q.isdigit() else Equipment.name.ilike(like))
    else:
        now = utcnow()
        bk = bk.where(Booking.user_id == user.id, Booking.start >= now - timedelta(days=60), Booking.start <= now + timedelta(days=14))
    for b in db.scalars(bk.order_by(Booking.start.desc()).limit(n)):
        out.append({"kind": "booking", "id": b.id, "label": f"{b.equipment.name} · {_fmt(b.start)}",
                    "sub": b.user.display_name})
    return out


@router.get("/{kind}/{target_id}")
def backlinks(kind: str, target_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Entries that cite this thing and datasets linked to it."""
    from ..data.api import can_see
    from ..data.models import Dataset

    if kind not in KINDS:
        raise HTTPException(404, "tipo desconhecido")
    entries = db.scalars(select(Entry).join(EntryRef, EntryRef.entry_id == Entry.id)
                         .where(EntryRef.kind == kind, EntryRef.target_id == target_id)
                         .order_by(Entry.updated_at.desc()))
    pages = Pages(db, user)
    col = {"item": Dataset.item_id, "equipment": Dataset.equipment_id, "booking": Dataset.booking_id,
           "entry": Dataset.entry_id}.get(kind)
    datasets = db.scalars(select(Dataset).where(col == target_id).order_by(Dataset.created_at.desc()).limit(200)) \
        if col is not None else []
    return {
        "entries": [{"id": e.id, "title": _entry_title(e), "author": e.created_by.display_name,
                     "updated_at": e.updated_at} for e in entries if e.id in pages][:200],
        "datasets": [{"id": d.id, "title": d.title, "kind": d.kind, "filename": d.filename, "created_at": d.created_at}
                     for d in datasets if can_see(d, user)],
    }

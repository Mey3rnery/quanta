"""Where a sample came from and what became of it: cut, annealed, doped… with the measurements of every step.

There is no table of its own: a piece is an item of kind "sample" whose `parent_id` is what it was made from (plus
`also_from`, when there was more than one), and the step that made it is in `extra` (step, step_details, step_date)."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.deps import audit, current_user, get_db, send_notifications_later
from ..core.models import User
from ..notebook.access import Pages
from ..notebook.models import Entry, EntryRef
from .api import MovementIn, _item_or_404, _member, _new_code, move_stock
from .models import Item, StockMovement, item_origins

router = APIRouter(prefix="/api/inventory", dependencies=[Depends(current_user)])
MAX_NODES = 3000
SOLID = ("sample", "material")  # a piece of it is still it; a film made from a nitrate is a new thing


class Other(BaseModel):
    id: int
    used: float = Field(0, ge=0)


class Derive(BaseModel):
    names: list[str] = Field(min_length=1, max_length=60)
    step: str = Field(min_length=1, max_length=60)
    details: str = Field("", max_length=2000)
    date: date
    used: float = Field(0, ge=0)  # how much of the original it took
    others: list[Other] = Field([], max_length=20)  # what else went into it


def origins_of(db: Session, ids: list[int]) -> list[int]:
    """What these items were made from, one step up."""
    direct = db.scalars(select(Item.parent_id).where(Item.id.in_(ids), Item.parent_id.is_not(None)))
    return [*direct, *db.scalars(select(item_origins.c.origin_id).where(item_origins.c.item_id.in_(ids)))]


def makes_a_loop(db: Session, item_id: int, origins: list[int | None]) -> bool:
    """Would the item become its own ancestor?"""
    seen, level = set(), [o for o in origins if o]
    while level:
        if item_id in level:
            return True
        seen.update(level)
        level = [o for o in set(origins_of(db, level)) if o not in seen]
    return False


def family(db: Session, it: Item) -> tuple[dict[int, Item], bool]:
    """Everything this sample came from and everything made from any of it. A reagent is where a sample came from, not
    family: two films made from the same salt have nothing to do with each other."""
    def get(ids) -> list[Item]:
        return list(db.scalars(select(Item).where(Item.id.in_(ids)).order_by(Item.id)))

    found, level = {it.id: it}, [it.id]
    while level and len(found) < MAX_NODES:  # both ways: the other half of a stack is family too
        near = set(db.scalars(select(Item.id).where(Item.parent_id.in_(level)))) | set(
            db.scalars(select(item_origins.c.item_id).where(item_origins.c.origin_id.in_(level))))
        up = set(origins_of(db, level)) - near
        fresh = [x for x in get(sorted((near | up) - set(found))[:MAX_NODES]) if x.id in near or x.kind in SOLID][:MAX_NODES - len(found)]
        found |= {x.id: x for x in fresh}
        level = [x.id for x in fresh]
    return found, len(found) >= MAX_NODES


@router.get("/items/{item_id}/tree")
def tree(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The whole family of a sample, each piece with its data and the pages that cite it."""
    from ..data.api import can_see
    from ..data.models import Dataset

    found, more = family(db, _item_or_404(db, item_id))
    data: dict[int, list] = {}
    for d in db.scalars(select(Dataset).where(Dataset.item_id.in_(found)).order_by(Dataset.created_at)):
        if can_see(d, user):
            data.setdefault(d.item_id, []).append({"id": d.id, "title": d.title, "kind": d.kind})
    cited: dict[int, list] = {}
    mine = Pages(db, user)
    for target, e in db.execute(select(EntryRef.target_id, Entry).join(Entry, Entry.id == EntryRef.entry_id)
                                .where(EntryRef.kind == "item", EntryRef.target_id.in_(found)).order_by(Entry.id)):
        if e.id in mine:
            cited.setdefault(target, []).append({"id": e.id, "title": e.head.title})
    made_from = {it.id: [o for o in ([it.parent] if it.parent else []) + it.also_from] for it in found.values()}
    return {
        "more": more,
        "nodes": [{"id": it.id, "parents": [o.id for o in made_from[it.id] if o.id in found],
                   "made_from": [{"id": o.id, "code": o.code, "name": o.name} for o in made_from[it.id] if o.id not in found],
                   "code": it.code, "name": it.name, "kind": it.kind,
                   "quantity": it.quantity, "unit": it.unit, "status": it.status, "step": (it.extra or {}).get("step", ""),
                   "details": (it.extra or {}).get("step_details", ""), "date": (it.extra or {}).get("step_date", ""),
                   "data": data.get(it.id, []), "pages": cited.get(it.id, [])} for it in sorted(found.values(), key=lambda x: x.id)],
    }


@router.post("/items/{item_id}/derive", status_code=201)
def derive(item_id: int, data: Derive, _n=Depends(send_notifications_later), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """New samples made from this item by one step."""
    src = _item_or_404(db, item_id)
    if not _member(src.lab, user):
        raise HTTPException(403, "só quem é do laboratório pode registrar amostras dele")
    if src.status == "disposed":
        raise HTTPException(409, "este item já foi descartado")
    names = [n.strip()[:300] for n in data.names if n.strip()]
    if not names:
        raise HTTPException(422, "dê um nome para a amostra nova")
    taken = {src.id: (src, data.used)} | {o.id: (_item_or_404(db, o.id), o.used) for o in data.others if o.id != src.id}
    for it, used in taken.values():
        if used > it.quantity + 1e-12:
            raise HTTPException(422, f"só há {it.quantity:g} {it.unit} de {it.name}")
        if used and not _member(it.lab, user):
            raise HTTPException(403, f"{it.name} é de outro laboratório: só quem é de lá pode dar baixa")
    others = [it for it, _ in taken.values() if it is not src]
    extra = {"step": data.step.strip(), "step_details": data.details.strip(), "step_date": data.date.isoformat()}
    out = []
    for name in names:
        it = Item(lab_id=src.lab_id, code=_new_code(db, src.lab), kind="sample", name=name, quantity=1, unit="un", parent_id=src.id,
                  location_id=src.location_id, project_id=src.project_id, owner_id=user.id, created_by_id=user.id, also_from=others,
                  formula=src.formula if src.kind in SOLID else "", extra={k: v for k, v in extra.items() if v})
        db.add(it)
        db.flush()
        db.add(StockMovement(item_id=it.id, user_id=user.id, kind="in", delta=1, quantity_after=1, note=f"{data.step}: {' + '.join(i.code for i, _ in taken.values())}"[:500]))
        audit(db, user, "inventory.derive", it, code=it.code, parent=src.code)
        out.append({"id": it.id, "code": it.code, "name": it.name})
    for it, used in taken.values():
        if not used:
            continue
        move_stock(it.id, MovementIn(kind="use", amount=used, note=f"{data.step} → {', '.join(o['code'] for o in out)}"[:500]), None, user, db)
    db.commit()
    return out

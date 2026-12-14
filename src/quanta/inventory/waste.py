"""Chemical waste: a bottle is an inventory item of kind "waste" (so it has a code, a QR label and a place), and what was
poured into it is a list. Before anything goes in, it is compared with what is already there."""

import csv
import io
import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..chat.api import attachment_header
from ..core.deps import audit, current_user, get_db
from ..core.models import User
from ..labs.api import is_lab_staff
from .api import _item_or_404, _lab_or_404, _member, _new_code, _out, record
from .models import GHS, Item, Location, WasteContent
from .storage import conflicts
from .usage import convert

router = APIRouter(prefix="/api/inventory", dependencies=[Depends(current_user)])

# what only matters when things are mixed, not when their bottles share a cabinet
_WATER = re.compile(r"\b[áa]gua\b|aquos|\bwater\b|aqueous", re.IGNORECASE)
_BLEACH = re.compile(r"hipoclorito|hypochlorite|[áa]gua sanit[áa]ria|\bbleach\b", re.IGNORECASE)
_PEROXIDE = re.compile(r"per[óo]xido de hidrog|[áa]gua oxigenada|hydrogen peroxide", re.IGNORECASE)
_AMMONIA = re.compile(r"am[ôo]nia|ammonia|am[ôo]nio|ammonium", re.IGNORECASE)
_HALOGENATED = re.compile(r"clorof[óo]rmio|chloroform|dicloro|dichloro|tricloro|trichloro|tetraclor|tetrachlor|clorobenz|chlorobenz|"
                          r"cloreto de metileno|methylene chloride|bromof[óo]rmio|bromoform", re.IGNORECASE)
_ACETONE = re.compile(r"\bacetona\b|\bacetone\b", re.IGNORECASE)


def mixing(a, b) -> list[str]:
    """Why `a` should not go into the same bottle as `b`."""
    from .storage import classes

    out = conflicts(a, b)
    ca, cb = classes(a), classes(b)
    for x, y, cx, cy in ((a, b, ca, cb), (b, a, cb, ca)):
        if "water_reactive" in cx and (_WATER.search(y.name) or cy & {"acid", "base"}) and not any("reage com água" in w for w in out):
            out.append("reage com água")
        if _BLEACH.search(x.name) and "acid" in cy:
            out.append("hipoclorito com ácido libera cloro, um gás tóxico")
        if _BLEACH.search(x.name) and _AMMONIA.search(y.name):
            out.append("hipoclorito com amônia libera cloraminas, gases tóxicos")
        if _PEROXIDE.search(x.name) and "flammable" in cy:
            out.append("peróxido com solvente orgânico pode explodir")
        if _HALOGENATED.search(x.name) and _ACETONE.search(y.name):
            out.append("solvente clorado com acetona pode reagir violentamente, sobretudo com base")
        elif _HALOGENATED.search(x.name) and "flammable" in cy and not _HALOGENATED.search(y.name):
            out.append("solvente halogenado junto de não halogenado: a coleta costuma exigir frascos separados")
    return list(dict.fromkeys(out))


def _bottle(db: Session, item_id: int, user: User, write: bool = False) -> Item:
    it = _item_or_404(db, item_id)
    if it.kind != "waste":
        raise HTTPException(404, "este item não é um frasco de resíduo")
    if write:
        if not _member(it.lab, user):
            raise HTTPException(403, "só quem é do laboratório mexe nos resíduos dele")
        if it.status == "disposed":
            raise HTTPException(409, "este frasco já foi recolhido")
    return it


def _full(it: Item) -> dict:
    return _out(it) | {"contents": [
        {"id": c.id, "item_id": c.item_id, "name": c.name, "amount": c.amount, "unit": c.unit, "warnings": c.warnings or [],
         "user": c.user.display_name if c.user else "", "user_id": c.user_id, "created_at": c.created_at} for c in it.waste]}


class BottleIn(BaseModel):
    lab_id: int
    name: str = Field(min_length=1, max_length=300)
    capacity: float = Field(gt=0)
    unit: str = Field("L", pattern="^(L|mL|kg|g)$")
    location_id: int | None = None


@router.post("/waste", status_code=201)
def new_bottle(data: BottleIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = _lab_or_404(db, data.lab_id)
    if not _member(lab, user):
        raise HTTPException(403, "só quem é do laboratório cria frascos de resíduo nele")
    if data.location_id and ((loc := db.get(Location, data.location_id)) is None or loc.lab_id != lab.id):
        raise HTTPException(422, "o local precisa ser deste laboratório")
    it = Item(lab_id=lab.id, kind="waste", name=data.name.strip() or "Resíduo", quantity=0, unit=data.unit, code=_new_code(db, lab),
              location_id=data.location_id, extra={"capacity": data.capacity}, opened_on=date.today(), owner_id=user.id, created_by_id=user.id)
    db.add(it)
    db.flush()
    audit(db, user, "inventory.create", it, code=it.code)
    db.commit()
    return _full(it)


@router.get("/waste")
def bottles(lab_id: int | None = None, collected: bool = False, db: Session = Depends(get_db)):
    stmt = select(Item).where(Item.kind == "waste", Item.status == "disposed" if collected else Item.status != "disposed")
    if lab_id:
        stmt = stmt.where(Item.lab_id == lab_id)
    return [_full(it) for it in db.scalars(stmt.order_by(Item.id.desc()).limit(500))]


@router.get("/waste.csv")
def waste_report(lab_id: int | None = None, collected: bool = False, db: Session = Depends(get_db)):
    """One line per thing in each bottle: what the collection service asks for."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["frasco", "nome", "volume", "unidade", "início", "GHS", "frases H", "local", "conteúdo", "quantidade", "unidade", "quem", "data"])
    for b in bottles(lab_id, collected, db):
        for c in b["contents"] or [None]:
            w.writerow([b["code"], b["name"], f"{b['quantity']:g}", b["unit"], b["opened_on"] or "", " ".join(b["hazards"]), b["hazard_statements"], b["location"],
                        *([c["name"], f"{c['amount']:g}", c["unit"], c["user"], f"{c['created_at']:%d/%m/%Y}"] if c else [""] * 5)])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": attachment_header("residuos.csv")})


@router.get("/items/{item_id}/waste")
def contents(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _full(_bottle(db, item_id, user))


class PourIn(BaseModel):
    item_id: int | None = None  # something from the stock…
    name: str = Field("", max_length=300)  # …or anything else, by its name
    hazards: list[str] = []
    amount: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=12)
    confirm: bool = False  # the person read the warnings and wants it anyway

    @field_validator("hazards")
    @classmethod
    def _ghs(cls, v: list[str]) -> list[str]:
        if bad := [h for h in v if h not in GHS]:
            raise ValueError(f"pictograma GHS desconhecido: {bad}")
        return sorted(set(v))


def _relabel(it: Item) -> None:
    """The label of the bottle says the dangers of everything in it."""
    it.hazards = sorted({h for c in it.waste for h in c.hazards or []})
    it.hazard_statements = " ".join(sorted({h for c in it.waste for h in re.findall(r"E?U?H\d{3}[A-Za-z]{0,2}", c.hazard_statements or "")}))


@router.post("/items/{item_id}/waste")
def pour(item_id: int, data: PourIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Adds something to the bottle. With warnings and no `confirm`, nothing is written: they come back to be read."""
    it = _bottle(db, item_id, user, write=True)
    if (it.extra or {}).get("closed"):
        raise HTTPException(409, "este frasco está fechado, esperando a coleta")
    src = None
    if data.item_id:
        src = _item_or_404(db, data.item_id)
        if src.kind == "waste":
            raise HTTPException(422, "escolha o produto, não outro frasco de resíduo")
    name = src.name if src else data.name.strip()
    if not name:
        raise HTTPException(422, "diga o que está sendo descartado")
    new = WasteContent(item_id=src.id if src else None, name=name, formula=src.formula if src else "", amount=data.amount, unit=data.unit,
                       hazards=sorted(set(data.hazards) | set(src.hazards or [] if src else [])),
                       hazard_statements=src.hazard_statements if src else "", user_id=user.id)
    warnings = list(dict.fromkeys(f"{c.name}: {why}" for c in it.waste for why in mixing(new, c)))
    new.filled = convert(data.amount, data.unit, it.unit) or 0  # a spoon of salt in a 5 L bottle doesn't change its level
    capacity = (it.extra or {}).get("capacity")
    if capacity and it.quantity + new.filled > capacity + 1e-9:
        warnings.append(f"não cabe: o frasco é de {capacity:g} {it.unit} e já tem {it.quantity:g} {it.unit}")
    if warnings and not data.confirm:
        return {"added": False, "warnings": warnings, "bottle": _full(it)}
    new.warnings = warnings
    it.waste.append(new)
    _relabel(it)
    record(db, it, user, "in", new.filled, f"{name}: {data.amount:g} {data.unit}")
    db.commit()
    return {"added": True, "warnings": warnings, "bottle": _full(it)}


@router.delete("/waste/{content_id}")
def undo(content_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Takes back something written by mistake."""
    c = db.get(WasteContent, content_id)
    if c is None:
        raise HTTPException(404, "não encontrado")
    it = _bottle(db, c.bottle_id, user, write=True)
    if c.user_id != user.id and not is_lab_staff(it.lab, user):
        raise HTTPException(403, "só quem anotou ou o técnico pode apagar")
    it.waste.remove(c)
    _relabel(it)
    record(db, it, user, "adjust", -min(c.filled, it.quantity), f"anotado por engano: {c.name}, {c.amount:g} {c.unit}")
    db.commit()
    return _full(it)


class CloseIn(BaseModel):
    closed: bool


@router.put("/items/{item_id}/waste/closed")
def close(item_id: int, data: CloseIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A closed bottle waits for the collection: nothing else goes in."""
    it = _bottle(db, item_id, user, write=True)
    it.extra = {**(it.extra or {}), "closed": data.closed}
    audit(db, user, "inventory.waste_closed" if data.closed else "inventory.waste_opened", it)
    db.commit()
    return _full(it)

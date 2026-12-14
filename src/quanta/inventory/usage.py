"""Stock that goes down by itself when a page says how much of a reagent was used.

The mention (`@Acetona · 2,5 g`) is a link whose address carries the amount, the unit and an id of its own:
`/inventory/5?usou=2.5,g,ab12cd`. On every new revision the stock is made to match what the page says: a new mention takes,
a changed one takes or gives back the difference, an erased one gives it back. The id belongs to the first page that had it,
so duplicating a page or using it as a template doesn't take everything again.
"""

import re
from urllib.parse import unquote

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.deps import current_user, get_db
from ..core.models import User
from ..notebook.access import get_entry
from .api import _member, record
from .models import Item, NotebookUse

router = APIRouter(prefix="/api/inventory", dependencies=[Depends(current_user)])

_USE = re.compile(r"/inventory/(\d+)\?usou=(\d+(?:\.\d+)?(?:e-?\d+)?),([^,\s)\]\"<>]+),([a-z0-9]{4,20})\b")
# unit → (what it measures, how many of the base one)
UNITS = {"kg": ("mass", 1e3), "g": ("mass", 1.0), "mg": ("mass", 1e-3), "µg": ("mass", 1e-6),
         "L": ("volume", 1e3), "mL": ("volume", 1.0), "µL": ("volume", 1e-3),
         "mol": ("amount", 1.0), "mmol": ("amount", 1e-3), "µmol": ("amount", 1e-6)}


def _unit(u: str) -> str:
    u = u.strip().replace("μ", "µ")  # the Greek letter and the "micro" sign look the same
    return {"l": "L", "ml": "mL", "ul": "µL", "uL": "µL", "ug": "µg", "umol": "µmol", "cm³": "mL", "Kg": "kg"}.get(u, u)


def convert(amount: float, unit: str, to: str, molar_mass: float | None = None) -> float | None:
    """None when one can't become the other (grams into millilitres need a density nobody gave)."""
    unit, to = _unit(unit), _unit(to)
    if unit == to:
        return amount
    if unit not in UNITS or to not in UNITS:
        return None
    (a, x), (b, y) = UNITS[unit], UNITS[to]
    if a == "amount" and b == "mass" and molar_mass:
        return amount * x * molar_mass / y
    if a == "mass" and b == "amount" and molar_mass:
        return amount * x / molar_mass / y
    return amount * x / y if a == b else None


def uses_in(body: str) -> dict[str, tuple[int, float, str]]:
    return {m[4]: (int(m[1]), float(m[2]), unquote(m[3])) for m in _USE.finditer(body or "")}


def _problem(it: Item | None, user: User, amount: float, unit: str, taken: float) -> tuple[float, str]:
    """How much has to be out of the stock for this mention, or why nothing can be taken."""
    if it is None:
        return 0, "este item não existe mais"
    want = convert(amount, unit, it.unit, it.molar_mass)
    if want is None:
        hint = ": falta a massa molar" if UNITS.get(_unit(unit), ("",))[0] == "amount" else ""
        return taken, f"não dá para converter {unit} em {it.unit}{hint}"
    if want > taken + 1e-12:
        if not _member(it.lab, user):
            return taken, f"só quem é do laboratório {it.lab.code} pode usar este item"
        if it.status == "disposed":
            return taken, "este item foi descartado"
        if want - taken > it.quantity + 1e-9:
            return taken, f"só há {it.quantity + taken:g} {it.unit} no estoque"
    return want, ""


def take_from_stock(db: Session, entry_id: int, body: str, user: User) -> None:
    said = uses_in(body)
    known = {u.id: u for u in db.scalars(select(NotebookUse).where(NotebookUse.entry_id == entry_id))}
    if not said and not known:
        return

    def move(it: Item, delta: float, note: str) -> None:
        # a disposed item doesn't come back because a page changed
        if abs(delta) > 1e-12 and it.status != "disposed":
            record(db, it, user, "use", delta, note, entry_id)

    # what was erased comes back first: it may be what a new mention needs
    for key, u in known.items():
        if key not in said or said[key][0] != u.item_id:
            move(u.item, u.taken, "devolvido: saiu da página do caderno")
            db.delete(u)
    db.flush()
    for key, (item_id, amount, unit) in said.items():
        u = known.get(key) if key in known and known[key].item_id == item_id else None
        it = db.get(Item, item_id)
        if it is None:
            continue
        if u is None:
            if db.get(NotebookUse, key):  # a copy: the first page already took it
                continue
            u = NotebookUse(id=key, entry_id=entry_id, item_id=item_id, taken=0, problem="")
            db.add(u)
        want, u.problem = _problem(it, user, amount, unit, u.taken)
        move(it, u.taken - want, "usado no caderno" if want > u.taken else "devolvido: a quantidade mudou no caderno")
        u.taken = want
    db.flush()


@router.get("/uses")
def uses(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What each mention of this page took from the stock."""
    get_entry(db, user, entry_id)
    return {u.id: {"taken": u.taken, "unit": u.item.unit, "problem": u.problem}
            for u in db.scalars(select(NotebookUse).where(NotebookUse.entry_id == entry_id))}

import csv
import io
import json
import logging
import re
import threading
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..chat.api import attachment_header
from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings, send_notifications_later
from ..core.models import User
from ..core.notify import deliver_pending_emails, notify
from ..db import utcnow
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import Lab
from ..notebook import storage
from .api_utils import cas_valid  # noqa: F401  (re-exported: tests and other modules import it from here)
from .models import GHS, Item, ItemFile, Location, StockMovement
from .physics import current_activity, validate_extra

router = APIRouter(prefix="/api/inventory", dependencies=[Depends(current_user)])
log = logging.getLogger("uvicorn.error")
Kind = Literal["chemical", "material", "radioactive", "consumable", "sample", "part", "software", "waste"]
EXPIRY_WARN_DAYS = 30


# ---------------------------------------------------------------- helpers


def _member(lab: Lab, user: User) -> bool:
    return user.can("admin") or lab_role(lab, user) is not None


def _lab_or_404(db: Session, lab_id: int) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(404, "lab not found")
    return lab


def _item_or_404(db: Session, item_id: int) -> Item:
    it = db.get(Item, item_id)
    if it is None:
        raise HTTPException(404, "item not found")
    return it


def _new_code(db: Session, lab: Lab) -> str:
    n = db.scalar(select(func.count()).select_from(Item).where(Item.lab_id == lab.id)) or 0
    while True:
        n += 1
        code = f"{lab.code}-{n:06d}"
        if not db.scalar(select(Item.id).where(Item.code == code)):
            return code


def _fold(text: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()


def alert_of(it: Item, today: date | None = None) -> list[str]:
    today = today or date.today()
    out = []
    if it.status != "active":
        return out
    if it.min_quantity is not None and it.quantity <= it.min_quantity:
        out.append("low")
    leak = (it.extra or {}).get("leak_test_due") if it.kind == "radioactive" else None
    if leak:
        d = date.fromisoformat(leak[:10])
        if d < today:
            out.append("leak_test_overdue")
        elif d <= today + timedelta(days=EXPIRY_WARN_DAYS):
            out.append("leak_test_soon")
    if it.expiry_date:
        if it.expiry_date < today:
            out.append("expired")
        elif it.expiry_date <= today + timedelta(days=EXPIRY_WARN_DAYS):
            out.append("expiring")
    return out


def _out(it: Item) -> dict:
    return {
        "id": it.id, "lab_id": it.lab_id, "lab_code": it.lab.code, "code": it.code, "kind": it.kind, "name": it.name,
        "cas": it.cas, "formula": it.formula, "molar_mass": it.molar_mass, "supplier": it.supplier,
        "catalog_number": it.catalog_number, "lot": it.lot, "purity": it.purity, "quantity": it.quantity,
        "unit": it.unit, "min_quantity": it.min_quantity, "expiry_date": it.expiry_date, "opened_on": it.opened_on,
        "location_id": it.location_id, "location": it.location.path if it.location else "",
        "owner": {"id": it.owner.id, "name": it.owner.display_name} if it.owner else None,
        "hazards": it.hazards or [], "hazard_statements": it.hazard_statements, "controlled": it.controlled,
        "parent": {"id": it.parent.id, "code": it.parent.code, "name": it.parent.name} if it.parent else None,
        "also_from": [{"id": o.id, "code": o.code, "name": o.name} for o in it.also_from],
        "project_id": it.project_id, "notes": it.notes, "status": it.status, "alerts": alert_of(it),
        "unit_price": it.unit_price, "extra": it.extra or {}, "activity": current_activity(it.extra or {}) if it.kind == "radioactive" else None,
        "files": [{"id": f.id, "kind": f.kind, "filename": f.filename, "size": f.size} for f in it.files],
        "created_at": it.created_at, "updated_at": it.updated_at,
    }


# ---------------------------------------------------------------- schemas


class LocationIn(BaseModel):
    lab_id: int
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field("", max_length=30)
    parent_id: int | None = None
    notes: str = ""


class ItemIn(BaseModel):
    lab_id: int
    kind: Kind = "chemical"
    name: str = Field(min_length=1, max_length=300)
    cas: str = Field("", max_length=20)
    formula: str = Field("", max_length=100)
    molar_mass: float | None = Field(None, gt=0)
    supplier: str = Field("", max_length=120)
    catalog_number: str = Field("", max_length=80)
    lot: str = Field("", max_length=80)
    purity: str = Field("", max_length=40)
    quantity: float = Field(0, ge=0)
    unit: str = Field("g", min_length=1, max_length=12)
    min_quantity: float | None = Field(None, ge=0)
    expiry_date: date | None = None
    opened_on: date | None = None
    location_id: int | None = None
    owner_id: int | None = None
    hazards: list[str] = []
    hazard_statements: str = Field("", max_length=2000)
    controlled: bool = False
    parent_id: int | None = None
    also_from_ids: list[int] | None = Field(None, max_length=50)  # other origins; None = leave as it is
    project_id: int | None = None
    notes: str = ""
    extra: dict = {}
    unit_price: float | None = Field(None, ge=0)

    @field_validator("cas")
    @classmethod
    def _cas(cls, v: str) -> str:
        v = v.strip()
        if v and not cas_valid(v):
            raise ValueError("invalid CAS number (check digit doesn't match)")
        return v

    @field_validator("hazards")
    @classmethod
    def _ghs(cls, v: list[str]) -> list[str]:
        bad = [h for h in v if h not in GHS]
        if bad:
            raise ValueError(f"unknown GHS pictogram: {bad}")
        return sorted(set(v))

    @model_validator(mode="after")
    def _extra(self):
        self.extra = validate_extra(self.kind, self.extra)
        return self


class MovementIn(BaseModel):
    kind: Literal["in", "use", "adjust", "dispose"]
    amount: float = Field(ge=0)  # for "adjust": the new total
    note: str = Field("", max_length=500)


# ---------------------------------------------------------------- locations


@router.get("/locations")
def list_locations(lab_id: int | None = None, db: Session = Depends(get_db)):
    stmt = select(Location)
    if lab_id:
        stmt = stmt.where(Location.lab_id == lab_id)
    return [{"id": loc.id, "lab_id": loc.lab_id, "name": loc.name, "kind": loc.kind, "parent_id": loc.parent_id,
             "path": loc.path, "notes": loc.notes} for loc in sorted(db.scalars(stmt), key=lambda x: x.path.lower())]


@router.post("/locations", status_code=201)
def create_location(data: LocationIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = _lab_or_404(db, data.lab_id)
    if not is_lab_staff(lab, user):
        raise HTTPException(403, "only lab staff can organize storage locations")
    if data.parent_id:
        parent = db.get(Location, data.parent_id)
        if parent is None or parent.lab_id != lab.id:
            raise HTTPException(422, "parent location must be in the same lab")
    loc = Location(**data.model_dump())
    db.add(loc)
    db.commit()
    return {"id": loc.id, "path": loc.path}


@router.delete("/locations/{loc_id}", status_code=204)
def delete_location(loc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    loc = db.get(Location, loc_id)
    if loc is None:
        raise HTTPException(404, "location not found")
    if not is_lab_staff(_lab_or_404(db, loc.lab_id), user):
        raise HTTPException(403, "only lab staff can organize storage locations")
    if db.scalar(select(Item.id).where(Item.location_id == loc.id, Item.status == "active")):
        raise HTTPException(409, "there are items stored here: move them first")
    db.delete(loc)
    db.commit()


# ---------------------------------------------------------------- items


def _check_refs(db: Session, data: ItemIn, lab: Lab) -> None:
    if data.location_id:
        loc = db.get(Location, data.location_id)
        if loc is None or loc.lab_id != lab.id:
            raise HTTPException(422, "location must belong to the item's lab")
    if data.parent_id and db.get(Item, data.parent_id) is None:
        raise HTTPException(422, "origin item not found")
    if data.owner_id and db.get(User, data.owner_id) is None:
        raise HTTPException(422, "owner not found")


def _others(db: Session, data: ItemIn) -> list[Item] | None:
    if data.also_from_ids is None:
        return None
    ids = set(data.also_from_ids) - {data.parent_id}
    found = list(db.scalars(select(Item).where(Item.id.in_(ids)).order_by(Item.id)))
    if len(found) != len(ids):
        raise HTTPException(422, "uma das origens não foi encontrada")
    return found


@router.get("/items")
def list_items(
    lab_id: int | None = None,
    kind: str | None = None,
    q: str | None = None,
    location_id: int | None = None,
    alert: Literal["any", "low", "expiring", "expired"] | None = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
):
    stmt = select(Item).join(Lab)
    if lab_id:
        stmt = stmt.where(Item.lab_id == lab_id)
    if kind:
        stmt = stmt.where(Item.kind == kind)
    if location_id:
        stmt = stmt.where(Item.location_id == location_id)
    if not include_inactive:
        stmt = stmt.where(Item.status == "active")
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Item.name.ilike(like), Item.cas.ilike(like), Item.formula.ilike(like),
                              Item.code.ilike(like), Item.lot.ilike(like), Item.supplier.ilike(like)))
    # sort in Python so accents don't push "Ácido" after "Zinco" (SQLite/PG collations differ)
    items = sorted((_out(it) for it in db.scalars(stmt.limit(2000))), key=lambda i: _fold(i["name"]))
    if alert:
        items = [i for i in items if i["alerts"] and (alert == "any" or alert in i["alerts"])]
    return items


@router.get("/storage-check")
def storage_check(lab_id: int | None = None, location_id: int | None = None, item_id: int | None = None,
                  db: Session = Depends(get_db)):
    """Incompatible chemicals stored together (inventory/storage.py). With item_id: only that item's conflicts."""
    from .storage import check

    stmt = select(Item).where(Item.status == "active", Item.location_id.is_not(None))
    if lab_id:
        stmt = stmt.where(Item.lab_id == lab_id)
    if item_id:
        it = _item_or_404(db, item_id)
        stmt = stmt.where(Item.location_id == it.location_id) if it.location_id else stmt.where(False)
    elif location_id:
        stmt = stmt.where(Item.location_id == location_id)
    out = check(list(db.scalars(stmt)))
    if item_id:
        out = [c for c in out if item_id in (c["a"]["id"], c["b"]["id"])]
    return out


@router.post("/import")
async def import_sheet(file: UploadFile, lab_id: int = Form(), mapping: str = Form(""), dry_run: bool = Form(True),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The lab's existing spreadsheet → items. dry_run (default) only shows what would be created."""
    from .importer import FIELDS, guess_field, parse_row, read_table

    lab = _lab_or_404(db, lab_id)
    if not _member(lab, user):
        raise HTTPException(403, "only members of the lab can add items to its inventory")
    raw = await file.read()
    if len(raw) > 20 * 1024 * 1024:
        raise HTTPException(413, "planilha grande demais (máx. 20 MB)")
    try:
        header, rows = read_table(file.filename or "", raw)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    except Exception:  # noqa: BLE001 (broken file)
        raise HTTPException(422, "não consegui abrir a planilha (arquivo corrompido ou protegido por senha?)") from None
    fields = [guess_field(h) for h in header]
    if mapping:  # the user's choice per column: {"0": "name", "3": ""}
        try:
            for k, v in json.loads(mapping).items():
                if int(k) < len(fields) and (v in FIELDS or v == ""):
                    fields[int(k)] = v
        except (ValueError, AttributeError):
            raise HTTPException(422, "mapping inválido") from None
    if "name" not in fields:
        raise HTTPException(422, "nenhuma coluna com o nome do item: escolha qual coluna é o nome")
    if len(rows) > 5000:
        raise HTTPException(422, "no máximo 5000 linhas por vez")

    locations = {_fold(loc.name): loc for loc in db.scalars(select(Location).where(Location.lab_id == lab.id))}
    new_locations: list[str] = []
    out_rows, created = [], 0
    for n, row in rows:
        values: dict = {}
        for f, cell in zip(fields, row, strict=False):
            if f and values.get(f) in (None, ""):
                values[f] = cell
        if not any(v not in (None, "") for v in values.values()):
            continue
        try:
            item, warn = parse_row(values)
        except ValueError as e:
            out_rows.append({"line": n, "error": str(e), "item": None, "warnings": []})
            continue
        loc_name = item.pop("location", "")
        if loc_name and _fold(loc_name) not in locations:
            new_locations.append(loc_name)
            locations[_fold(loc_name)] = None if dry_run else Location(lab_id=lab.id, name=loc_name, kind="")
            if not dry_run:
                db.add(locations[_fold(loc_name)])
                db.flush()
        try:
            data = ItemIn(lab_id=lab.id, **item)
        except Exception as e:  # noqa: BLE001 (pydantic validation)
            out_rows.append({"line": n, "error": str(e).splitlines()[-1][:200], "item": None, "warnings": warn})
            continue
        out_rows.append({"line": n, "error": "", "warnings": warn,
                         "item": {**data.model_dump(mode="json", include={"name", "cas", "quantity", "unit", "expiry_date",
                                                                         "hazards", "supplier", "lot", "kind"}),
                                  "location": loc_name}})
        if not dry_run:
            loc = locations.get(_fold(loc_name)) if loc_name else None
            it = Item(**data.model_dump(exclude={"owner_id", "location_id", "also_from_ids"}), location_id=loc.id if loc else None,
                      code=_new_code(db, lab), created_by_id=user.id, owner_id=user.id)
            db.add(it)
            db.flush()
            if data.quantity:
                db.add(StockMovement(item_id=it.id, user_id=user.id, kind="in", delta=data.quantity,
                                     quantity_after=data.quantity, note=f"importado de {file.filename}"))
            created += 1
    if not dry_run:
        audit(db, user, "inventory.import", lab, file=file.filename, created=created)
        db.commit()
    return {"columns": [{"header": h, "field": f} for h, f in zip(header, fields, strict=True)], "fields": FIELDS,
            "rows": out_rows, "ok": sum(1 for r in out_rows if not r["error"]),
            "errors": sum(1 for r in out_rows if r["error"]), "new_locations": sorted(set(new_locations)),
            "created": created}


@router.get("/summary")
def summary(lab_id: int | None = None, db: Session = Depends(get_db)):
    items = list_items(lab_id=lab_id, db=db)
    return {"total": len(items),
            "low": sum("low" in i["alerts"] for i in items),
            "expiring": sum("expiring" in i["alerts"] for i in items),
            "expired": sum("expired" in i["alerts"] for i in items)}


@router.get("/items/by-code/{code}")
def by_code(code: str, db: Session = Depends(get_db)):
    """What a scanned QR label points to."""
    it = db.scalar(select(Item).where(Item.code == code.strip().upper()))
    if it is None:
        raise HTTPException(404, "no item with this code")
    return _out(it)


@router.post("/items", status_code=201)
def create_item(data: ItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = _lab_or_404(db, data.lab_id)
    if not _member(lab, user):
        raise HTTPException(403, "only members of the lab can add items to its inventory")
    _check_refs(db, data, lab)
    others = _others(db, data)
    it = Item(**data.model_dump(exclude={"owner_id", "also_from_ids"}), also_from=others or [], code=_new_code(db, lab), created_by_id=user.id,
              owner_id=data.owner_id or user.id)  # whoever registers it is responsible by default
    db.add(it)
    db.flush()
    if data.quantity:
        db.add(StockMovement(item_id=it.id, user_id=user.id, kind="in", delta=data.quantity,
                             quantity_after=data.quantity, note="cadastro"))
    audit(db, user, "inventory.create", it, code=it.code)
    db.commit()
    db.refresh(it)
    return _out(it)


@router.get("/items/{item_id}")
def get_item(item_id: int, db: Session = Depends(get_db)):
    return _out(_item_or_404(db, item_id))


@router.put("/items/{item_id}")
def update_item(item_id: int, data: ItemIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    it = _item_or_404(db, item_id)
    if not _member(it.lab, user):
        raise HTTPException(403, "only members of the lab can edit its inventory")
    if data.lab_id != it.lab_id:
        raise HTTPException(422, "items can't change lab; register a transfer instead")
    _check_refs(db, data, it.lab)
    from .samples import makes_a_loop
    others = _others(db, data)
    if makes_a_loop(db, it.id, [data.parent_id, *(o.id for o in (it.also_from if others is None else others))]):
        raise HTTPException(422, "a origem não pode ser o próprio item nem algo que saiu dele")
    qty_before = it.quantity
    if others is not None:
        it.also_from = others
    for k, v in data.model_dump(exclude={"also_from_ids"}).items():
        setattr(it, k, v)
    if it.quantity != qty_before:  # editing the amount is an adjustment, kept in the history
        db.add(StockMovement(item_id=it.id, user_id=user.id, kind="adjust", delta=it.quantity - qty_before,
                             quantity_after=it.quantity, note="edição"))
    it.updated_at = utcnow()
    it.alert_state = ""
    audit(db, user, "inventory.update", it)
    db.commit()
    return _out(it)


@router.post("/items/{item_id}/movements")
def move_stock(item_id: int, data: MovementIn, _n=Depends(send_notifications_later),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    it = _item_or_404(db, item_id)
    if not _member(it.lab, user):
        raise HTTPException(403, "only members of the lab can use or restock its items")
    if it.status == "disposed":
        raise HTTPException(409, "item was disposed")
    if data.kind == "dispose" and not (is_lab_staff(it.lab, user) or it.owner_id == user.id):
        raise HTTPException(403, "only lab staff or the item's owner can dispose of it")
    if data.kind == "in":
        delta = data.amount
    elif data.kind == "use":
        if data.amount > it.quantity + 1e-12:
            raise HTTPException(409, f"only {it.quantity:g} {it.unit} left")
        delta = -data.amount
    elif data.kind == "adjust":
        delta = data.amount - it.quantity
    else:
        delta = -it.quantity
    record(db, it, user, data.kind, delta, data.note)
    db.commit()
    return _out(it)


def record(db: Session, it: Item, user: User, kind: str, delta: float, note: str = "", entry_id: int | None = None) -> None:
    """Changes the stock and writes it in the history. Who may do it and whether there is enough is checked before."""
    it.quantity = round(it.quantity + delta, 9)
    if kind == "dispose":
        it.status = "disposed"
    elif it.quantity <= 0 and it.kind not in ("sample", "waste"):
        it.status = "empty"
    elif it.status == "empty" and it.quantity > 0:
        it.status = "active"
    if kind == "use" and it.opened_on is None:
        it.opened_on = date.today()
    it.updated_at = utcnow()
    db.add(StockMovement(item_id=it.id, user_id=user.id, kind=kind, delta=delta, quantity_after=it.quantity, note=note, entry_id=entry_id))
    check_item_alerts(db, it)
    audit(db, user, f"inventory.{kind}", it, delta=delta)


@router.get("/items/{item_id}/movements")
def movements(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..notebook.access import Pages

    _item_or_404(db, item_id)
    pages = Pages(db, user)
    rows = db.scalars(select(StockMovement).where(StockMovement.item_id == item_id).order_by(StockMovement.id.desc()))
    return [{"id": m.id, "kind": m.kind, "delta": m.delta, "quantity_after": m.quantity_after, "note": m.note,
             "user": m.user.display_name if m.user else "", "created_at": m.created_at,
             "entry_id": m.entry_id if m.entry_id in pages else None} for m in rows]


@router.post("/items/{item_id}/files", status_code=201)
def add_file(item_id: int, file: UploadFile, kind: Literal["sds", "certificate", "photo", "other"] = "sds",
             user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    it = _item_or_404(db, item_id)
    if not _member(it.lab, user):
        raise HTTPException(403, "only members of the lab can attach files")
    sha, size = storage.store(settings.attachments_dir, file.file)
    name = (file.filename or "arquivo").replace("\\", "/").rsplit("/", 1)[-1][:255]
    it.files.append(ItemFile(kind=kind, filename=name, sha256=sha, size=size, media_type=file.content_type or "application/octet-stream"))
    db.commit()
    return _out(it)


@router.get("/files/{file_id}")
def get_file(file_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    f = db.get(ItemFile, file_id)
    if f is None:
        raise HTTPException(404, "file not found")
    path = storage.path_for(settings.attachments_dir, f.sha256)
    inline = f.media_type in ("application/pdf", "image/png", "image/jpeg", "image/webp")
    return FileResponse(path, media_type=f.media_type if inline else "application/octet-stream", filename=f.filename,
                        content_disposition_type="inline" if inline else "attachment",
                        headers={"X-Content-Type-Options": "nosniff"})


# ---------------------------------------------------------------- reports


@router.get("/export.csv")
def export_csv(lab_id: int | None = None, db: Session = Depends(get_db)):
    items = list_items(lab_id=lab_id, include_inactive=True, db=db)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["código", "tipo", "nome", "CAS", "fórmula", "quantidade", "unidade", "mínimo", "validade", "local",
                "fornecedor", "lote", "GHS", "controlado", "situação"])
    for i in items:
        w.writerow([i["code"], i["kind"], i["name"], i["cas"], i["formula"], i["quantity"], i["unit"], i["min_quantity"] or "",
                    i["expiry_date"] or "", i["location"], i["supplier"], i["lot"], " ".join(i["hazards"]),
                    "sim" if i["controlled"] else "", i["status"]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": attachment_header("inventario.csv")})


@router.get("/controlled.csv")
def controlled_report(start: date, end: date, lab_id: int | None = None, db: Session = Depends(get_db)):
    """Movements of controlled products in a period (for Polícia Federal / Exército reports)."""
    stmt = (select(StockMovement, Item).join(Item, Item.id == StockMovement.item_id)
            .where(Item.controlled.is_(True), StockMovement.created_at >= datetime.combine(start, datetime.min.time()).astimezone(),
                   StockMovement.created_at < datetime.combine(end + timedelta(days=1), datetime.min.time()).astimezone())
            .order_by(StockMovement.created_at))
    if lab_id:
        stmt = stmt.where(Item.lab_id == lab_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["data", "código", "produto", "CAS", "lote", "movimento", "quantidade", "unidade", "saldo", "responsável", "observação"])
    for m, it in db.execute(stmt):
        w.writerow([m.created_at.strftime("%d/%m/%Y %H:%M"), it.code, it.name, it.cas, it.lot, m.kind,
                    f"{m.delta:g}", it.unit, f"{m.quantity_after:g}", m.user.display_name if m.user else "", m.note])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": attachment_header(f"controlados_{start}_{end}.csv")})


@router.get("/radioactive.csv")
def radioactive_report(lab_id: int | None = None, db: Session = Depends(get_db)):
    """Sealed/unsealed sources with today's activity (for the radiation-protection officer / CNEN)."""
    items = [i for i in list_items(lab_id=lab_id, kind="radioactive", include_inactive=True, db=db)]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["código", "nome", "isótopo", "nº série", "selada", "atividade de referência", "data de referência",
                f"atividade em {date.today():%d/%m/%Y}", "atividade (Bq)", "local", "responsável", "licença", "teste de fuga", "situação"])
    for i in items:
        e, a = i["extra"], i["activity"]
        w.writerow([i["code"], i["name"], e.get("isotope", ""), e.get("serial", ""), "sim" if e.get("sealed") else "não",
                    f"{e.get('activity', '')} {e.get('activity_unit', '')}".strip(), e.get("activity_date", ""),
                    f"{a['value']:.4g} {a['unit']}" if a else "", f"{a['bq']:.4g}" if a else "", i["location"],
                    i["owner"]["name"] if i["owner"] else "", e.get("license", ""), e.get("leak_test_due", ""), i["status"]])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": attachment_header("fontes_radioativas.csv")})


@router.get("/isotopes")
def isotopes():
    from .physics import ISOTOPES

    return [{"isotope": k, "half_life": v, "unit": u} for k, (v, u) in ISOTOPES.items()]


# ---------------------------------------------------------------- PubChem lookup


@router.get("/pubchem")
def pubchem(q: str, request: Request):
    """Name, formula and molar mass from PubChem by CAS number or name (public data)."""
    from urllib.parse import quote

    from ..federation.service import http_client

    q = q.strip()
    if not q or len(q) > 100:
        raise HTTPException(422, "search by CAS or name")
    url = (f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{quote(q, safe='')}"
           "/property/IUPACName,Title,MolecularFormula,MolecularWeight/JSON")
    try:
        with http_client(request) as http:
            r = http.get(url)
    except Exception:
        raise HTTPException(502, "PubChem unreachable") from None
    if r.status_code == 404:
        raise HTTPException(404, "not found in PubChem")
    if r.status_code >= 400:
        raise HTTPException(502, f"PubChem error {r.status_code}")
    p = r.json()["PropertyTable"]["Properties"][0]
    out = {"cid": p.get("CID"), "name": p.get("Title") or p.get("IUPACName", ""), "iupac": p.get("IUPACName", ""),
           "formula": p.get("MolecularFormula", ""), "molar_mass": float(p["MolecularWeight"]) if p.get("MolecularWeight") else None,
           "hazards": [], "hazard_statements": "", "signal": "", "ghs_source": ""}
    if p.get("CID"):  # GHS label: pictograms and H statements (best effort: the item is still filled without them)
        try:
            with http_client(request) as http:
                g = http.get(f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/{p['CID']}/JSON",
                             params={"heading": "GHS Classification"})
            if g.status_code == 200:
                out.update(ghs_from_pubchem(g.json()))
        except Exception:  # noqa: BLE001
            pass
    return out


def ghs_from_pubchem(doc: dict) -> dict:
    """GHS classification from a PubChem PUG-View record. PubChem lists one block per source (EU CLP regulation,
    ECHA notifications, Japan…); mixing them over-states the hazards, so the first source that has pictograms is
    used, the same choice PubChem shows at the top of the page."""
    rec = doc.get("Record", {})
    names = {r.get("ReferenceNumber"): r.get("SourceName", "") for r in rec.get("Reference", [])}
    groups: dict[int, dict] = {}

    def infos(x):
        if isinstance(x, dict):
            yield from x.get("Information", [])
            for k, v in x.items():
                if k != "Information":
                    yield from infos(v)
        elif isinstance(x, list):
            for v in x:
                yield from infos(v)

    for info in infos(rec):
        g = groups.setdefault(info.get("ReferenceNumber"), {"pict": [], "h": [], "signal": ""})
        text = json.dumps(info.get("Value", {}))
        if info.get("Name") == "Pictogram(s)":
            g["pict"] = list(dict.fromkeys(g["pict"] + re.findall(r"GHS0\d", text)))
        elif info.get("Name") == "GHS Hazard Statements":
            g["h"] = list(dict.fromkeys(g["h"] + re.findall(r"\bH\d{3}[A-Za-z]{0,2}\b", text)))
        elif info.get("Name") == "Signal":
            g["signal"] = (re.findall(r'"String": "([^"]+)"', text) or [""])[0]
    for ref, g in groups.items():
        if g["pict"] or g["h"]:
            return {"hazards": [c for c in g["pict"] if c in GHS], "hazard_statements": " ".join(g["h"]),
                    "signal": g["signal"], "ghs_source": names.get(ref, "")}
    return {}


# ---------------------------------------------------------------- alerts


def check_item_alerts(db: Session, it: Item) -> bool:
    """Notify lab technicians once when an item becomes low / expiring / expired."""
    state = ",".join(alert_of(it))
    if not state or state == it.alert_state:
        it.alert_state = state
        return False
    new = [a for a in state.split(",") if a not in (it.alert_state or "").split(",")]
    it.alert_state = state
    if not new:
        return False
    people = it.lab.users_with("technician") or it.lab.users_with("head")
    if it.owner and it.owner not in people:
        people.append(it.owner)
    for a in new:
        notify(db, people, f"inventory.{a}", f"/inventory/{it.id}", item=it.name, code=it.code, lab=it.lab.code,
               quantity=f"{it.quantity:g} {it.unit}", expiry=str(it.expiry_date or ""))
    return True


def check_all(db: Session) -> int:
    n = sum(check_item_alerts(db, it) for it in db.scalars(select(Item).where(Item.status == "active")))
    db.commit()
    return n


def start_inventory_worker(app, every_seconds: int = 3600) -> threading.Event:
    stop = threading.Event()

    def loop():
        while not stop.wait(every_seconds):
            try:
                with app.state.sessionmaker() as db:
                    from ..gases.api import check_gases

                    from ..seminars.api import send_reminders

                    if check_all(db) + check_gases(db) + send_reminders(db, app.state.settings):
                        deliver_pending_emails(app.state.sessionmaker, app.state.settings)
            except Exception as e:
                log.warning("inventory alerts: %s", e)

    threading.Thread(target=loop, name="quanta-inventory", daemon=True).start()
    return stop

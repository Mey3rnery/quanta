"""Purchase orders with quotes, and the spending / consumption report.

Flow: a member asks (requested) → the technician or head approves, choosing a quote (approved) → buys it (ordered,
with the purchase order / invoice number) → receives it (received: goes into the inventory). Cancelling is
possible until it is received. The person who asked is warned at each step; the lab staff when someone asks."""

import csv
import io
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..labs.api import is_lab_staff
from ..labs.models import Lab
from ..notebook import storage
from .api import _item_or_404, _lab_or_404, _member, _new_code
from .api_utils import cas_valid
from .models import ITEM_KINDS, Item, Location, OrderQuote, PurchaseOrder, StockMovement

_PT = {"requested": "pedido", "approved": "aprovado", "ordered": "comprado", "received": "recebido", "cancelled": "cancelado"}
_EN = {"requested": "requested", "approved": "approved", "ordered": "ordered", "received": "received", "cancelled": "cancelled"}

router = APIRouter(prefix="/api/inventory", dependencies=[Depends(current_user)])


def _quote(q: OrderQuote) -> dict:
    return {"id": q.id, "supplier": q.supplier, "price": q.price, "notes": q.notes, "chosen": q.chosen,
            "filename": q.filename, "created_at": q.created_at}


def _out(o: PurchaseOrder, user: User) -> dict:
    staff = is_lab_staff(o.lab, user)
    mine = o.requested_by_id == user.id
    open_ = o.status not in ("received", "cancelled")
    return {
        "id": o.id, "lab_id": o.lab_id, "lab_code": o.lab.code, "item_id": o.item_id,
        "item": {"id": o.item.id, "code": o.item.code, "name": o.item.name} if o.item else None,
        "kind": o.kind, "name": o.name, "cas": o.cas, "quantity": o.quantity, "unit": o.unit, "packages": o.packages,
        "supplier": o.supplier, "catalog_number": o.catalog_number, "price": o.price, "currency": o.currency,
        "project_id": o.project_id, "grant_id": o.grant_id, "grant_category": o.grant_category, "reason": o.reason, "reference": o.reference, "status": o.status,
        "status_note": o.status_note,
        "requested_by": o.requested_by.display_name if o.requested_by else "?",
        "decided_by": o.decided_by.display_name if o.decided_by else None,
        "created_at": o.created_at, "approved_at": o.approved_at, "ordered_at": o.ordered_at, "received_at": o.received_at,
        "quotes": [_quote(q) for q in o.quotes],
        "can_edit": open_ and (staff or (mine and o.status == "requested")),
        "can_decide": open_ and staff,
        "can_receive": o.status in ("approved", "ordered") and (staff or mine),
        "can_cancel": open_ and (staff or (mine and o.status == "requested")),
    }


def _order_or_404(db: Session, oid: int, user: User) -> PurchaseOrder:
    o = db.get(PurchaseOrder, oid)
    if o is None or not (_member(o.lab, user) or user.can("admin")):
        raise HTTPException(404, "pedido não encontrado")
    return o


def _staff(lab: Lab) -> list[User]:
    return lab.users_with("technician") or lab.users_with("head")


class OrderIn(BaseModel):
    lab_id: int
    item_id: int | None = None  # buying more of something already in the inventory
    kind: str = "chemical"
    name: str = Field(min_length=1, max_length=300)
    cas: str = Field("", max_length=20)
    quantity: float = Field(1, gt=0)
    unit: str = Field("g", min_length=1, max_length=12)
    packages: int = Field(1, ge=1, le=10000)
    supplier: str = Field("", max_length=120)
    catalog_number: str = Field("", max_length=80)
    price: float | None = Field(None, ge=0)
    currency: str = Field("BRL", min_length=3, max_length=3)
    project_id: int | None = None
    reason: str = Field("", max_length=5000)
    reference: str = Field("", max_length=120)


def _check(db: Session, data: OrderIn, lab: Lab) -> None:
    if data.kind not in ITEM_KINDS:
        raise HTTPException(422, "tipo de item desconhecido")
    if data.cas and not cas_valid(data.cas.strip()):
        raise HTTPException(422, "CAS inválido (o dígito verificador não confere)")
    if data.item_id and _item_or_404(db, data.item_id).lab_id != lab.id:
        raise HTTPException(422, "o item é de outro laboratório")


@router.get("/orders")
def list_orders(lab_id: int | None = None, status: str | None = None, mine: bool = False,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(PurchaseOrder).order_by(PurchaseOrder.id.desc())
    if lab_id:
        stmt = stmt.where(PurchaseOrder.lab_id == lab_id)
    if status == "open":
        stmt = stmt.where(PurchaseOrder.status.in_(("requested", "approved", "ordered")))
    elif status:
        stmt = stmt.where(PurchaseOrder.status == status)
    if mine:
        stmt = stmt.where(PurchaseOrder.requested_by_id == user.id)
    return [_out(o, user) for o in db.scalars(stmt.limit(1000)) if _member(o.lab, user) or user.can("admin")]


@router.post("/orders", status_code=201)
def create_order(data: OrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lab = _lab_or_404(db, data.lab_id)
    if not _member(lab, user) or not user.can("member"):
        raise HTTPException(403, "só membros do laboratório pedem compras")
    _check(db, data, lab)
    o = PurchaseOrder(**data.model_dump(), requested_by_id=user.id)
    o.cas = o.cas.strip()
    db.add(o)
    db.flush()
    who = [u for u in _staff(lab) if u.id != user.id]
    if who:
        notify(db, who, "inventory.order_requested", f"/inventory/orders?open={o.id}", lab=lab.code, item=o.name,
               user=user.display_name)
    audit(db, user, "inventory.order", o, name=o.name)
    db.commit()
    return _out(o, user)


@router.get("/orders/{oid}")
def get_order(oid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _out(_order_or_404(db, oid, user), user)


@router.put("/orders/{oid}")
def update_order(oid: int, data: OrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    o = _order_or_404(db, oid, user)
    if not _out(o, user)["can_edit"]:
        raise HTTPException(403, "este pedido não pode mais ser editado por você")
    if data.lab_id != o.lab_id:
        raise HTTPException(422, "não dá para mudar o laboratório do pedido")
    _check(db, data, o.lab)
    for k, v in data.model_dump(exclude={"lab_id"}).items():
        setattr(o, k, v)
    db.commit()
    return _out(o, user)


@router.post("/orders/{oid}/quotes", status_code=201)
def add_quote(oid: int, supplier: str = Form(min_length=1, max_length=120), price: float = Form(ge=0),
              notes: str = Form("", max_length=2000), file: UploadFile | None = None,
              user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    o = _order_or_404(db, oid, user)
    if not _out(o, user)["can_edit"]:
        raise HTTPException(403, "este pedido não pode mais ser editado por você")
    q = OrderQuote(supplier=supplier.strip(), price=price, notes=notes.strip())
    if file is not None and file.filename:
        q.sha256, _ = storage.store(settings.attachments_dir, file.file)
        q.filename = file.filename.replace("\\", "/").rsplit("/", 1)[-1][:255]
        q.media_type = file.content_type or "application/octet-stream"
    o.quotes.append(q)
    db.commit()
    return _out(o, user)


@router.delete("/orders/{oid}/quotes/{qid}")
def delete_quote(oid: int, qid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    o = _order_or_404(db, oid, user)
    q = next((q for q in o.quotes if q.id == qid), None)
    if q is None:
        raise HTTPException(404, "cotação não encontrada")
    if not _out(o, user)["can_edit"] or (q.chosen and o.status != "requested"):
        raise HTTPException(403, "esta cotação não pode mais ser apagada")
    o.quotes.remove(q)
    db.commit()
    return _out(o, user)


@router.get("/orders/{oid}/quotes/{qid}/file")
def quote_file(oid: int, qid: int, user: User = Depends(current_user), db: Session = Depends(get_db),
               settings: Settings = Depends(get_settings)):
    o = _order_or_404(db, oid, user)
    q = next((q for q in o.quotes if q.id == qid and q.sha256), None)
    if q is None:
        raise HTTPException(404, "arquivo não encontrado")
    inline = q.media_type in ("application/pdf", "image/png", "image/jpeg")
    return FileResponse(storage.path_for(settings.attachments_dir, q.sha256),
                        media_type=q.media_type if inline else "application/octet-stream", filename=q.filename,
                        content_disposition_type="inline" if inline else "attachment",
                        headers={"X-Content-Type-Options": "nosniff"})


class StepIn(BaseModel):
    action: str  # approve | ordered | receive | cancel
    note: str = Field("", max_length=2000)
    quote_id: int | None = None  # approve: the chosen quote
    reference: str = Field("", max_length=120)  # ordered: purchase order / invoice number
    price: float | None = Field(None, ge=0)  # ordered/receive: the final price, if it changed
    # receive
    location_id: int | None = None
    lot: str = Field("", max_length=80)
    expiry_date: date | None = None


@router.post("/orders/{oid}/step")
def step(oid: int, data: StepIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    o = _order_or_404(db, oid, user)
    can = _out(o, user)
    now = utcnow()
    if data.action == "approve":
        if not can["can_decide"] or o.status != "requested":
            raise HTTPException(403, "só o técnico ou o chefe aprova, e só pedidos novos")
        if data.quote_id:
            q = next((q for q in o.quotes if q.id == data.quote_id), None)
            if q is None:
                raise HTTPException(422, "cotação não encontrada")
            for other in o.quotes:
                other.chosen = other is q
            o.supplier, o.price = q.supplier, q.price
        o.status, o.approved_at = "approved", now
    elif data.action == "ordered":
        if not can["can_decide"] or o.status not in ("requested", "approved"):
            raise HTTPException(403, "só o técnico ou o chefe registra a compra")
        o.status, o.ordered_at = "ordered", now
        o.approved_at = o.approved_at or now
        o.reference = data.reference.strip() or o.reference
    elif data.action == "receive":
        if not can["can_receive"]:
            raise HTTPException(403, "este pedido ainda não foi aprovado")
        _receive(db, o, data, user)
        o.status, o.received_at = "received", now
    elif data.action == "cancel":
        if not can["can_cancel"]:
            raise HTTPException(403, "você não pode cancelar este pedido")
        o.status = "cancelled"
    else:
        raise HTTPException(422, "ação desconhecida")
    if data.price is not None and data.action in ("ordered", "receive"):
        o.price = data.price
    o.status_note = data.note.strip() or o.status_note
    if data.action != "receive" or o.requested_by_id != user.id:
        o.decided_by_id = user.id
    if o.requested_by and o.requested_by_id != user.id:
        notify(db, [o.requested_by], "inventory.order_status", f"/inventory/orders?open={o.id}", lab=o.lab.code,
               item=o.name, status=o.status, status_pt=_PT[o.status], status_en=_EN[o.status], by=user.display_name)
    audit(db, user, f"inventory.order.{data.action}", o, name=o.name)
    db.commit()
    return _out(o, user)


def _receive(db: Session, o: PurchaseOrder, data: StepIn, user: User) -> None:
    """Into the inventory: more stock of the same item, or a new item."""
    total = o.quantity * o.packages
    price = data.price if data.price is not None else o.price
    unit_price = price / total if price and total else None
    if data.location_id:
        loc = db.get(Location, data.location_id)
        if loc is None or loc.lab_id != o.lab_id:
            raise HTTPException(422, "local inválido")
    note = f"pedido de compra #{o.id}" + (f" ({o.reference})" if o.reference else "")
    it = o.item
    if it is not None and it.unit == o.unit and it.status != "disposed":
        it.quantity += total
        it.status = "active"
        if data.lot:
            it.lot = data.lot
        if data.expiry_date:
            it.expiry_date = data.expiry_date
        if data.location_id:
            it.location_id = data.location_id
        if unit_price is not None:
            it.unit_price = unit_price
        it.updated_at = utcnow()
        db.add(StockMovement(item_id=it.id, user_id=user.id, kind="in", delta=total, quantity_after=it.quantity, note=note))
        return
    base = it  # reorder in another unit (or of a disposed item): new item, with what we know from the old one
    it = Item(lab_id=o.lab_id, code=_new_code(db, o.lab), kind=o.kind, name=o.name, cas=o.cas, quantity=total,
              unit=o.unit, supplier=o.supplier, catalog_number=o.catalog_number, lot=data.lot,
              expiry_date=data.expiry_date, location_id=data.location_id or (base.location_id if base else None),
              project_id=o.project_id, unit_price=unit_price, created_by_id=user.id,
              owner_id=o.requested_by_id or user.id,
              formula=base.formula if base else "", molar_mass=base.molar_mass if base else None,
              hazards=list(base.hazards or []) if base else [], hazard_statements=base.hazard_statements if base else "",
              controlled=base.controlled if base else False, min_quantity=base.min_quantity if base else None)
    db.add(it)
    db.flush()
    db.add(StockMovement(item_id=it.id, user_id=user.id, kind="in", delta=total, quantity_after=total, note=note))
    o.item_id = it.id


# ---------------------------------------------------------------- costs


def _range(start: date | None, end: date | None, tz: ZoneInfo) -> tuple[datetime, datetime, date, date]:
    """Whole days on the laboratory's clock: in UTC, what arrives after 21h in Brasília would belong to the next day."""
    end = end or utcnow().astimezone(tz).date()
    start = start or end.replace(month=1, day=1)
    return (datetime.combine(start, time.min, tzinfo=tz).astimezone(UTC),
            datetime.combine(end + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC), start, end)


@router.get("/costs")
def costs(lab_id: int | None = None, start: date | None = None, end: date | None = None,
          user: User = Depends(current_user), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)):
    """Spending (orders received in the period) and consumption (stock used, valued at the price paid)."""
    tz = ZoneInfo(settings.timezone)
    t0, t1, start, end = _range(start, end, tz)
    labs = [lab for lab in db.scalars(select(Lab)) if (not lab_id or lab.id == lab_id) and (_member(lab, user) or user.can("admin"))]
    ids = [lab.id for lab in labs]
    orders = list(db.scalars(select(PurchaseOrder).where(PurchaseOrder.lab_id.in_(ids), PurchaseOrder.status == "received",
                                                          PurchaseOrder.received_at >= t0, PurchaseOrder.received_at < t1)))
    by_month: dict[str, float] = defaultdict(float)
    by_supplier: dict[str, float] = defaultdict(float)
    by_project: dict[int | None, float] = defaultdict(float)
    for o in orders:
        by_month[o.received_at.astimezone(tz).strftime("%Y-%m")] += o.price or 0
        by_supplier[o.supplier or "—"] += o.price or 0
        by_project[o.project_id] += o.price or 0
    moves = db.execute(select(StockMovement, Item).join(Item).where(
        Item.lab_id.in_(ids), StockMovement.kind == "use", StockMovement.created_at >= t0, StockMovement.created_at < t1)).all()
    items: dict[int, dict] = {}
    people: dict[str, dict] = defaultdict(lambda: {"uses": 0, "cost": 0.0})
    for m, it in moves:
        used = -m.delta
        cost = used * it.unit_price if it.unit_price is not None else None
        row = items.setdefault(it.id, {"id": it.id, "name": it.name, "code": it.code, "unit": it.unit, "used": 0.0,
                                       "uses": 0, "cost": None if it.unit_price is None else 0.0})
        row["used"] += used
        row["uses"] += 1
        if cost is not None:
            row["cost"] += cost
        who = people[m.user.display_name if m.user else "?"]
        who["uses"] += 1
        who["cost"] += cost or 0
    from ..notebook.access import level
    from ..notebook.models import Project

    names = {p.id: p.name if level(db, user, p.page) else "projeto privado" for p in db.scalars(select(Project).where(Project.id.in_([k for k in by_project if k])))}
    top = sorted(items.values(), key=lambda r: (-(r["cost"] or 0), -r["uses"]))
    pending = db.scalars(select(PurchaseOrder).where(PurchaseOrder.lab_id.in_(ids),
                                                     PurchaseOrder.status.in_(("approved", "ordered")))).all()
    return {
        "start": start, "end": end, "currency": "BRL",
        "spent": sum(o.price or 0 for o in orders), "orders": len(orders),
        "committed": sum(o.price or 0 for o in pending),  # approved/ordered, not received yet
        "by_month": [{"month": k, "total": v} for k, v in sorted(by_month.items())],
        "by_supplier": sorted(({"name": k, "total": v} for k, v in by_supplier.items()), key=lambda r: -r["total"]),
        "by_project": sorted(({"name": names.get(k, "—") if k else "—", "total": v} for k, v in by_project.items()),
                             key=lambda r: -r["total"]),
        "consumption": top[:50],
        "consumption_cost": sum(r["cost"] or 0 for r in items.values()),
        "unpriced": sum(1 for r in items.values() if r["cost"] is None),
        "by_person": sorted(({"name": k, **v} for k, v in people.items()), key=lambda r: (-r["cost"], -r["uses"])),
    }


@router.get("/orders.csv")
def orders_csv(lab_id: int | None = None, start: date | None = None, end: date | None = None,
               user: User = Depends(current_user), db: Session = Depends(get_db),
               settings: Settings = Depends(get_settings)):
    tz = ZoneInfo(settings.timezone)
    t0, t1, start, end = _range(start, end, tz)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["pedido", "laboratório", "item", "CAS", "quantidade", "unidade", "frascos", "fornecedor", "catálogo",
                "preço", "moeda", "situação", "pedido por", "pedido em", "aprovado em", "comprado em", "recebido em",
                "nº pedido/NF", "motivo", "cotações"])
    for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.created_at >= t0, PurchaseOrder.created_at < t1)
                        .order_by(PurchaseOrder.id)):
        if (lab_id and o.lab_id != lab_id) or not (_member(o.lab, user) or user.can("admin")):
            continue
        d = lambda x: x.astimezone(tz).strftime("%d/%m/%Y") if x else ""  # noqa: E731
        w.writerow([o.id, o.lab.code, o.name, o.cas, f"{o.quantity:g}".replace(".", ","), o.unit, o.packages, o.supplier,
                    o.catalog_number, f"{o.price:.2f}".replace(".", ",") if o.price is not None else "", o.currency,
                    o.status, o.requested_by.display_name if o.requested_by else "", d(o.created_at), d(o.approved_at),
                    d(o.ordered_at), d(o.received_at), o.reference, o.reason,
                    " | ".join(f"{q.supplier}: {q.price:.2f}{' (escolhida)' if q.chosen else ''}" for q in o.quotes)])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="pedidos_{start}_{end}.csv"'})

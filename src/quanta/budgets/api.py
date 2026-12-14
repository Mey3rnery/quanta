"""Budgets: what to buy, three or more prices for each thing with their proof, the number the law asks for and the two papers of
UFES filled in. Rules and sources in docs/orcamentos.md."""

import base64
import io
import json
from datetime import date
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..inventory.api import _lab_or_404, _member
from ..inventory.models import Item, OrderQuote, PurchaseOrder
from ..inventory.orders import _staff
from ..labs.api import is_lab_staff
from ..labs.models import Lab
from ..notebook import storage
from . import calc, compare, gov, page, papers, pdf
from .models import Budget, BudgetItem, BudgetPrice, QuoteRequest

router = APIRouter(prefix="/api/budgets", dependencies=[Depends(current_user)])

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)]
Kind = Literal["official", "site", "supplier", "invoice"]
# dispensa by value for purchases (Lei 14.133/2021, art. 75, II); a decree changes it every January
LIMITS = {2026: 65492.11}


class Papers(BaseModel):
    """What goes in the documents besides the list."""

    unit: Text = ""  # the department that asks
    contact: Text = ""
    email: Text = ""
    phone: Text = ""
    purpose: Text = ""
    place: Text = ""
    deadline: Text = ""
    conditions: Text = ""
    siape: Text = ""
    agency: Literal["ufes", "fapes", "capes", "cnpq", "other"] = "ufes"  # who the PDF goes to
    agency_name: Text = ""
    project: Text = ""
    process: Text = ""
    advisor: Text = ""  # who coordinates the project, and signs


class BudgetIn(BaseModel):
    lab_id: int
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    uasg: Annotated[str, StringConstraints(pattern=r"^\d{4,6}$")] = gov.UFES
    form: Papers = Papers()
    done: list[Annotated[str, StringConstraints(max_length=20)]] = Field([], max_length=20)


class ItemIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    details: Text = ""
    quantity: float = Field(1, gt=0, le=1e9)
    unit: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)] = "un"
    catmat: int | None = None
    method: Literal["auto", "mean", "median", "lowest"] = "auto"
    why: Text = ""


def _today(settings: Settings) -> date:
    return utcnow().astimezone(ZoneInfo(settings.timezone)).date()


def _budget(db: Session, bid: int, user: User, change: bool = False) -> Budget:
    b = db.get(Budget, bid)
    if b is None or not _member(b.lab, user):
        raise HTTPException(404, "orçamento não encontrado")
    if change and not user.can("member"):
        raise HTTPException(403, "visitantes não mudam orçamentos")
    return b


def _item(db: Session, iid: int, user: User, change: bool = True) -> BudgetItem:
    i = db.get(BudgetItem, iid)
    if i is None:
        raise HTTPException(404, "item não encontrado")
    _budget(db, i.budget_id, user, change)
    return i


def _price(db: Session, pid: int, user: User, change: bool = True) -> BudgetPrice:
    p = db.get(BudgetPrice, pid)
    if p is None:
        raise HTTPException(404, "preço não encontrado")
    _item(db, p.item_id, user, change)
    return p


def _offer(i: BudgetItem, p: BudgetPrice) -> dict:
    """For what came from a store: price per kilo, litre or piece, and whether it looks like another thing."""
    name = p.about.split("\n")[0] if p.kind == "site" else ""
    if not name:
        return {"per": None, "other": False, "unsigned": False}
    per = compare.per_unit(name, p.price)
    return {"per": {**per, "price": calc.money(per["price"])} if per else None, "other": compare.same({"name": f"{i.name} {i.details}"}, {"name": name}) == "no",
            "unsigned": page.market(p.url) and (not p.cnpj or p.supplier.lower() == page.host(p.url))}  # who sells there is not the site: their CNPJ has to be looked for


def item_out(i: BudgetItem, today: date) -> dict:
    kept = [p for p in i.prices if not p.left_out]
    s = calc.summary([p.price for p in kept], i.method)
    odd = dict(zip([p.id for p in kept], calc.far([p.price for p in kept]), strict=True))
    prices = [{"id": p.id, "kind": p.kind, "supplier": p.supplier, "cnpj": p.cnpj, "price": p.price, "freight": p.freight, "day": p.day, "seen_at": p.seen_at, "url": p.url, "about": p.about,
               "ref": p.ref, "reason": p.reason, "left_out": p.left_out, "filename": p.filename, "picture": bool(p.shot) or p.media_type.startswith(("image/", "application/pdf")), "user": p.user.display_name if p.user else "",
               "old": calc.old(p.kind, p.day, today), "far": odd.get(p.id, ""), **_offer(i, p)} for p in i.prices]
    sellers = [p.cnpj or gov.plain(p.supplier) for p in kept if p.kind in ("site", "supplier")]
    missing = []
    if len(kept) < 3 and not i.why:
        missing.append("prices")
    if any(p.kind == "supplier" for p in kept) and sum(p.kind == "supplier" for p in kept) == len(kept) < 3 and i.why:
        missing.append("suppliers")  # asking suppliers only, the law wants three even with a reason
    if any(not p.sha256 and not p.url for p in kept):
        missing.append("proof")
    if any(p["old"] and not p["left_out"] for p in prices):
        missing.append("old")
    if any(p.kind == "supplier" and not p.reason for p in kept):
        missing.append("reason")
    if any(p.kind == "supplier" and not p.cnpj for p in kept):
        missing.append("cnpj")
    if len(set(sellers)) < len(sellers):
        missing.append("twice")
    return {"id": i.id, "name": i.name, "details": i.details, "quantity": i.quantity, "unit": i.unit, "catmat": i.catmat, "method": i.method, "why": i.why, "order_id": i.order_id,
            "order_status": i.order.status if i.order else None, "prices": prices, "stats": s, "total": calc.money(s["value"] * i.quantity) if s["value"] is not None else None, "missing": missing}


def request_out(r: QuoteRequest, today: date) -> dict:
    """With what the proposal lacks: IN 65/2021, art. 5, § 2, II."""
    mine = {i.id: p.price for i in r.budget.items for p in i.prices if p.request_id == r.id}
    asked = [i.id for i in r.budget.items if i.id in r.item_ids]
    missing, total = [], calc.money(sum(calc.money(mine[i.id] * i.quantity) for i in r.budget.items if i.id in mine))
    if r.state == "answered":
        p = r.proposal or {}
        missing = [k for k in ("cnpj", "person", "phone", "address") if not p.get(k)]
        if not r.sha256:
            missing.append("file")
        if p.get("total") and abs(p["total"] - total) > 0.05:
            missing.append("sum")
        if p.get("valid") and p["valid"] < today.isoformat():
            missing.append("expired")
        if len(mine) < len(asked):
            missing.append("items")
    if not r.reason:
        missing.append("reason")
    return {**{k: getattr(r, k) for k in ("id", "supplier_id", "name", "email", "reason", "how", "state", "subject", "body", "due", "sent_at", "reminded_at", "reply", "proposal", "answered_at", "filename")},
            "item_ids": asked, "sent_by_id": r.sent_by_id, "sent_by": r.sent_by.display_name if r.sent_by else "", "sent_file": bool(r.sent_sha), "late": r.state == "waiting" and r.due is not None and r.due < today,
            "prices": mine, "total": total, "missing": missing}


def _in_stock(db: Session, b: Budget) -> dict[int, list[dict]]:
    """What the laboratory already has with the same words in the name."""
    have = [(gov.plain(x.name), x) for x in db.scalars(select(Item).where(Item.lab_id == b.lab_id, Item.status == "active", Item.quantity > 0, Item.kind.not_in(("sample", "waste"))))]
    out = {}
    for i in b.items:
        words = [gov._stem(w) for w in gov.plain(i.name).replace(",", " ").split() if len(w) > 2][:3]
        out[i.id] = [{"id": x.id, "name": x.name, "quantity": x.quantity, "unit": x.unit} for name, x in have if words and all(w in name for w in words)][:4]
    return out


def _alike(b: Budget) -> list[list[int]]:
    """Items that came from stores and may be one same thing under two names: whoever is looking decides."""
    asked = {x for r in b.requests for x in r.item_ids}
    free = [i for i in b.items if i.order_id is None and i.id not in asked and any(p.kind == "site" for p in i.prices)]
    groups: list[list[BudgetItem]] = []
    for i in free:
        one = {"name": f"{i.name} {i.details}"}
        home = next((g for g in groups if any(compare.same(one, {"name": f"{o.name} {o.details}"}) != "no" for o in g)), None)
        groups.append([i]) if home is None else home.append(i)
    return [[i.id for i in g] for g in groups if len(g) > 1]


def _buy(b: Budget, today: date) -> dict | None:
    """Where to buy with the prices of the list, freight included. What the government paid can't be bought at that price, and an old price may be gone."""
    rows, at = [], {}
    for i in b.items:
        offers, freight = {}, {}
        for p in i.prices:
            if p.kind not in ("site", "supplier") or p.left_out or calc.old(p.kind, p.day, today):
                continue
            who, value = p.cnpj or gov.plain(p.supplier), calc.money(p.price * i.quantity)
            if who not in offers or value < offers[who]:
                offers[who], at[i.id, who] = value, p
            if p.freight is not None:
                freight[who] = max(freight.get(who, 0), p.freight)
        rows.append({"id": i.id, "offers": offers, "freight": freight})
    if not any(len(r["offers"]) > 1 for r in rows):
        return None
    stores: dict[str, dict] = {}
    for iid, who in calc.best_buy(rows):
        p = at[iid, who]
        s = stores.setdefault(who, {"supplier": p.supplier, "items": [], "freight": None, "goods": 0.0})
        s["items"].append({"id": iid, "name": p.item.name, "total": calc.money(p.price * p.item.quantity), "url": p.url})
        s["goods"] = calc.money(s["goods"] + p.price * p.item.quantity)
    for who, s in stores.items():  # the same the plan counted: the largest this store asked in the list
        known = [r["freight"][who] for r in rows if who in r["freight"]]
        s["freight"] = max(known) if known else None
    out = sorted(stores.values(), key=lambda s: -s["goods"])
    return {"stores": out, "total": calc.money(sum(s["goods"] + (s["freight"] or 0) for s in out)), "unknown": sum(s["freight"] is None for s in out), "without": [i.name for i, r in zip(b.items, rows, strict=True) if not r["offers"]]}


def _out(b: Budget, user: User, db: Session, settings: Settings) -> dict:
    today = _today(settings)
    stock = _in_stock(db, b)
    items = [{**item_out(i, today), "stock": stock[i.id]} for i in b.items]
    total = calc.money(sum(i["total"] or 0 for i in items))
    return {"id": b.id, "lab_id": b.lab_id, "lab_code": b.lab.code, "title": b.title, "uasg": b.uasg, "form": Papers(**(b.form or {})).model_dump(), "done": b.done,
            "created_by": b.created_by.display_name if b.created_by else "", "created_at": b.created_at, "updated_at": b.updated_at, "items": items, "total": total, "alike": _alike(b), "buy": _buy(b, today),
            "requests": [request_out(r, today) for r in b.requests],
            "limit": LIMITS.get(today.year), "can_edit": user.can("member"), "can_delete": b.created_by_id == user.id or is_lab_staff(b.lab, user)}


def _saved(db: Session, b: Budget, user: User, settings: Settings) -> dict:
    b.updated_at = utcnow()
    db.commit()
    db.refresh(b)
    return _out(b, user, db, settings)


def _gov(ask, *a, **kw):
    try:
        return ask(*a, **kw)
    except gov.Away as e:
        raise HTTPException(503, str(e)) from e


# ---------------------------------------------------------------- the government's data


@router.get("/catalog")
def catalog(q: str, settings: Settings = Depends(get_settings)):
    """Kinds of material by name. The first time it brings the whole list (some 10 s)."""
    return _gov(gov.search, settings.data_dir, q)


@router.get("/catalog/{kind}/items")
def catalog_items(kind: int):
    return _gov(gov.items, kind)


@router.get("/paid")
def paid(code: int, by_kind: bool = False, uf: Annotated[str, StringConstraints(pattern=r"^([A-Z]{2})?$")] = ""):
    rows = _gov(gov.prices, code, by_kind, uf)
    return [{k: v for k, v in r.items() if k != "raw"} for r in rows[:1500]]


@router.get("/atas")
def atas(q: str = "", uasg: Annotated[str, StringConstraints(pattern=r"^\d{4,6}$")] = gov.UFES, code: int | None = None):
    return _gov(gov.in_atas, uasg, q, code)


# ---------------------------------------------------------------- the list


@router.get("")
def budgets(user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    today, out = _today(settings), []
    for b in db.scalars(select(Budget).order_by(Budget.updated_at.desc()).limit(500)):
        if _member(b.lab, user):
            items = [item_out(i, today) for i in b.items]
            out.append({"id": b.id, "title": b.title, "lab_code": b.lab.code, "created_by": b.created_by.display_name if b.created_by else "", "updated_at": b.updated_at,
                        "items": len(items), "ready": sum(not i["missing"] for i in items), "total": calc.money(sum(i["total"] or 0 for i in items))})
    return out


@router.post("", status_code=201)
def create(data: BudgetIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    lab = _lab_or_404(db, data.lab_id)
    if not _member(lab, user) or not user.can("member"):
        raise HTTPException(403, "só membros do laboratório fazem orçamentos")
    if not data.form.contact:  # the last one of this person says who they are
        last = db.scalar(select(Budget).where(Budget.created_by_id == user.id).order_by(Budget.id.desc()).limit(1))
        old = Papers(**(last.form or {})) if last else Papers(contact=user.display_name, email=user.email or "", unit=lab.name)
        data.form = data.form.model_copy(update={k: getattr(old, k) for k in ("unit", "contact", "email", "phone", "siape", "place", "agency", "agency_name", "project", "process", "advisor")})
        data.uasg = last.uasg if last else data.uasg
    b = Budget(**data.model_dump(), created_by_id=user.id)
    db.add(b)
    db.flush()
    audit(db, user, "budget.create", b, title=b.title)
    return _saved(db, b, user, settings)


@router.get("/{bid}")
def get(bid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return _out(_budget(db, bid, user), user, db, settings)


@router.put("/{bid}")
def update(bid: int, data: BudgetIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    b = _budget(db, bid, user, change=True)
    if data.lab_id != b.lab_id:
        raise HTTPException(422, "não dá para mudar o laboratório do orçamento")
    b.title, b.uasg, b.form, b.done = data.title, data.uasg, data.form.model_dump(), data.done
    return _saved(db, b, user, settings)


@router.delete("/{bid}", status_code=204)
def delete(bid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    b = _budget(db, bid, user, change=True)
    if b.created_by_id != user.id and not is_lab_staff(b.lab, user):
        raise HTTPException(403, "só quem criou, o técnico ou o chefe apaga o orçamento")
    audit(db, user, "budget.delete", b, title=b.title)
    db.delete(b)
    db.commit()


class ListIn(BaseModel):
    text: str = Field("", max_length=100_000)
    low_stock: bool = False  # what is at or under its minimum in the inventory


@router.post("/{bid}/items", status_code=201)
def add_items(bid: int, data: ListIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    b = _budget(db, bid, user, change=True)
    rows = calc.read_list(data.text)
    if data.low_stock:
        have = {gov.plain(i.name) for i in b.items}
        for x in db.scalars(select(Item).where(Item.lab_id == b.lab_id, Item.status == "active", Item.min_quantity.is_not(None), Item.quantity <= Item.min_quantity).order_by(Item.name)):
            if gov.plain(x.name) not in have:
                rows.append({"name": x.name, "quantity": max(round(2 * x.min_quantity - x.quantity, 6), x.min_quantity) or 1, "unit": x.unit})
    if len(b.items) + len(rows) > 500:
        raise HTTPException(422, "no máximo 500 itens por orçamento")
    for n, r in enumerate(rows, start=max((i.position for i in b.items), default=0) + 1):
        b.items.append(BudgetItem(position=n, **r))
    return _saved(db, b, user, settings)


class OrderIn(BaseModel):
    ids: list[int]


@router.put("/{bid}/order")
def reorder(bid: int, data: OrderIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    b = _budget(db, bid, user, change=True)
    if sorted(data.ids) != sorted(i.id for i in b.items):
        raise HTTPException(409, "a lista mudou; abra de novo")
    for i in b.items:
        i.position = data.ids.index(i.id) + 1
    return _saved(db, b, user, settings)


@router.put("/items/{iid}")
def change_item(iid: int, data: ItemIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    i = _item(db, iid, user)
    for k, v in data.model_dump().items():
        setattr(i, k, v)
    return _saved(db, i.budget, user, settings)


@router.delete("/items/{iid}")
def remove_item(iid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    b = (i := _item(db, iid, user)).budget
    b.items.remove(i)
    return _saved(db, b, user, settings)


# ---------------------------------------------------------------- prices


class OfficialIn(BaseModel):
    code: int
    by_kind: bool = False
    uf: str = ""
    ids: list[str] = Field(min_length=1, max_length=50)


@router.post("/items/{iid}/official", status_code=201)
def add_official(iid: int, data: OfficialIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The chosen purchases, asked again from the source: the record it answers is the proof, kept as a file."""
    i = _item(db, iid, user)
    had = {p.ref for p in i.prices}
    found = {r["id"]: r for r in _gov(gov.prices, data.code, data.by_kind, data.uf)}
    if gone := [x for x in data.ids if x not in found]:
        raise HTTPException(409, f"{len(gone)} preço(s) não estão mais na base do governo; busque de novo")
    for r in (found[x] for x in data.ids if x not in had):
        record = json.dumps({"fonte": gov.BASE, "consulta": r["url"], "acesso": utcnow().isoformat(), "registro": r["raw"]}, ensure_ascii=False, indent=1).encode()
        sha, _ = storage.store(settings.attachments_dir, io.BytesIO(record))
        about = " · ".join(x for x in (r["brand"], r["pack"], f"{r['quantity']:g} comprados por {r['org']}" + (f" ({r['uf']})" if r["uf"] else "")) if x)
        i.prices.append(BudgetPrice(kind="official", supplier=r["supplier"][:200] or "—", cnpj=r["cnpj"][:20], price=r["price"], day=date.fromisoformat(r["date"][:10]), url=r["url"][:1000],
                                    about=f"{about}\n{r['description']}", ref=r["id"], filename=f"compras-gov-{r['id']}.json", sha256=sha, media_type="application/json", user_id=user.id))
    if not data.by_kind and i.catmat is None:
        i.catmat = data.code
    return _saved(db, i.budget, user, settings)


@router.post("/items/{iid}/prices", status_code=201)
def add_price(iid: int, kind: Kind = Form(), supplier: str = Form(min_length=1, max_length=200), price: float = Form(gt=0, le=1e10), day: date = Form(), cnpj: str = Form("", max_length=20),
              freight: float | None = Form(None, ge=0, le=1e9), url: str = Form("", max_length=1000), about: str = Form("", max_length=2000), reason: str = Form("", max_length=2000), file: UploadFile | None = None,
              user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    i = _item(db, iid, user)
    _sane(cnpj, url, day, settings)
    p = BudgetPrice(kind=kind, supplier=supplier.strip(), price=price, freight=freight, day=day, cnpj=cnpj.strip(), url=url.strip(), about=about.strip(), reason=reason.strip(), user_id=user.id)
    _attach(p, file, settings)
    if kind == "site" and not p.sha256:
        _keep_page(p, settings)
    i.prices.append(p)
    return _saved(db, i.budget, user, settings)


def _keep_page(p: BudgetPrice, settings: Settings) -> None:
    """Without a print, the page as it was read is the proof."""
    if p.url and (data := page.kept(p.url)):
        _page_proof(p, data, settings)


def _page_proof(p: BudgetPrice, data: bytes, settings: Settings) -> None:
    p.sha256, _ = storage.store(settings.attachments_dir, io.BytesIO(data))
    p.filename, p.media_type = "pagina-" + "".join(c if c.isalnum() or c in ".-" else "-" for c in p.supplier)[:60] + ".html", "text/html"


class PageIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=1000)]


@router.post("/page")
def read_page(data: PageIn, settings: Settings = Depends(get_settings)):
    """What the page of a product says. Nothing is written down yet."""
    try:
        return page.look(data.url, settings.mail_allow_private_hosts)
    except page.Unreadable as e:
        raise HTTPException(422, str(e)) from None


class LinksIn(BaseModel):
    urls: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=1000)]] = Field(min_length=1, max_length=15)


@router.post("/{bid}/links", status_code=201)
def add_links(bid: int, data: LinksIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Each link becomes an item with its first price. The links of one same product fall in one item."""
    b, failed, new = _budget(db, bid, user, change=True), [], []
    for url in dict.fromkeys(data.urls):
        try:
            f = page.look(url, settings.mail_allow_private_hosts)
            if not f["name"] or not f["price"]:
                raise page.Unreadable("não achei o preço nesta página. Adicione o item e o preço à mão")
        except page.Unreadable as e:
            failed.append({"url": url, "error": str(e)})
            continue
        item = next((i for i, g in new if compare.same(f, g) == "yes"), None)
        if item is None:
            item = BudgetItem(position=max((i.position for i in b.items), default=0) + 1, name=f["name"], details="", quantity=1, unit="un", method="auto", why="")
            b.items.append(item)
        new.append((item, f))
        p = BudgetPrice(kind="site", supplier=f["seller"], cnpj=f["cnpj"], price=f["price"], day=_today(settings), url=f["url"][:1000], about=_about(f, f["price"]), ref=f["ean"], user_id=user.id)
        _keep_page(p, settings)
        item.prices.append(p)
    return {**_saved(db, b, user, settings), "failed": failed}


def _about(f: dict, price: float) -> str:
    return f["name"] + (f"\nPreço só à vista (Pix); o normal é {papers.brl(f['full'])}" if f["full"] and price == f["price"] else "")


class SeenIn(BaseModel):
    """A page open in the store window of the app, sent when the person clicks "add"."""

    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=8000, pattern=r"^https?://")]
    html: str = Field(min_length=1, max_length=page.MAX)
    item: int | None = None  # nothing: a new item
    price: float | None = Field(None, gt=0, le=1e10)  # typed, when the page doesn't say it
    shot: str | None = Field(None, max_length=24 * 1024 * 1024)  # the picture of the page, in base64


def _shot(p: BudgetPrice, data: str | None, settings: Settings) -> bool:
    try:
        pic = pdf.picture(base64.b64decode(data or "", validate=True)) if data else None
    except ValueError:
        pic = None
    if pic:
        p.shot, _ = storage.store(settings.attachments_dir, io.BytesIO(pic))
    return bool(pic)


class ShotIn(BaseModel):
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=8000, pattern=r"^https?://")]
    html: str = Field(min_length=1, max_length=page.MAX)
    shot: str = Field(min_length=1, max_length=24 * 1024 * 1024)


@router.post("/prices/{pid}/shot")
def add_shot(pid: int, data: ShotIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The picture that was missing. The store may ask another price by now: the picture must show the one written down."""
    p = _price(db, pid, user)
    if p.kind != "site" or page.host(data.url) != page.host(p.url):
        raise HTTPException(422, "esta não é a loja deste preço. Volte à página do produto")
    f = page.read(data.html.encode("utf-8", "replace"), data.url, "utf-8")
    if f["price"] and p.price not in (f["price"], f["full"]):
        return {"ok": False, "now": f["price"], "budget": None}
    if not _shot(p, data.shot, settings):
        raise HTTPException(422, "a imagem da página não veio. Tente de novo")
    p.seen_at, p.day = utcnow(), _today(settings)
    return {"ok": True, "now": None, "budget": _saved(db, p.item.budget, user, settings)}


@router.post("/{bid}/seen")
def add_seen(bid: int, data: SeenIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """No network here: the person is looking at the page. `added` stays empty when the price has to be typed."""
    b = _budget(db, bid, user, change=True)
    raw = data.html.encode("utf-8", "replace")
    f = page.read(raw, data.url, "utf-8")
    url, price = page.short(data.url), data.price or f["price"]
    item = None
    if data.item is not None and (item := next((i for i in b.items if i.id == data.item), None)) is None:
        raise HTTPException(404, "este item saiu do orçamento")
    if any(p.url == url and (data.price is None or p.price == price) for i in ([item] if item else b.items) for p in i.prices):
        raise HTTPException(409, "este produto já está no orçamento")
    if not f["name"] or not price:
        return {"added": None, "name": f["name"], "budget": None}
    if item is None:
        item = next((i for i in b.items if any(p.kind == "site" and compare.same(f, {"name": p.about.split("\n")[0], "ean": p.ref}) == "yes" for p in i.prices)), None)
    if item is None:
        item = BudgetItem(position=max((i.position for i in b.items), default=0) + 1, name=f["name"], details="", quantity=1, unit="un", method="auto", why="")
        b.items.append(item)
    p = BudgetPrice(kind="site", supplier=f["seller"], cnpj=f["cnpj"], price=price, day=_today(settings), url=url, about=_about(f, price), ref=f["ean"], user_id=user.id)
    _page_proof(p, raw, settings)
    _shot(p, data.shot, settings)
    item.prices.append(p)
    other = bool(_offer(item, p)["other"])
    return {"budget": _saved(db, b, user, settings), "name": f["name"],
            "added": {"item": item.name, "price": price, "seller": f["seller"], "other": other, "out": f["available"] is False, "from": bool(f["from"]) and data.price is None, "full": f["full"] if price == f["price"] else None, "unsigned": page.market(url) and not f["cnpj"],
                      "alike": any(item.id in g for g in _alike(b))}}


def _sane(cnpj: str, url: str, day: date, settings: Settings) -> None:
    if cnpj.strip() and not calc.cnpj_valid(cnpj):
        raise HTTPException(422, "CNPJ ou CPF inválido: confira os números")
    if url.strip() and not url.strip().lower().startswith(("http://", "https://")):
        raise HTTPException(422, "o link precisa começar com http:// ou https://")
    if day > _today(settings):
        raise HTTPException(422, "a data do preço está no futuro")


def _attach(p: BudgetPrice, file: UploadFile | None, settings: Settings) -> None:
    if file is not None and file.filename:
        p.sha256, _ = storage.store(settings.attachments_dir, file.file)
        p.filename = file.filename.replace("\\", "/").rsplit("/", 1)[-1][:255]
        p.media_type = (file.content_type or "application/octet-stream")[:100]


class PriceIn(BaseModel):
    """What may change after it is written down. Taking a price out needs a reason, which goes in the document."""

    supplier: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    price: float | None = Field(None, gt=0, le=1e10)
    day: date | None = None
    about: Text | None = None
    freight: float | None = Field(None, ge=0, le=1e9)
    left_out: Text | None = None
    reason: Text | None = None
    cnpj: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] | None = None


@router.put("/prices/{pid}")
def change_price(pid: int, data: PriceIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = _price(db, pid, user)
    _sane(data.cnpj or "", "", data.day or p.day, settings)
    if p.kind == "official" and data.model_dump(include={"supplier", "price", "day", "about", "cnpj"}, exclude_none=True):
        raise HTTPException(422, "este preço veio do registro oficial e não pode ser mudado")
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    if "freight" in data.model_fields_set:  # this one may go back to "not known"
        p.freight = data.freight
    return _saved(db, p.item.budget, user, settings)


@router.get("/prices/{pid}/page")
def read_again(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """What the page kept as proof says, to correct the price with."""
    p = _price(db, pid, user, change=False)
    if not p.sha256 or p.media_type != "text/html" or p.kind != "site":
        raise HTTPException(404, "este preço não tem a página guardada")
    return page.read(storage.path_for(settings.attachments_dir, p.sha256).read_bytes(), p.url)


@router.get("/items/{iid}/before")
def before(iid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What was found or paid for the same thing: other price surveys this person sees and the orders of the laboratory."""
    i = _item(db, iid, user, change=False)
    me, labs = {"name": f"{i.name} {i.details}"}, {}
    out = []
    rows = select(BudgetPrice).join(BudgetItem).where(BudgetItem.budget_id != i.budget_id, BudgetPrice.kind != "official", BudgetPrice.left_out == "").order_by(BudgetPrice.day.desc()).limit(4000)
    for p in db.scalars(rows):
        lab = p.item.budget.lab
        if lab.id not in labs:
            labs[lab.id] = _member(lab, user)
        if labs[lab.id] and (i.catmat and p.item.catmat == i.catmat or compare.same(me, {"name": f"{p.item.name} {p.item.details}"}) == "yes"):
            out.append({"price": p.price, "unit": p.item.unit, "day": p.day, "supplier": p.supplier, "where": p.item.budget.title, "to": f"/budgets/{p.item.budget_id}", "bought": False})
    for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.lab_id == i.budget.lab_id, PurchaseOrder.status.in_(("ordered", "received")), PurchaseOrder.price.is_not(None), PurchaseOrder.currency == "BRL").order_by(PurchaseOrder.id.desc()).limit(2000)):
        if o.id != i.order_id and compare.same(me, {"name": o.name}) == "yes":
            # an order may be many packages of some amount: the price of one package
            out.append({"price": calc.money(o.price / max(o.packages, 1)), "unit": "un" if o.quantity == 1 else f"{o.quantity:g} {o.unit}", "day": o.created_at.date(), "supplier": o.supplier or "", "where": "", "to": f"/inventory/orders?open={o.id}", "bought": True})
    return sorted(out, key=lambda x: x["day"], reverse=True)[:30]


@router.post("/prices/{pid}/split")
def split(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """It was another thing after all: the price goes to an item of its own."""
    p = _price(db, pid, user)
    b, old = p.item.budget, p.item
    if p.request_id:
        raise HTTPException(409, "este preço veio de um pedido de cotação e fica no item pedido")
    if len(old.prices) < 2:
        raise HTTPException(409, "este já é o único preço do item")
    new = BudgetItem(position=max(i.position for i in b.items) + 1, name=(p.about.split("\n")[0] or old.name)[:300], details="", quantity=old.quantity, unit=old.unit, method="auto", why="")
    b.items.append(new)
    new.prices.append(p)
    return _saved(db, b, user, settings)


class MergeIn(BaseModel):
    ids: list[int] = Field(min_length=2, max_length=50)


@router.post("/{bid}/merge")
def merge(bid: int, data: MergeIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The same thing under several names: all the prices go to the first of them."""
    b = _budget(db, bid, user, change=True)
    chosen = [i for i in b.items if i.id in data.ids]
    if len(chosen) != len(set(data.ids)):
        raise HTTPException(404, "um destes itens saiu do orçamento")
    first, rest = chosen[0], chosen[1:]
    if any(i.order_id for i in rest):
        raise HTTPException(409, "um destes itens já virou pedido de compra")
    if any(i.id in r.item_ids for i in rest for r in b.requests):
        raise HTTPException(409, "um destes itens já foi num pedido de cotação a fornecedores e precisa continuar na lista")
    for i in rest:
        for p in list(i.prices):
            first.prices.append(p)
        first.catmat, first.details, first.why = first.catmat or i.catmat, first.details or i.details, first.why or i.why
    db.flush()  # the prices have moved before their old items go
    for i in rest:
        db.refresh(i)
        b.items.remove(i)
    return _saved(db, b, user, settings)


@router.post("/prices/{pid}/file")
def price_proof(pid: int, file: UploadFile, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = _price(db, pid, user)
    if p.kind == "official":
        raise HTTPException(422, "este preço já tem o registro oficial como comprovante")
    _attach(p, file, settings)
    return _saved(db, p.item.budget, user, settings)


@router.delete("/prices/{pid}")
def remove_price(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = _price(db, pid, user)
    b = p.item.budget
    p.item.prices.remove(p)
    return _saved(db, b, user, settings)


@router.get("/prices/{pid}/file")
def proof(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = _price(db, pid, user, change=False)
    if not p.sha256:
        raise HTTPException(404, "este preço não tem arquivo")
    inline = p.media_type in ("application/pdf", "image/png", "image/jpeg", "application/json")
    return FileResponse(storage.path_for(settings.attachments_dir, p.sha256), media_type=p.media_type if inline else "application/octet-stream", filename=p.filename,
                        content_disposition_type="inline" if inline else "attachment", headers={"X-Content-Type-Options": "nosniff"})


# ---------------------------------------------------------------- what comes out


@router.post("/items/{iid}/buy")
def buy(iid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Becomes a purchase order of the lab, with these prices as its quotes."""
    i = _item(db, iid, user)
    if i.order is not None and i.order.status != "cancelled":
        raise HTTPException(409, "este item já virou um pedido de compra")
    kept = sorted((p for p in i.prices if not p.left_out), key=lambda p: p.price)
    total = item_out(i, _today(settings))["total"]
    whole = float(i.quantity).is_integer() and i.quantity <= 10000
    o = PurchaseOrder(lab_id=i.budget.lab_id, kind="consumable", name=i.name, quantity=1 if whole else i.quantity, packages=int(i.quantity) if whole else 1, unit=i.unit[:12], price=total,
                      reason=f"orçamento #{i.budget_id}: {i.budget.title}", requested_by_id=user.id)
    for p in kept:
        o.quotes.append(OrderQuote(supplier=p.supplier[:120], price=calc.money(p.price * i.quantity), notes=(p.url or p.about)[:2000], filename=p.filename, sha256=p.sha256, media_type=p.media_type))
    db.add(o)
    db.flush()
    i.order = o
    lab: Lab = i.budget.lab
    if who := [u for u in _staff(lab) if u.id != user.id]:
        notify(db, who, "inventory.order_requested", f"/inventory/orders?open={o.id}", lab=lab.code, item=o.name, user=user.display_name)
    audit(db, user, "inventory.order", o, name=o.name)
    return _saved(db, i.budget, user, settings)


@router.get("/{bid}/paper/{what}")
def paper(bid: int, what: Literal["send.pdf", "request.docx", "survey.docx", "survey.xlsx", "proofs.zip"], user: User = Depends(current_user), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)):
    b = _budget(db, bid, user)
    if not b.items:
        raise HTTPException(422, "a lista ainda está vazia")
    today = _today(settings)
    make, name, media = {
        "send.pdf": (pdf.make, "pesquisa-de-precos.pdf", "application/pdf"),
        "request.docx": (papers.request, "solicitacao-de-orcamento.docx", papers.DOCX), "survey.docx": (papers.survey, "pesquisa-de-precos.docx", papers.DOCX),
        "survey.xlsx": (papers.sheet, "pesquisa-de-precos.xlsx", papers.XLSX), "proofs.zip": (papers.proofs, "comprovantes.zip", "application/zip"),
    }[what]
    data = make(b, [item_out(i, today) for i in b.items], today, settings)
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})

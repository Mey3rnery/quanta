"""Lab inventory: chemicals, consumables, samples and parts, where they are and how much is left."""

from datetime import date, datetime

from sqlalchemy import Column, Table, JSON, Date, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..labs.models import Lab

ITEM_KINDS = ("chemical", "material", "radioactive", "consumable", "sample", "part", "software", "waste")
ITEM_STATUS = ("active", "empty", "disposed")
MOVEMENT_KINDS = ("in", "use", "adjust", "dispose")
# GHS pictograms (UN Globally Harmonized System)
GHS = {
    "GHS01": "explosive", "GHS02": "flammable", "GHS03": "oxidizing", "GHS04": "compressed_gas",
    "GHS05": "corrosive", "GHS06": "toxic", "GHS07": "harmful", "GHS08": "health_hazard", "GHS09": "environment",
}


class Location(Base):
    """Room › cabinet › shelf… (a tree per lab)."""

    __tablename__ = "inventory_locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_locations.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30), default="")  # room, cabinet, fridge, freezer, glovebox…
    notes: Mapped[str] = mapped_column(Text, default="")

    parent: Mapped["Location | None"] = relationship(remote_side="Location.id")

    @property
    def path(self) -> str:
        parts, node, seen = [], self, set()
        while node is not None and node.id not in seen:
            seen.add(node.id)
            parts.append(node.name)
            node = node.parent
        return " › ".join(reversed(parts))


# what else a sample was made from, besides `Item.parent_id` (a heterostructure, a mixture)
item_origins = Table(
    "inventory_item_origins", Base.metadata,
    Column("item_id", ForeignKey("inventory_items.id", ondelete="CASCADE", name="fk_item_origins_item_id"), primary_key=True),
    Column("origin_id", ForeignKey("inventory_items.id", ondelete="CASCADE", name="fk_item_origins_origin_id"), primary_key=True, index=True),
)


class Item(Base):
    __tablename__ = "inventory_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id"), index=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)  # printed on the QR label, e.g. LMM-000042
    kind: Mapped[str] = mapped_column(String(16), default="chemical")
    name: Mapped[str] = mapped_column(String(300))
    cas: Mapped[str] = mapped_column(String(20), default="", index=True)
    formula: Mapped[str] = mapped_column(String(100), default="")
    molar_mass: Mapped[float | None] = mapped_column(Float)
    supplier: Mapped[str] = mapped_column(String(120), default="")
    catalog_number: Mapped[str] = mapped_column(String(80), default="")
    lot: Mapped[str] = mapped_column(String(80), default="")
    purity: Mapped[str] = mapped_column(String(40), default="")
    quantity: Mapped[float] = mapped_column(Float, default=0)
    unit: Mapped[str] = mapped_column(String(12), default="g")
    min_quantity: Mapped[float | None] = mapped_column(Float)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    opened_on: Mapped[date | None] = mapped_column(Date)
    location_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_locations.id", ondelete="SET NULL"))
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    hazards: Mapped[list] = mapped_column(JSON, default=list)  # ["GHS02", "GHS07"]
    hazard_statements: Mapped[str] = mapped_column(Text, default="")  # H225, H319…
    controlled: Mapped[bool] = mapped_column(default=False)  # Polícia Federal / Exército
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_items.id", ondelete="SET NULL"))  # sample origin
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    notes: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)  # kind-specific: isotope/activity, composition/form, seats…
    unit_price: Mapped[float | None] = mapped_column(Float)  # paid per unit (BRL/g, BRL/mL…): usage cost reports
    status: Mapped[str] = mapped_column(String(12), default="active")
    alert_state: Mapped[str] = mapped_column(String(40), default="")  # what we already notified about
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    location: Mapped[Location | None] = relationship()
    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])
    parent: Mapped["Item | None"] = relationship(remote_side="Item.id")
    also_from: Mapped[list["Item"]] = relationship(secondary=item_origins, order_by="Item.id",
                                                   primaryjoin=lambda: Item.id == item_origins.c.item_id,
                                                   secondaryjoin=lambda: Item.id == item_origins.c.origin_id)
    files: Mapped[list["ItemFile"]] = relationship(cascade="all, delete-orphan", order_by="ItemFile.id")
    waste: Mapped[list["WasteContent"]] = relationship(cascade="all, delete-orphan", order_by="WasteContent.id",
                                                       foreign_keys="WasteContent.bottle_id")


class StockMovement(Base):
    __tablename__ = "inventory_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(10))
    delta: Mapped[float] = mapped_column(Float)
    quantity_after: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(String(500), default="")
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("entries.id", ondelete="SET NULL", name="fk_inventory_movements_entry_id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    user: Mapped[User | None] = relationship()


class NotebookUse(Base):
    """"I used 2.5 g of this", written in a page (inventory/usage.py). One row per mention, whatever the page says now."""

    __tablename__ = "inventory_uses"

    id: Mapped[str] = mapped_column(String(20), primary_key=True)  # made by the editor: a copied page doesn't take it again
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id", ondelete="CASCADE"), index=True)
    taken: Mapped[float] = mapped_column(Float, default=0)  # in the item's unit; 0 when there is a problem
    problem: Mapped[str] = mapped_column(String(200), default="")

    item: Mapped[Item] = relationship()


class WasteContent(Base):
    """Something poured into a waste bottle (an item of kind "waste")."""

    __tablename__ = "inventory_waste_contents"

    id: Mapped[int] = mapped_column(primary_key=True)
    bottle_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_items.id", ondelete="SET NULL"))
    # copied from the item: the label must not change if somebody edits it later
    name: Mapped[str] = mapped_column(String(300))
    formula: Mapped[str] = mapped_column(String(100), default="")
    hazards: Mapped[list] = mapped_column(JSON, default=list)
    hazard_statements: Mapped[str] = mapped_column(Text, default="")
    amount: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(12))
    filled: Mapped[float] = mapped_column(Float, default=0)  # how much the bottle went up, in its own unit
    warnings: Mapped[list] = mapped_column(JSON, default=list)  # what the person was told and accepted
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User | None] = relationship()
    kind = "chemical"  # it is classified like the product it came from (storage.py)


class ItemFile(Base):
    """Safety data sheet, certificate of analysis, photo…"""

    __tablename__ = "inventory_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="sds")  # sds | certificate | photo | other
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


ORDER_STATUSES = ("requested", "approved", "ordered", "received", "cancelled")


class PurchaseOrder(Base):
    """A purchase request: someone asks, the technician/head approves (choosing a quote), buys and receives it.
    Receiving puts it in the inventory (a new item, or more stock of item_id)."""

    __tablename__ = "inventory_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_items.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16), default="chemical")
    name: Mapped[str] = mapped_column(String(300))
    cas: Mapped[str] = mapped_column(String(20), default="")
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit: Mapped[str] = mapped_column(String(12), default="g")
    packages: Mapped[int] = mapped_column(Integer, default=1)  # how many bottles of `quantity` each
    supplier: Mapped[str] = mapped_column(String(120), default="")
    catalog_number: Mapped[str] = mapped_column(String(80), default="")
    price: Mapped[float | None] = mapped_column(Float)  # total
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    # the research fund that pays for it, and the budget line (team/funds.py)
    grant_id: Mapped[int | None] = mapped_column(ForeignKey("grants.id", name="fk_inventory_orders_grant_id_grants", ondelete="SET NULL"))
    grant_category: Mapped[str] = mapped_column(String(12), default="material")
    reason: Mapped[str] = mapped_column(Text, default="")
    reference: Mapped[str] = mapped_column(String(120), default="")  # purchase order / invoice number
    status: Mapped[str] = mapped_column(String(12), default="requested", index=True)
    status_note: Mapped[str] = mapped_column(Text, default="")
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    approved_at: Mapped[datetime | None] = mapped_column()
    ordered_at: Mapped[datetime | None] = mapped_column()
    received_at: Mapped[datetime | None] = mapped_column()

    lab: Mapped[Lab] = relationship()
    item: Mapped[Item | None] = relationship()
    requested_by: Mapped[User | None] = relationship(foreign_keys=[requested_by_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])
    quotes: Mapped[list["OrderQuote"]] = relationship(cascade="all, delete-orphan", order_by="OrderQuote.id")


class OrderQuote(Base):
    """A supplier's quote for an order (price + optional PDF). Many funding agencies ask for three."""

    __tablename__ = "inventory_order_quotes"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("inventory_orders.id", ondelete="CASCADE"), index=True)
    supplier: Mapped[str] = mapped_column(String(120))
    price: Mapped[float] = mapped_column(Float)
    notes: Mapped[str] = mapped_column(Text, default="")
    chosen: Mapped[bool] = mapped_column(default=False)
    filename: Mapped[str] = mapped_column(String(255), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    media_type: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

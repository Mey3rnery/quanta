"""Lab inventory: chemicals, consumables, samples and parts, where they are and how much is left."""

from datetime import date, datetime

from sqlalchemy import JSON, Date, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..labs.models import Lab

ITEM_KINDS = ("chemical", "material", "radioactive", "consumable", "sample", "part", "software")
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
    status: Mapped[str] = mapped_column(String(12), default="active")
    alert_state: Mapped[str] = mapped_column(String(40), default="")  # what we already notified about
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    location: Mapped[Location | None] = relationship()
    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])
    parent: Mapped["Item | None"] = relationship(remote_side="Item.id")
    files: Mapped[list["ItemFile"]] = relationship(cascade="all, delete-orphan", order_by="ItemFile.id")


class StockMovement(Base):
    __tablename__ = "inventory_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(10))
    delta: Mapped[float] = mapped_column(Float)
    quantity_after: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    user: Mapped[User | None] = relationship()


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

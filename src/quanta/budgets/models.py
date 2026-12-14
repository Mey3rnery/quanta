from datetime import date, datetime

from sqlalchemy import JSON, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow
from ..inventory.models import PurchaseOrder
from ..labs.models import Lab


class Supplier(Base):
    """Somebody who sells. One list for the whole server: what one laboratory learned serves the others."""

    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    cnpj: Mapped[str] = mapped_column(String(20), default="")  # only the characters
    contact: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    phone: Mapped[str] = mapped_column(String(60), default="")
    site: Mapped[str] = mapped_column(String(300), default="")
    address: Mapped[str] = mapped_column(String(300), default="")
    sells: Mapped[str] = mapped_column(Text, default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    archived: Mapped[bool] = mapped_column(default=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL", name="fk_suppliers_user"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class SupplierStar(Base):
    __tablename__ = "supplier_stars"

    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE", name="fk_supplier_stars_supplier"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE", name="fk_supplier_stars_user"), primary_key=True)


class Budget(Base):
    """A price survey: a list of things to buy, each with three or more prices and where each price came from."""

    __tablename__ = "budgets"

    id: Mapped[int] = mapped_column(primary_key=True)
    lab_id: Mapped[int] = mapped_column(ForeignKey("labs.id", ondelete="CASCADE", name="fk_budgets_lab"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    uasg: Mapped[str] = mapped_column(String(10), default="153046")  # whose price agreements count; UFES
    form: Mapped[dict] = mapped_column(JSON, default=dict)  # what goes in the documents: unit, contact, place, deadline… (api.FORM)
    done: Mapped[list] = mapped_column(JSON, default=list)  # papers already ready (DFD, ETP…)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL", name="fk_budgets_user"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    lab: Mapped[Lab] = relationship()
    created_by: Mapped[User | None] = relationship()
    items: Mapped[list["BudgetItem"]] = relationship(cascade="all, delete-orphan", order_by="BudgetItem.position, BudgetItem.id", back_populates="budget")
    requests: Mapped[list["QuoteRequest"]] = relationship(cascade="all, delete-orphan", order_by="QuoteRequest.id", back_populates="budget")


class QuoteRequest(Base):
    """One supplier asked for prices: what was sent, whether they answered and the proposal. Whoever didn't answer also goes in the
    papers (IN 65/2021, art. 5, § 2, IV)."""

    __tablename__ = "budget_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id", ondelete="CASCADE", name="fk_budget_requests_budget"), index=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id", ondelete="SET NULL", name="fk_budget_requests_supplier"))
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(254), default="")
    reason: Mapped[str] = mapped_column(Text, default="")  # why this supplier
    how: Mapped[str] = mapped_column(String(8), default="mail")  # mail | other (phone, counter, WhatsApp)
    state: Mapped[str] = mapped_column(String(10), default="waiting")  # waiting | answered | declined
    item_ids: Mapped[list] = mapped_column(JSON, default=list)
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    due: Mapped[date | None]
    sent_at: Mapped[datetime] = mapped_column(default=utcnow)
    sent_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL", name="fk_budget_requests_user"))
    sent_sha: Mapped[str] = mapped_column(String(64), default="")  # the message as it went out
    message_id: Mapped[str] = mapped_column(String(300), default="")
    reminded_at: Mapped[datetime | None]
    reply: Mapped[dict | None] = mapped_column(JSON)  # the answer found in the mailbox of who sent: uid, folder, subject, date, files
    proposal: Mapped[dict | None] = mapped_column(JSON)  # what it says besides the prices (requests.ProposalIn)
    answered_at: Mapped[datetime | None]
    filename: Mapped[str] = mapped_column(String(255), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    media_type: Mapped[str] = mapped_column(String(100), default="")

    budget: Mapped[Budget] = relationship(back_populates="requests")
    supplier: Mapped[Supplier | None] = relationship()
    sent_by: Mapped[User | None] = relationship()


class BudgetItem(Base):
    __tablename__ = "budget_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id", ondelete="CASCADE", name="fk_budget_items_budget"), index=True)
    position: Mapped[int] = mapped_column(default=0)
    name: Mapped[str] = mapped_column(String(300))
    details: Mapped[str] = mapped_column(Text, default="")
    quantity: Mapped[float] = mapped_column(Float, default=1)
    unit: Mapped[str] = mapped_column(String(20), default="un")
    catmat: Mapped[int | None]
    method: Mapped[str] = mapped_column(String(10), default="auto")  # auto | mean | median | lowest
    why: Mapped[str] = mapped_column(Text, default="")  # fewer than three prices, or another reason
    order_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_orders.id", ondelete="SET NULL", name="fk_budget_items_order"))

    budget: Mapped[Budget] = relationship(back_populates="items")
    order: Mapped[PurchaseOrder | None] = relationship()
    prices: Mapped[list["BudgetPrice"]] = relationship(cascade="all, delete-orphan", order_by="BudgetPrice.id", back_populates="item")


class BudgetPrice(Base):
    """One price for one unit, with its proof."""

    __tablename__ = "budget_prices"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("budget_items.id", ondelete="CASCADE", name="fk_budget_prices_item"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # official | site | supplier | invoice (IN 65/2021, art. 5)
    supplier: Mapped[str] = mapped_column(String(200))
    cnpj: Mapped[str] = mapped_column(String(20), default="")
    price: Mapped[float] = mapped_column(Float)
    freight: Mapped[float | None] = mapped_column(Float)  # to deliver the whole purchase; nothing: not known
    day: Mapped[date]  # of the purchase, of the proposal or of the visit to the site
    seen_at: Mapped[datetime] = mapped_column(default=utcnow)  # when it was written down here
    url: Mapped[str] = mapped_column(String(1000), default="")
    about: Mapped[str] = mapped_column(Text, default="")  # brand, pack, who bought
    ref: Mapped[str] = mapped_column(String(60), default="")  # its number at Compras.gov.br
    reason: Mapped[str] = mapped_column(Text, default="")  # why this supplier was asked
    left_out: Mapped[str] = mapped_column(Text, default="")  # why it doesn't count; empty: it counts
    filename: Mapped[str] = mapped_column(String(255), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    media_type: Mapped[str] = mapped_column(String(100), default="")
    shot: Mapped[str] = mapped_column(String(64), default="")  # SHA-256 of the picture of the page, for the PDF; `sha256` is the page itself
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL", name="fk_budget_prices_user"))
    request_id: Mapped[int | None] = mapped_column(ForeignKey("budget_requests.id", ondelete="SET NULL", name="fk_budget_prices_request"))

    item: Mapped[BudgetItem] = relationship(back_populates="prices")
    user: Mapped[User | None] = relationship()

from datetime import datetime

from sqlalchemy import Column, ForeignKey, Index, Integer, LargeBinary, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow

entry_tags = Table(
    "entry_tags",
    Base.metadata,
    Column("entry_id", ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)

PROJECT_KINDS = ("experimental", "computational", "mixed")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(20), default="mixed")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    entries: Mapped[list["Entry"]] = relationship(back_populates="project")


class Entry(Base):
    """A notebook entry. Its content lives in append-only Revisions."""

    __tablename__ = "entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    project: Mapped[Project] = relationship(back_populates="entries")
    created_by: Mapped[User] = relationship()
    revisions: Mapped[list["Revision"]] = relationship(
        back_populates="entry", order_by="Revision.number"
    )
    tags: Mapped[list["Tag"]] = relationship(secondary=entry_tags, order_by="Tag.name")
    attachments: Mapped[list["Attachment"]] = relationship(
        back_populates="entry", order_by="Attachment.created_at"
    )

    @property
    def head(self) -> "Revision":
        return self.revisions[-1]


class Revision(Base):
    """Immutable snapshot of an entry. Revisions form a SHA-256 hash chain."""

    __tablename__ = "revisions"
    __table_args__ = (UniqueConstraint("entry_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"))
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    # block editor document (BlockNote JSON, kept exactly as sent); "" for Markdown-only entries.
    # `body` then holds the Markdown version of the blocks, for search, export and old clients.
    blocks: Mapped[str] = mapped_column(Text, default="")
    # username at the time of writing (part of the hash, so it must never change)
    author: Mapped[str] = mapped_column(String(64))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))

    entry: Mapped[Entry] = relationship(back_populates="revisions")


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)


class Attachment(Base):
    """File attached to an entry, stored content-addressed by SHA-256."""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id"))
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(100))
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    entry: Mapped[Entry] = relationship(back_populates="attachments")


class EntryTemplate(Base):
    """A reusable starting point for entries (blocks), personal or shared with everyone on the server."""

    __tablename__ = "entry_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(300), default="")
    icon: Mapped[str] = mapped_column(String(8), default="")  # an emoji
    blocks: Mapped[str] = mapped_column(Text)
    tags: Mapped[str] = mapped_column(String(300), default="")  # comma-separated, given to new entries
    shared: Mapped[bool] = mapped_column(default=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    created_by: Mapped[User | None] = relationship()


class NotebookFile(Base):
    """Image or file put into an entry by the block editor (content-addressed, like attachments)."""

    __tablename__ = "notebook_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(100))
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class EntryRef(Base):
    """Something the entry's current text cites: a sample or other inventory item, equipment, dataset, booking or
    another entry. Rebuilt from the Markdown of every new revision (notebook/refs.py), so it powers "cited in"."""

    __tablename__ = "entry_refs"
    __table_args__ = (Index("ix_entry_refs_target", "kind", "target_id"),)

    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12), primary_key=True)  # item | equipment | dataset | booking | entry
    target_id: Mapped[int] = mapped_column(Integer, primary_key=True)


class Signature(Base):
    """An electronic signature on one revision of an entry: the author's, or a witness's (co-signature).

    `sig_hash` = SHA-256 over the revision hash, who signed, the role, the meaning and the time (notebook/signing.py),
    so changing any of them is detected. A witness request is a row with status "pending" until signed or declined.
    With a time-stamping authority configured, `tsa_token` holds its RFC 3161 token over `sig_hash`."""

    __tablename__ = "entry_signatures"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    revision_number: Mapped[int] = mapped_column(Integer)
    revision_hash: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(10))  # author | witness
    status: Mapped[str] = mapped_column(String(10), default="signed")  # pending | signed | declined
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    username: Mapped[str] = mapped_column(String(64))  # at the time (part of the hash)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    meaning: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(String(500), default="")  # reason when declined
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    signed_at: Mapped[datetime | None]
    sig_hash: Mapped[str] = mapped_column(String(64), default="")
    tsa_url: Mapped[str] = mapped_column(String(300), default="")
    tsa_token: Mapped[bytes | None] = mapped_column(LargeBinary)
    tsa_time: Mapped[datetime | None]


class EntryComment(Base):
    """Discussion under an entry. Not part of the signed record: comments never change the revisions or their hash."""

    __tablename__ = "entry_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revision_number: Mapped[int] = mapped_column(Integer)  # the revision on screen when it was written
    body: Mapped[str] = mapped_column(Text)
    deleted: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User | None] = relationship()

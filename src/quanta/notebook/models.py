from datetime import date, datetime

from sqlalchemy import JSON, Column, Date, ForeignKey, Index, Integer, LargeBinary, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow

entry_tags = Table(
    "entry_tags",
    Base.metadata,
    Column("entry_id", ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Project(Base):
    """A page that can be picked in bookings, purchases and computing hours. Its name is the page's title."""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("entries.id", name="fk_projects_page_id_entries"), unique=True)
    archived: Mapped[bool] = mapped_column(default=False)  # no longer offered; what already uses it keeps it
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    # the research side (research/): everything here is optional, a plain marked page works without it
    goal: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(8), default="active")  # active | paused | done
    lab_id: Mapped[int | None] = mapped_column(ForeignKey("labs.id", name="fk_projects_lab_id_labs", ondelete="SET NULL"))
    start: Mapped[date | None] = mapped_column(Date)
    due: Mapped[date | None] = mapped_column(Date)
    plan: Mapped[dict] = mapped_column(JSON, default=dict)  # settings of the PERT/CPM plan (research/api.py: PlanSettings)
    baseline: Mapped[dict] = mapped_column(JSON, default=dict)  # {"at", "end", "tasks": {id: [start, end]}}

    page: Mapped["Entry"] = relationship()
    team: Mapped[list["ProjectMember"]] = relationship(cascade="all, delete-orphan", order_by="ProjectMember.user_id")

    @property
    def name(self) -> str:
        return self.page.head.title


class ProjectMember(Base):
    """Someone on a project's team. The team opens the project's page and the pages inside it that follow its access;
    a page made private inside the project stays private (notebook/access.py)."""

    __tablename__ = "project_members"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(8), default="member")  # lead | member | viewer

    user: Mapped[User] = relationship()


class ReviewRequest(Base):
    """A page sent to someone to read: they approve it or ask for changes. While it stands, they can open that page."""

    __tablename__ = "review_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    revision_number: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | approved | changes | cancelled
    reply: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    decided_at: Mapped[datetime | None]

    entry: Mapped["Entry"] = relationship()
    author: Mapped[User] = relationship(foreign_keys=[author_id])
    reviewer: Mapped[User] = relationship(foreign_keys=[reviewer_id])


class Entry(Base):
    """A notebook page; it can hold other pages (parent_id). Its content lives in append-only Revisions.
    Place, access and looks are outside the revisions, so changing them never touches the hash chain."""

    __tablename__ = "entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("entries.id", name="fk_entries_parent_id_entries"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)  # among its siblings
    # who can open it (notebook/access.py): "inherit" = same as the page above; "private" = the creator and the
    # people in entry_shares; "server" = everyone here, with server_role
    scope: Mapped[str] = mapped_column(String(8), default="private")
    server_role: Mapped[str] = mapped_column(String(4), default="view")  # view | edit
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    icon: Mapped[str] = mapped_column(String(16), default="")  # an emoji
    cover: Mapped[str] = mapped_column(String(400), default="")  # "c1".."c8" or a /api/notebook-files/ image
    trashed_at: Mapped[datetime | None]  # in the trash: hidden, never deleted
    made_key: Mapped[str | None] = mapped_column(String(40), index=True)  # given by the device that made it without the hub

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


class EntryShare(Base):
    """A person invited to a page (and to the pages inside it that inherit its access)."""

    __tablename__ = "entry_shares"

    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(4), default="view")  # view | edit


class EntryGroupShare(Base):
    """A whole laboratory, or the team of a project, invited to a page: whoever joins it later gets in, whoever leaves gets out."""

    __tablename__ = "entry_group_shares"
    __table_args__ = (UniqueConstraint("entry_id", "lab_id", name="uq_entry_group_shares_lab"),
                      UniqueConstraint("entry_id", "project_id", name="uq_entry_group_shares_project"))

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE", name="fk_entry_group_shares_entry"), index=True)
    lab_id: Mapped[int | None] = mapped_column(ForeignKey("labs.id", ondelete="CASCADE", name="fk_entry_group_shares_lab"))
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE", name="fk_entry_group_shares_project"))
    role: Mapped[str] = mapped_column(String(4), default="view")  # view | edit


class EntryDraft(Base):
    """What someone is typing, saved every moment and seen only by them, until it becomes a revision."""

    __tablename__ = "entry_drafts"

    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    base_revision: Mapped[int] = mapped_column(Integer)  # the revision it started from
    title: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    blocks: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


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


class EntryMark(Base):
    """What one person did with an entry: starred it and/or last opened it (favorites and recents)."""

    __tablename__ = "entry_marks"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("entries.id", ondelete="CASCADE"), primary_key=True)
    favorite: Mapped[bool] = mapped_column(default=False)
    seen_at: Mapped[datetime | None]

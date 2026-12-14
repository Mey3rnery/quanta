"""Messaging: direct conversations and groups, with files, code and line comments."""

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow

CONVERSATION_KINDS = ("direct", "group")
MESSAGE_KINDS = ("text", "code", "voice", "poll", "event", "sticker", "system")
RSVP = ("yes", "maybe", "no")
EMAIL_MODES = ("never", "offline", "always")


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    # "a:b" with a<b for direct conversations, so each pair has only one
    direct_key: Mapped[str | None] = mapped_column(String(40), unique=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_message_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)

    members: Mapped[list["ConversationMember"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )


class ConversationMember(Base):
    __tablename__ = "conversation_members"
    __table_args__ = (UniqueConstraint("conversation_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), default="member")  # owner | member
    joined_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_read_id: Mapped[int] = mapped_column(Integer, default=0)
    muted: Mapped[bool] = mapped_column(default=False)
    last_emailed_at: Mapped[datetime | None]
    # this person's look for this conversation only (empty = use their general settings)
    wallpaper: Mapped[str] = mapped_column(String(80), default="", server_default="")
    accent: Mapped[str] = mapped_column(String(16), default="", server_default="")

    conversation: Mapped[Conversation] = relationship(back_populates="members")
    user: Mapped[User] = relationship()


class ChatSettings(Base):
    """Per-user chat preferences: e-mail copies and how conversations look."""

    __tablename__ = "chat_settings"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    email_mode: Mapped[str] = mapped_column(String(16), default="offline")
    layout: Mapped[str] = mapped_column(String(16), default="bubbles", server_default="bubbles")  # bubbles | list
    accent: Mapped[str] = mapped_column(String(16), default="indigo", server_default="indigo")
    wallpaper: Mapped[str] = mapped_column(String(80), default="default", server_default="default")
    wallpaper_dim: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 0..80 %
    font_size: Mapped[int] = mapped_column(Integer, default=15, server_default="15")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16), default="text")
    body: Mapped[str] = mapped_column(Text, default="")  # Markdown + LaTeX, or the code itself
    code_language: Mapped[str] = mapped_column(String(40), default="")
    code_filename: Mapped[str] = mapped_column(String(255), default="")
    reply_to_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"))
    # structured content: poll {question, options, multiple, anonymous, closes_at, closed},
    # event {title, start, end, location, description, url}, voice {duration}
    meta: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    edited_at: Mapped[datetime | None]
    deleted_at: Mapped[datetime | None]
    pinned_at: Mapped[datetime | None]  # kept in sight at the top of the conversation

    author: Mapped[User | None] = relationship()
    attachments: Mapped[list["MessageAttachment"]] = relationship(
        back_populates="message", order_by="MessageAttachment.id", cascade="all, delete-orphan"
    )
    comments: Mapped[list["LineComment"]] = relationship(
        back_populates="message", order_by="LineComment.id", cascade="all, delete-orphan"
    )
    votes: Mapped[list["PollVote"]] = relationship(cascade="all, delete-orphan", order_by="PollVote.id")
    rsvps: Mapped[list["EventRsvp"]] = relationship(cascade="all, delete-orphan", order_by="EventRsvp.id")
    reactions: Mapped[list["MessageReaction"]] = relationship(cascade="all, delete-orphan", order_by="MessageReaction.created_at")


class MessageReaction(Base):
    __tablename__ = "message_reactions"

    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE", name="fk_message_reactions_message"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE", name="fk_message_reactions_user"), primary_key=True)
    emoji: Mapped[str] = mapped_column(String(16), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()


class MessageAttachment(Base):
    """File shared in a message, stored content-addressed (same store as notebook attachments)."""

    __tablename__ = "message_attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(100))

    message: Mapped[Message] = relationship(back_populates="attachments")


class LineComment(Base):
    """Comment on a line of code — in a code message or in a shared text/code file."""

    __tablename__ = "line_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    attachment_id: Mapped[int | None] = mapped_column(ForeignKey("message_attachments.id", ondelete="CASCADE"))
    line: Mapped[int] = mapped_column(Integer)  # 1-based
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    message: Mapped[Message] = relationship(back_populates="comments")
    author: Mapped[User | None] = relationship()


class PollVote(Base):
    __tablename__ = "poll_votes"
    __table_args__ = (UniqueConstraint("message_id", "user_id", "option_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    option_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()


class EventRsvp(Base):
    """Answer to an event posted in a conversation: yes / maybe / no."""

    __tablename__ = "event_rsvps"
    __table_args__ = (UniqueConstraint("message_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(8))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()


class UserImage(Base):
    """Personal images (chat wallpapers). Only the owner can fetch them."""

    __tablename__ = "user_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    sha256: Mapped[str] = mapped_column(String(64))
    media_type: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class PdfAnnotation(Base):
    """Highlight, rectangle, ink stroke or note on a page of a PDF shared in a conversation.

    Coordinates are fractions of the page (0..1, origin top-left), so they don't depend on zoom.
    """

    __tablename__ = "pdf_annotations"

    id: Mapped[int] = mapped_column(primary_key=True)
    attachment_id: Mapped[int] = mapped_column(ForeignKey("message_attachments.id", ondelete="CASCADE"), index=True)
    page: Mapped[int] = mapped_column(Integer)  # 1-based
    kind: Mapped[str] = mapped_column(String(16))  # highlight | rect | ink | note
    data: Mapped[dict] = mapped_column(JSON)
    color: Mapped[str] = mapped_column(String(9), default="#f5c518")
    body: Mapped[str] = mapped_column(Text, default="")
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("pdf_annotations.id", ondelete="CASCADE"))  # replies
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    author: Mapped[User | None] = relationship()

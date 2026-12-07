"""Sticker packs: images, animated stickers/GIFs, short videos and audio memes."""

from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.models import User
from ..db import Base, utcnow

STICKER_KINDS = ("image", "animated", "video", "audio")


class StickerPack(Base):
    __tablename__ = "sticker_packs"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    author: Mapped[str] = mapped_column(String(120), default="")
    # shared packs show up for everyone on this server
    shared: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    owner: Mapped[User] = relationship()
    stickers: Mapped[list["Sticker"]] = relationship(
        back_populates="pack", order_by="Sticker.id", cascade="all, delete-orphan"
    )


class Sticker(Base):
    __tablename__ = "stickers"

    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("sticker_packs.id", ondelete="CASCADE"), index=True)
    sha256: Mapped[str] = mapped_column(String(64))
    media_type: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(120), default="")  # file name / caption for audio
    emojis: Mapped[str] = mapped_column(String(64), default="")  # tags for searching
    size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    pack: Mapped[StickerPack] = relationship(back_populates="stickers")

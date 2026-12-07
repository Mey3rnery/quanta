"""Sticker packs: import from WhatsApp (.webp, Android folder zipped, .wastickers), GIFs,
short videos and audio memes; share packs with everyone on the server."""

import io
import zipfile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..notebook import storage
from .models import Sticker, StickerPack

router = APIRouter(prefix="/api/stickers", dependencies=[Depends(current_user)])

MAX_STICKER = 8 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 400
MAX_ARCHIVE_TOTAL = 200 * 1024 * 1024
SAVED_PACK = "Salvas"


# ---------------------------------------------------------------- detection by content


def sniff(data: bytes, filename: str = "") -> tuple[str, str] | None:
    """(kind, media_type) from the file's bytes; None if it isn't a sticker format."""
    head = data[:64]
    name = filename.lower()
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        animated = head[12:16] == b"VP8X" and len(head) > 20 and bool(head[20] & 0x02)
        return ("animated" if animated else "image"), "image/webp"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return ("animated" if b"acTL" in data[:4096] else "image"), "image/png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "animated", "image/gif"
    if head[:3] == b"\xff\xd8\xff":
        return "image", "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio", "audio/wav"
    if head[:4] == b"OggS":
        return "audio", "audio/ogg"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "audio", "audio/mpeg"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"M4A ", b"M4B ") or name.endswith((".m4a", ".aac")):
            return "audio", "audio/mp4"
        return "video", "video/mp4"
    if head[:4] == b"\x1aE\xdf\xa3":
        if name.endswith((".weba", ".opus")):
            return "audio", "audio/webm"
        return "video", "video/webm"
    return None


def _is_zip(data: bytes) -> bool:
    return data[:4] == b"PK\x03\x04"


def unpack(data: bytes) -> tuple[list[tuple[str, bytes | None, str | None]], dict]:
    """Files inside a .zip / .wastickers (with limits against zip bombs), plus title/author."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise HTTPException(422, "damaged archive") from None
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        raise HTTPException(413, f"archive has more than {MAX_ARCHIVE_ENTRIES} files")
    if sum(i.file_size for i in infos) > MAX_ARCHIVE_TOTAL:
        raise HTTPException(413, "archive is too large once unpacked")
    files, meta = [], {}
    for info in infos:
        base = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
        low = base.lower()
        if base.startswith(".") or "__MACOSX" in info.filename:
            continue
        if low in ("title.txt", "author.txt"):
            meta[low[:-4]] = zf.read(info)[:2000].decode("utf-8", "ignore").strip()[:120]
        elif low.startswith("tray"):  # pack icon of .wastickers
            continue
        elif info.file_size > MAX_STICKER:
            files.append((base, None, "too large"))
        else:
            files.append((base, zf.read(info), None))
    return files, meta


DEFAULT_PACK_NAMES = ("Novo pacote", "New pack")


# ---------------------------------------------------------------- schemas


class PackIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    author: str = Field("", max_length=120)
    shared: bool = False


class PackUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    shared: bool | None = None


class StickerUpdate(BaseModel):
    emojis: str | None = Field(None, max_length=64)
    name: str | None = Field(None, max_length=120)


class SaveIn(BaseModel):
    message_id: int


def _sticker_out(s: Sticker) -> dict:
    return {"id": s.id, "kind": s.kind, "media_type": s.media_type, "name": s.name, "emojis": s.emojis,
            "url": f"/api/stickers/{s.id}/file"}


def _pack_out(p: StickerPack, user: User) -> dict:
    return {"id": p.id, "name": p.name, "author": p.author, "shared": p.shared,
            "owner": p.owner.display_name, "can_edit": p.owner_id == user.id or user.can("admin"),
            "stickers": [_sticker_out(s) for s in p.stickers]}


def _visible(user: User):
    return or_(StickerPack.owner_id == user.id, StickerPack.shared.is_(True))


def _own_pack(db: Session, pack_id: int, user: User) -> StickerPack:
    p = db.get(StickerPack, pack_id)
    if p is None or not (p.owner_id == user.id or p.shared):
        raise HTTPException(404, "pack not found")
    if p.owner_id != user.id and not user.can("admin"):
        raise HTTPException(403, "only the pack owner can change it")
    return p


def add_sticker(settings: Settings, pack: StickerPack, data: bytes, filename: str) -> Sticker | str:
    """Store one file into a pack; returns the Sticker or a reason it was skipped."""
    if len(data) > MAX_STICKER:
        return "too large"
    found = sniff(data, filename)
    if found is None:
        return "not an image, GIF, video or audio file"
    kind, media_type = found
    sha, size = storage.store(settings.attachments_dir, io.BytesIO(data))
    if any(s.sha256 == sha for s in pack.stickers):
        return "already in this pack"
    st = Sticker(sha256=sha, media_type=media_type, kind=kind, size=size, name=filename.rsplit(".", 1)[0][:120])
    pack.stickers.append(st)
    return st


# ---------------------------------------------------------------- endpoints


@router.get("/packs")
def list_packs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    packs = db.scalars(select(StickerPack).where(_visible(user)).order_by(StickerPack.owner_id != user.id, StickerPack.id))
    return [_pack_out(p, user) for p in packs]


@router.post("/packs", status_code=201)
def create_pack(data: PackIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = StickerPack(owner_id=user.id, **data.model_dump())
    db.add(p)
    db.commit()
    db.refresh(p)
    return _pack_out(p, user)


@router.patch("/packs/{pack_id}")
def update_pack(pack_id: int, data: PackUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own_pack(db, pack_id, user)
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    db.commit()
    return _pack_out(p, user)


@router.delete("/packs/{pack_id}", status_code=204)
def delete_pack(pack_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = _own_pack(db, pack_id, user)
    db.delete(p)  # files stay: messages that used them keep working
    db.commit()


@router.post("/packs/{pack_id}/import")
async def import_files(
    pack_id: int,
    files: list[UploadFile] = File(...),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Add stickers from files, or from .zip / .wastickers archives."""
    p = _own_pack(db, pack_id, user)
    added, skipped = 0, []
    for f in files[:500]:
        data = await f.read(MAX_ARCHIVE_TOTAL + 1)
        name = (f.filename or "figurinha").replace("\\", "/").rsplit("/", 1)[-1]
        if _is_zip(data):
            entries, meta = unpack(data)
            for inner, content, reason in entries:
                result = reason or add_sticker(settings, p, content, inner)
                if isinstance(result, str):
                    skipped.append({"name": inner, "reason": result})
                else:
                    added += 1
            # a .wastickers pack brings its own title and author
            if meta.get("title") and p.name in DEFAULT_PACK_NAMES:
                p.name = meta["title"]
            if meta.get("author") and not p.author:
                p.author = meta["author"]
        else:
            result = add_sticker(settings, p, data, name)
            if isinstance(result, str):
                skipped.append({"name": name, "reason": result})
            else:
                added += 1
    audit(db, user, "stickers.import", p, added=added)
    db.commit()
    db.refresh(p)
    return {"added": added, "skipped": skipped, "pack": _pack_out(p, user)}


@router.patch("/{sticker_id}")
def update_sticker(sticker_id: int, data: StickerUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(Sticker, sticker_id)
    if s is None:
        raise HTTPException(404, "sticker not found")
    _own_pack(db, s.pack_id, user)
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    db.commit()
    return _sticker_out(s)


@router.delete("/{sticker_id}", status_code=204)
def delete_sticker(sticker_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(Sticker, sticker_id)
    if s is None:
        raise HTTPException(404, "sticker not found")
    _own_pack(db, s.pack_id, user)
    db.delete(s)
    db.commit()


SAFE_TYPES = ("image/webp", "image/png", "image/gif", "image/jpeg", "video/mp4", "video/webm",
              "audio/wav", "audio/ogg", "audio/mpeg", "audio/mp4", "audio/webm")


def serve(settings: Settings, sha: str, media_type: str) -> FileResponse:
    path = storage.path_for(settings.attachments_dir, sha)
    if not path.exists() or media_type not in SAFE_TYPES:
        raise HTTPException(404, "file not found")
    return FileResponse(path, media_type=media_type, headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400"})


@router.get("/{sticker_id}/file")
def sticker_file(sticker_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings)):
    s = db.get(Sticker, sticker_id)
    if s is None or not (s.pack.owner_id == user.id or s.pack.shared):
        raise HTTPException(404, "sticker not found")
    return serve(settings, s.sha256, s.media_type)


@router.post("/save", status_code=201)
def save_from_message(data: SaveIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Keep a sticker someone sent in a conversation (goes to my pack "Salvas")."""
    from ..chat.api import _member_or_404
    from ..chat.models import Message

    m = db.get(Message, data.message_id)
    if m is None or m.kind != "sticker" or m.deleted_at:
        raise HTTPException(404, "sticker not found")
    _member_or_404(db, m.conversation_id, user)
    pack = db.scalar(select(StickerPack).where(StickerPack.owner_id == user.id, StickerPack.name == SAVED_PACK))
    if pack is None:
        pack = StickerPack(owner_id=user.id, name=SAVED_PACK)
        db.add(pack)
        db.flush()
    meta = m.meta or {}
    if not any(s.sha256 == meta.get("sha256") for s in pack.stickers):
        pack.stickers.append(Sticker(sha256=meta["sha256"], media_type=meta["media_type"], kind=meta["kind"],
                                     name=meta.get("name", "")))
    db.commit()
    return _pack_out(pack, user)

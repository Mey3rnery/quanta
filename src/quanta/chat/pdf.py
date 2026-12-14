"""PDF annotation: shared highlights, boxes, ink and threaded notes; export as real PDF annotations."""

import io
import re
from datetime import UTC

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import current_user, get_db, get_settings
from ..core.models import User
from ..db import utcnow
from ..notebook import storage
from .api import _attachment, _member_ids, attachment_header, hub
from .models import Conversation, MessageAttachment, PdfAnnotation

router = APIRouter(prefix="/api/chat", dependencies=[Depends(current_user)])
MAX_POINTS = 4000
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _frac(v) -> float:
    if not isinstance(v, (int, float)) or not -0.05 <= v <= 1.05:
        raise ValueError("coordinates are fractions of the page (0..1)")
    return round(float(v), 5)


class AnnotationIn(BaseModel):
    page: int = Field(ge=1, le=10000)
    kind: str
    data: dict = {}
    color: str = "#f5c518"
    body: str = Field("", max_length=10000)
    parent_id: int | None = None

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        if not COLOR.match(v):
            raise ValueError("color must be #rrggbb")
        return v.lower()

    @model_validator(mode="after")
    def _shape(self):
        d = self.data
        if self.kind in ("highlight", "rect"):
            self.data = {k: _frac(d.get(k)) for k in ("x", "y", "w", "h")}
            if self.data["w"] <= 0 or self.data["h"] <= 0:
                raise ValueError("empty area")
        elif self.kind == "ink":
            pts = d.get("points")
            if not isinstance(pts, list) or not 2 <= len(pts) <= MAX_POINTS:
                raise ValueError(f"ink needs 2..{MAX_POINTS} points")
            width = d.get("width", 2)
            if not isinstance(width, (int, float)) or not 0.5 <= width <= 20:
                raise ValueError("bad pen width")
            self.data = {"points": [[_frac(p[0]), _frac(p[1])] for p in pts], "width": float(width)}
        elif self.kind == "note":
            self.data = {"x": _frac(d.get("x")), "y": _frac(d.get("y"))}
            if not self.body.strip() and self.parent_id is None:
                raise ValueError("a note needs text")
        elif self.kind == "reply":
            if self.parent_id is None or not self.body.strip():
                raise ValueError("a reply needs a parent and text")
            self.data = {}
        else:
            raise ValueError("kind must be highlight, rect, ink, note or reply")
        return self


class AnnotationUpdate(BaseModel):
    body: str | None = Field(None, max_length=10000)
    color: str | None = None


def _out(a: PdfAnnotation, me: User) -> dict:
    return {"id": a.id, "page": a.page, "kind": a.kind, "data": a.data, "color": a.color, "body": a.body,
            "parent_id": a.parent_id, "author": {"id": a.author.id, "name": a.author.display_name} if a.author else None,
            "created_at": a.created_at, "updated_at": a.updated_at, "mine": a.author_id == me.id}


def _pdf_attachment(db: Session, att_id: int, user: User):
    a = _attachment(db, att_id, user)
    if a.media_type != "application/pdf" and not a.filename.lower().endswith(".pdf"):
        raise HTTPException(415, "not a PDF")
    return a


def _notify(request: Request, db: Session, att) -> None:
    conv = db.get(Conversation, att.message.conversation_id)
    hub(request).publish(_member_ids(conv), {"type": "annotations", "conversation_id": conv.id, "attachment_id": att.id})


@router.get("/attachments/{att_id}/annotations")
def list_annotations(att_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _pdf_attachment(db, att_id, user)
    rows = db.scalars(select(PdfAnnotation).where(PdfAnnotation.attachment_id == att_id).order_by(PdfAnnotation.id))
    return [_out(a, user) for a in rows]


@router.post("/attachments/{att_id}/annotations", status_code=201)
def add_annotation(att_id: int, data: AnnotationIn, request: Request, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    att = _pdf_attachment(db, att_id, user)
    if data.parent_id is not None:
        parent = db.get(PdfAnnotation, data.parent_id)
        if parent is None or parent.attachment_id != att_id or parent.parent_id is not None:
            raise HTTPException(422, "reply to an annotation of this PDF")
        data.page = parent.page
    a = PdfAnnotation(attachment_id=att_id, author_id=user.id, **data.model_dump())
    db.add(a)
    db.commit()
    db.refresh(a)
    _notify(request, db, att)
    return _out(a, user)


def _own(db: Session, ann_id: int, user: User) -> PdfAnnotation:
    a = db.get(PdfAnnotation, ann_id)
    if a is None:
        raise HTTPException(404, "annotation not found")
    _pdf_attachment(db, a.attachment_id, user)
    if a.author_id != user.id:
        raise HTTPException(403, "only the author can change it")
    return a


@router.patch("/annotations/{ann_id}")
def update_annotation(ann_id: int, data: AnnotationUpdate, request: Request, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    a = _own(db, ann_id, user)
    if data.color is not None:
        if not COLOR.match(data.color):
            raise HTTPException(422, "color must be #rrggbb")
        a.color = data.color.lower()
    if data.body is not None:
        a.body = data.body
    a.updated_at = utcnow()
    db.commit()
    _notify(request, db, db.get(MessageAttachment, a.attachment_id))
    return _out(a, user)


@router.delete("/annotations/{ann_id}", status_code=204)
def delete_annotation(ann_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _own(db, ann_id, user)
    att_id = a.attachment_id
    db.delete(a)
    db.commit()
    _notify(request, db, db.get(MessageAttachment, att_id))


# ---------------------------------------------------------------- export


def _rgb(hex_color: str) -> list[float]:
    h = hex_color.lstrip("#")
    return [round(int(h[i : i + 2], 16) / 255, 3) for i in (0, 2, 4)]


def annotated_pdf(original: bytes, anns: list[PdfAnnotation]) -> bytes:
    """Write the annotations as standard PDF annotations (editable in Acrobat, Okular, Zotero…)."""
    from pypdf import PdfReader, PdfWriter
    from pypdf.annotations import Highlight, Rectangle, Text
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject

    reader = PdfReader(io.BytesIO(original))
    writer = PdfWriter(clone_from=reader)
    replies: dict[int, list[PdfAnnotation]] = {}
    for a in anns:
        if a.parent_id:
            replies.setdefault(a.parent_id, []).append(a)

    for a in anns:
        if a.parent_id or not 1 <= a.page <= len(writer.pages):
            continue
        page = writer.pages[a.page - 1]
        box = page.mediabox
        x0, y0, W, H = float(box.left), float(box.bottom), float(box.width), float(box.height)

        def P(fx: float, fy: float) -> tuple[float, float]:  # page fraction (top-left) → PDF points
            return x0 + fx * W, y0 + (1 - fy) * H

        who = a.author.display_name if a.author else ""
        text = a.body + "".join(f"\n\n— {r.author.display_name if r.author else ''}: {r.body}" for r in replies.get(a.id, []))
        d = a.data
        if a.kind in ("highlight", "rect"):
            (lx, ty), (rx, by) = P(d["x"], d["y"]), P(d["x"] + d["w"], d["y"] + d["h"])
            rect = (lx, by, rx, ty)
            if a.kind == "highlight":
                quad = ArrayObject([FloatObject(v) for v in (lx, ty, rx, ty, lx, by, rx, by)])
                ann = Highlight(rect=rect, quad_points=quad, highlight_color=a.color.lstrip("#"))
            else:
                ann = Rectangle(rect=rect, border_color=a.color.lstrip("#"))
        elif a.kind == "ink":
            pts = [P(x, y) for x, y in d["points"]]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            ann = DictionaryObject({
                NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Ink"),
                NameObject("/Rect"): ArrayObject([FloatObject(v) for v in (min(xs), min(ys), max(xs), max(ys))]),
                NameObject("/InkList"): ArrayObject([ArrayObject([FloatObject(c) for p in pts for c in p])]),
                NameObject("/BS"): DictionaryObject({NameObject("/W"): FloatObject(d["width"])}),
                NameObject("/C"): ArrayObject([FloatObject(c) for c in _rgb(a.color)]),
                NameObject("/F"): NumberObject(4),
            })
        else:  # note → sticky note icon at the point
            x, y = P(d["x"], d["y"])
            ann = Text(rect=(x, y - 20, x + 20, y), text=text)
        ann[NameObject("/T")] = TextStringObject(who)
        ann[NameObject("/C")] = ArrayObject([FloatObject(c) for c in _rgb(a.color)])
        ann[NameObject("/M")] = TextStringObject(a.created_at.astimezone(UTC).strftime("D:%Y%m%d%H%M%SZ"))
        if text and a.kind != "note":
            ann[NameObject("/Contents")] = TextStringObject(text)
        writer.add_annotation(page, ann)

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@router.get("/attachments/{att_id}/annotated.pdf")
def download_annotated(att_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                       settings: Settings = Depends(get_settings)):
    att = _pdf_attachment(db, att_id, user)
    original = storage.path_for(settings.attachments_dir, att.sha256).read_bytes()
    anns = list(db.scalars(select(PdfAnnotation).where(PdfAnnotation.attachment_id == att_id).order_by(PdfAnnotation.id)))
    try:
        data = annotated_pdf(original, anns)
    except Exception as e:
        raise HTTPException(422, f"could not write annotations into this PDF: {e.__class__.__name__}") from None
    name = att.filename[:-4] if att.filename.lower().endswith(".pdf") else att.filename
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": attachment_header(f"{name} (anotado).pdf")})

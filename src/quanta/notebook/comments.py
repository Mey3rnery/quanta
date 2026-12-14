"""Comments under notebook entries and @mentions of people (in comments and in the entry text).

Writing `@username` warns that person (bell + e-mail). In an entry, only people newly mentioned in a revision are
warned (and only if they can open it), so saving the same text again doesn't repeat the warning."""

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.deps import current_user, get_db, require
from ..core.models import User
from ..core.notify import notify
from . import access
from .models import Entry, EntryComment

# "@ana" but not "[@Filme…](…)" (references) nor e-mail addresses (x@y)
MENTION = re.compile(r"(?<![\w\[/.@-])@([a-z0-9][a-z0-9._-]{1,63})", re.IGNORECASE)

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])


def mentioned(db: Session, text: str) -> list[User]:
    names = {m.group(1).lower().rstrip("._-") for m in MENTION.finditer(text or "")}
    if not names:
        return []
    return list(db.scalars(select(User).where(User.username.in_(names), User.active.is_(True), User.peer_id.is_(None))))


def notify_new_mentions(db: Session, entry: Entry, old_body: str, new_body: str, by: User) -> None:
    before = {u.id for u in mentioned(db, old_body)}
    new = [u for u in mentioned(db, new_body) if u.id not in before and u.id != by.id and access.level(db, u, entry)]
    if new:
        notify(db, new, "entry.mentioned", f"/notebook/entries/{entry.id}", title=entry.head.title, by=by.display_name)


def _out(c: EntryComment, user: User) -> dict:
    return {"id": c.id, "body": "" if c.deleted else c.body, "deleted": c.deleted, "revision": c.revision_number,
            "created_at": c.created_at, "author": c.user.display_name if c.user else "?",
            "username": c.user.username if c.user else "", "mine": c.user_id == user.id,
            "can_delete": not c.deleted and (c.user_id == user.id or user.can("admin"))}


@router.get("/entries/{entry_id}/comments")
def list_comments(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    access.get_entry(db, user, entry_id)
    rows = db.scalars(select(EntryComment).where(EntryComment.entry_id == entry_id).order_by(EntryComment.id))
    return [_out(c, user) for c in rows]


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


@router.post("/entries/{entry_id}/comments", status_code=201)
def add_comment(entry_id: int, data: CommentIn, user: User = Depends(require("member")), db: Session = Depends(get_db)):
    e = access.get_entry(db, user, entry_id)
    c = EntryComment(entry_id=e.id, user_id=user.id, revision_number=e.head.number, body=data.body.strip())
    db.add(c)
    db.flush()
    link = f"/notebook/entries/{e.id}#c{c.id}"
    who = [u for u in mentioned(db, c.body) if u.id != user.id and access.level(db, u, e)]
    if who:
        notify(db, who, "entry.mentioned", link, title=e.head.title, by=user.display_name)
    if e.created_by_id != user.id and e.created_by_id not in {u.id for u in who}:
        notify(db, [e.created_by], "entry.commented", link, title=e.head.title, by=user.display_name)
    db.commit()
    db.refresh(c)
    return _out(c, user)


@router.delete("/comments/{cid}", status_code=204)
def delete_comment(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(EntryComment, cid)
    if c is None or c.deleted:
        raise HTTPException(404, "comentário não encontrado")
    if c.user_id != user.id and not user.can("admin"):
        raise HTTPException(403, "só quem escreveu (ou um admin) apaga o comentário")
    c.deleted = True  # the row stays (and shows "comment removed"), so the thread keeps making sense
    db.commit()

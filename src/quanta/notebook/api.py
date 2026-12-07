from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings, require
from ..core.models import User
from ..db import utcnow
from . import storage
from .integrity import GENESIS, revision_hash, verify_chain
from .models import Attachment, Entry, Project, Revision, Tag, entry_tags
from .render import render_markdown
from .schemas import (
    AttachmentOut,
    EntryCreate,
    EntryIn,
    EntryOut,
    EntrySummary,
    ProjectIn,
    ProjectOut,
    RevisionDetail,
    RevisionOut,
    VerifyOut,
)
from .search import index_entry, search_entries

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])

# guests can read; writing needs at least "member"
writer = require("member")


# ---------------------------------------------------------------- helpers


def _entry_or_404(db: Session, entry_id: int) -> Entry:
    entry = db.get(Entry, entry_id)
    if entry is None:
        raise HTTPException(404, "entry not found")
    return entry


def _check_can_edit(entry: Entry, user: User) -> None:
    """Entries belong to their author; admins may also edit (still leaving a revision)."""
    if entry.created_by_id != user.id and not user.can("admin"):
        raise HTTPException(403, "only the author or an admin can change this entry")


def _tags(db: Session, names: list[str]) -> list[Tag]:
    existing = {t.name: t for t in db.scalars(select(Tag).where(Tag.name.in_(names)))}
    return [existing.get(n) or Tag(name=n) for n in names]


def _append_revision(db: Session, entry: Entry, title: str, body: str, user: User) -> Revision:
    prev = entry.revisions[-1] if entry.revisions else None
    now = utcnow()
    number = prev.number + 1 if prev else 1
    prev_hash = prev.hash if prev else GENESIS
    rev = Revision(
        entry=entry,
        number=number,
        title=title,
        body=body,
        author=user.username,
        author_id=user.id,
        created_at=now,
        prev_hash=prev_hash,
        hash=revision_hash(
            entry_id=entry.id,
            number=number,
            title=title,
            body=body,
            author=user.username,
            created_at=now,
            prev_hash=prev_hash,
        ),
    )
    db.add(rev)
    entry.updated_at = now
    index_entry(db, entry.id, title, body)
    return rev


def _summary(entry: Entry, snippet: str | None = None) -> EntrySummary:
    head = entry.head
    return EntrySummary(
        id=entry.id,
        project_id=entry.project_id,
        title=head.title,
        tags=[t.name for t in entry.tags],
        author=entry.created_by.username,
        author_name=entry.created_by.display_name,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
        revision=head.number,
        snippet=snippet,
    )


def _full(entry: Entry) -> EntryOut:
    head = entry.head
    return EntryOut(
        **_summary(entry).model_dump(),
        body=head.body,
        html=render_markdown(head.body),
        attachments=[AttachmentOut.model_validate(a) for a in entry.attachments],
    )


# ---------------------------------------------------------------- projects


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(db: Session = Depends(get_db)):
    counts = dict(
        db.execute(select(Entry.project_id, func.count()).group_by(Entry.project_id)).all()
    )
    projects = db.scalars(select(Project).order_by(Project.name)).all()
    return [
        ProjectOut.model_validate(p).model_copy(update={"entry_count": counts.get(p.id, 0)})
        for p in projects
    ]


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(data: ProjectIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    if db.scalar(select(Project).where(Project.name == data.name)):
        raise HTTPException(409, "a project with this name already exists")
    project = Project(**data.model_dump(), created_by_id=user.id)
    db.add(project)
    db.flush()
    audit(db, user, "project.create", project)
    db.commit()
    return ProjectOut.model_validate(project)


@router.put("/projects/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int, data: ProjectIn, user: User = Depends(writer), db: Session = Depends(get_db)
):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "project not found")
    if project.created_by_id != user.id and not user.can("manager"):
        raise HTTPException(403, "only the project creator or a manager can edit it")
    for k, v in data.model_dump().items():
        setattr(project, k, v)
    audit(db, user, "project.update", project)
    db.commit()
    return ProjectOut.model_validate(project)


# ---------------------------------------------------------------- entries


@router.get("/entries", response_model=list[EntrySummary])
def list_entries(
    project_id: int | None = None,
    tag: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
):
    snippets: dict[int, str] = {}
    stmt = select(Entry)
    if q:
        snippets = dict(search_entries(db, q))
        if not snippets:
            return []
        stmt = stmt.where(Entry.id.in_(snippets))
    if project_id is not None:
        stmt = stmt.where(Entry.project_id == project_id)
    if tag:
        stmt = stmt.where(Entry.tags.any(Tag.name == tag.lower()))
    entries = db.scalars(stmt.order_by(Entry.updated_at.desc())).all()
    if q:  # keep relevance order
        order = {eid: i for i, eid in enumerate(snippets)}
        entries = sorted(entries, key=lambda e: order[e.id])
    return [_summary(e, snippets.get(e.id)) for e in entries]


@router.post("/entries", response_model=EntryOut, status_code=201)
def create_entry(data: EntryCreate, user: User = Depends(writer), db: Session = Depends(get_db)):
    if db.get(Project, data.project_id) is None:
        raise HTTPException(404, "project not found")
    now = utcnow()
    entry = Entry(project_id=data.project_id, created_by_id=user.id, created_at=now, updated_at=now)
    entry.tags = _tags(db, data.tags)
    db.add(entry)
    db.flush()  # assigns entry.id, needed in the revision hash
    _append_revision(db, entry, data.title, data.body, user)
    audit(db, user, "entry.create", entry)
    db.commit()
    db.refresh(entry)
    return _full(entry)


@router.get("/entries/{entry_id}", response_model=EntryOut)
def get_entry(entry_id: int, db: Session = Depends(get_db)):
    return _full(_entry_or_404(db, entry_id))


@router.put("/entries/{entry_id}", response_model=EntryOut)
def update_entry(
    entry_id: int, data: EntryIn, user: User = Depends(writer), db: Session = Depends(get_db)
):
    """Editing never overwrites: it appends a new revision to the hash chain."""
    entry = _entry_or_404(db, entry_id)
    _check_can_edit(entry, user)
    head = entry.head
    entry.tags = _tags(db, data.tags)
    if (data.title, data.body) != (head.title, head.body):
        rev = _append_revision(db, entry, data.title, data.body, user)
        audit(db, user, "entry.revise", entry, revision=rev.number)
    db.commit()
    db.refresh(entry)
    return _full(entry)


@router.get("/entries/{entry_id}/revisions", response_model=list[RevisionOut])
def list_revisions(entry_id: int, db: Session = Depends(get_db)):
    return _entry_or_404(db, entry_id).revisions


@router.get("/entries/{entry_id}/revisions/{number}", response_model=RevisionDetail)
def get_revision(entry_id: int, number: int, db: Session = Depends(get_db)):
    rev = db.scalar(
        select(Revision).where(Revision.entry_id == entry_id, Revision.number == number)
    )
    if rev is None:
        raise HTTPException(404, "revision not found")
    return RevisionDetail(
        **RevisionOut.model_validate(rev).model_dump(),
        body=rev.body,
        html=render_markdown(rev.body),
    )


@router.get("/entries/{entry_id}/verify", response_model=VerifyOut)
def verify_entry(
    entry_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    entry = _entry_or_404(db, entry_id)
    problems = verify_chain(entry.revisions)
    for a in entry.attachments:
        if not storage.verify(settings.attachments_dir, a.sha256):
            problems.append(f"attachment {a.filename!r}: file missing or corrupted")
    return VerifyOut(
        entry_id=entry.id, ok=not problems, revisions=len(entry.revisions), problems=problems
    )


# ---------------------------------------------------------------- attachments


@router.post("/entries/{entry_id}/attachments", response_model=AttachmentOut, status_code=201)
def upload_attachment(
    entry_id: int,
    file: UploadFile,
    user: User = Depends(writer),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    entry = _entry_or_404(db, entry_id)
    _check_can_edit(entry, user)
    sha, size = storage.store(settings.attachments_dir, file.file)
    att = Attachment(
        entry=entry,
        filename=(file.filename or "file").replace("\\", "/").rsplit("/", 1)[-1],
        sha256=sha,
        size=size,
        media_type=file.content_type or "application/octet-stream",
        uploaded_by_id=user.id,
    )
    db.add(att)
    db.flush()
    audit(db, user, "attachment.upload", att, entry_id=entry.id, sha256=sha)
    db.commit()
    return AttachmentOut.model_validate(att)


@router.get("/attachments/{attachment_id}")
def download_attachment(
    attachment_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    att = db.get(Attachment, attachment_id)
    if att is None:
        raise HTTPException(404, "attachment not found")
    path = storage.path_for(settings.attachments_dir, att.sha256)
    if not path.exists():
        raise HTTPException(410, "attachment file is missing from storage")
    return FileResponse(path, media_type=att.media_type, filename=att.filename)


# ---------------------------------------------------------------- tags & misc


@router.get("/tags", response_model=list[str])
def list_tags(db: Session = Depends(get_db)):
    """Tags currently used by at least one entry."""
    stmt = (
        select(Tag.name)
        .join(entry_tags, entry_tags.c.tag_id == Tag.id)
        .distinct()
        .order_by(Tag.name)
    )
    return db.scalars(stmt).all()


class RenderIn(BaseModel):
    body: str = ""


@router.post("/render")
def render_preview(payload: RenderIn):
    return {"html": render_markdown(payload.body)}

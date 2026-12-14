from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, object_session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings, require
from ..core.models import User
from ..db import utcnow
from . import storage
from .compare import blocks_of, compare, looks, pieces, words_under
from .integrity import GENESIS, revision_hash, verify_chain
from . import access
from .access import EDIT, FULL, NAMES, Pages
from .access import get_entry as get_page
from .models import Attachment, Entry, EntryDraft, EntryTemplate, NotebookFile, Project, Revision, Tag, entry_tags
from .render import render_markdown
from .schemas import (
    AttachmentOut,
    DraftIn,
    DraftOut,
    EntryCreate,
    EntryIn,
    EntryOut,
    EntrySummary,
    ProjectIn,
    ProjectOut,
    RevisionDetail,
    RevisionOut,
    TemplateIn,
    TemplateOut,
    VerifyOut,
)
from .comments import notify_new_mentions
from .refs import set_entry_refs
from .signing import verify_signatures
from .search import index_entry, search_entries

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])

# guests can read; writing needs at least "member"
writer = require("member")


# ---------------------------------------------------------------- helpers


def _tags(db: Session, names: list[str]) -> list[Tag]:
    existing = {t.name: t for t in db.scalars(select(Tag).where(Tag.name.in_(names)))}
    return [existing.get(n) or Tag(name=n) for n in names]


def _append_revision(db: Session, entry: Entry, title: str, body: str, user: User, blocks: str = "") -> Revision:
    prev = entry.revisions[-1] if entry.revisions else None
    now = utcnow()
    number = prev.number + 1 if prev else 1
    prev_hash = prev.hash if prev else GENESIS
    rev = Revision(
        entry=entry,
        number=number,
        title=title,
        body=body,
        blocks=blocks,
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
            blocks=blocks,
        ),
    )
    db.add(rev)
    entry.updated_at = now
    index_entry(db, entry.id, title, body + words_under(blocks))
    set_entry_refs(db, entry.id, body)
    from ..inventory.usage import take_from_stock

    take_from_stock(db, entry.id, body, user)
    return rev


def _summary(entry: Entry, level: int, parent_id: int | None, snippet: str | None = None) -> EntrySummary:
    head = entry.head
    wrote = object_session(entry).get(User, head.author_id) if head.author_id else None  # the page may have gone to somebody else since
    return EntrySummary(
        id=entry.id,
        parent_id=parent_id,
        title=head.title,
        tags=[t.name for t in entry.tags],
        author=entry.created_by.username,
        author_name=(wrote or entry.created_by).display_name,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
        revision=head.number,
        snippet=snippet,
        icon=entry.icon,
        cover=entry.cover,
        level=NAMES[level],
        trashed_at=entry.trashed_at,
    )


def _full(db: Session, user: User, entry: Entry) -> EntryOut:
    head = entry.head
    level = access.level(db, user, entry)
    parent = db.get(Entry, entry.parent_id) if entry.parent_id else None
    draft = db.get(EntryDraft, (entry.id, user.id)) if level >= EDIT else None
    return EntryOut(
        **_summary(entry, level, parent.id if parent and access.level(db, user, parent) else None).model_dump(),
        body=head.body,
        blocks=head.blocks or "",
        html=render_markdown(head.body),
        attachments=[AttachmentOut.model_validate(a) for a in entry.attachments],
        draft=DraftOut.model_validate(draft) if draft else None,
        project_id=db.scalar(select(Project.id).where(Project.page_id == entry.id, Project.archived.is_(False))),
    )


def _new_page(db: Session, user: User, data: EntryIn, parent: Entry | None, scope: str, server_role: str = "view") -> Entry:
    now = utcnow()
    siblings = Entry.parent_id == parent.id if parent else (Entry.parent_id.is_(None)) & (Entry.created_by_id == user.id)
    entry = Entry(parent_id=parent.id if parent else None, scope="inherit" if parent else scope, server_role=server_role,
                  position=(db.scalar(select(func.max(Entry.position)).where(siblings)) or 0) + 1,
                  created_by_id=user.id, created_at=now, updated_at=now)
    entry.tags = _tags(db, data.tags or [])
    db.add(entry)
    db.flush()  # assigns entry.id, needed in the revision hash
    _append_revision(db, entry, data.title, data.body, user, data.blocks)
    db.flush()
    notify_new_mentions(db, entry, "", data.body, user)
    audit(db, user, "entry.create", entry)
    return entry


# ---------------------------------------------------------------- projects


def _project_out(p: Project) -> ProjectOut:
    return ProjectOut(id=p.id, page_id=p.page_id, name=p.name, icon=p.page.icon, created_at=p.created_at)


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Pages marked as projects that you can see: what bookings and purchases offer."""
    pages = Pages(db, user)
    rows = [p for p in db.scalars(select(Project).where(Project.archived.is_(False))) if p.page_id in pages]
    return sorted((_project_out(p) for p in rows), key=lambda p: p.name.lower())


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(data: ProjectIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    page = _new_page(db, user, EntryIn(title=data.name, body=data.description), None, data.scope, data.server_role)
    project = Project(page_id=page.id)
    db.add(project)
    db.flush()
    audit(db, user, "project.create", project)
    db.commit()
    return _project_out(project)


class ProjectFlag(BaseModel):
    on: bool


@router.put("/entries/{entry_id}/project", status_code=204)
def set_project(entry_id: int, data: ProjectFlag, user: User = Depends(writer), db: Session = Depends(get_db)):
    """Offer (or stop offering) the page as a project."""
    e = get_page(db, user, entry_id, FULL)
    p = db.scalar(select(Project).where(Project.page_id == e.id))
    if p is None and data.on:
        db.add(Project(page_id=e.id))
    elif p is not None:
        p.archived = not data.on
    db.commit()


# ---------------------------------------------------------------- entries


@router.get("/entries", response_model=list[EntrySummary])
def list_entries(
    project_id: int | None = None,
    parent_id: int | None = None,
    tag: str | None = None,
    q: str | None = None,
    limit: int = 200,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Pages you can see. `project_id`: everything inside that project; `parent_id`: directly inside that page."""
    pages = Pages(db, user)
    ids = set(pages.level)
    snippets: dict[int, str] = {}
    if q:
        snippets = dict(search_entries(db, q, ids))
        ids &= snippets.keys()
    if project_id is not None:
        p = db.get(Project, project_id)
        ids &= set(pages.below(p.page_id)) - {p.page_id} if p else set()
    if parent_id is not None:
        ids = {i for i in ids if pages.parent(i) == parent_id}
    if tag:
        ids &= set(db.scalars(select(Entry.id).where(Entry.tags.any(Tag.name == tag.lower()))))
    order = list(snippets) if q else list(db.scalars(select(Entry.id).order_by(Entry.updated_at.desc(), Entry.id.desc())))
    picked = [i for i in order if i in ids][: max(1, min(limit, 500))]
    by_id = {e.id: e for e in db.scalars(select(Entry).where(Entry.id.in_(picked)))}
    return [_summary(by_id[i], pages.level[i], pages.parent(i), snippets.get(i)) for i in picked]


@router.post("/entries", response_model=EntryOut, status_code=201)
def create_entry(data: EntryCreate, user: User = Depends(writer), db: Session = Depends(get_db)):
    if data.key and (made := db.scalar(select(Entry).where(Entry.made_key == data.key, Entry.created_by_id == user.id))):
        return _full(db, user, made)
    parent_id = data.parent_id
    if parent_id is None and data.project_id is not None:
        p = db.get(Project, data.project_id)
        if p is None:
            raise HTTPException(404, "projeto não encontrado")
        parent_id = p.page_id
    parent = get_page(db, user, parent_id, EDIT) if parent_id is not None else None
    entry = _new_page(db, user, data, parent, data.scope)
    entry.made_key = data.key
    db.commit()
    db.refresh(entry)
    return _full(db, user, entry)


@router.get("/entries/{entry_id}", response_model=EntryOut)
def get_entry(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _full(db, user, get_page(db, user, entry_id))


def _revise(db: Session, entry: Entry, user: User, title: str, body: str, blocks: str) -> None:
    head = entry.head
    if (title, body, blocks) != (head.title, head.body, head.blocks or ""):
        old_body = head.body
        rev = _append_revision(db, entry, title, body, user, blocks)
        db.flush()
        notify_new_mentions(db, entry, old_body, body, user)
        audit(db, user, "entry.revise", entry, revision=rev.number)


NEWER = "outra pessoa mudou esta página enquanto você escrevia"


@router.put("/entries/{entry_id}", response_model=EntryOut)
def update_entry(
    entry_id: int, data: EntryIn, user: User = Depends(writer), db: Session = Depends(get_db)
):
    """Editing never overwrites: it appends a new revision to the hash chain."""
    entry = get_page(db, user, entry_id, EDIT)
    head = entry.head
    # the same text again is no conflict: the device did not hear the answer of the first time
    if data.base_revision is not None and data.base_revision != head.number and (data.title, data.body, data.blocks) != (head.title, head.body, head.blocks or ""):
        raise HTTPException(409, NEWER)
    if data.tags is not None:
        entry.tags = _tags(db, data.tags)
    _revise(db, entry, user, data.title, data.body, data.blocks)
    if draft := db.get(EntryDraft, (entry.id, user.id)):
        db.delete(draft)
    db.commit()
    db.refresh(entry)
    return _full(db, user, entry)


class TagsIn(BaseModel):
    tags: list[str]


@router.put("/entries/{entry_id}/tags", status_code=204)
def set_tags(entry_id: int, data: TagsIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    entry = get_page(db, user, entry_id, EDIT)
    entry.tags = _tags(db, EntryIn(tags=data.tags).tags or [])
    db.commit()


# ---------------------------------------------------------------- drafts: typing is saved all the time, revisions are not


@router.put("/entries/{entry_id}/draft", status_code=204)
def save_draft(entry_id: int, data: DraftIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    entry = get_page(db, user, entry_id, EDIT)
    db.merge(EntryDraft(entry_id=entry.id, user_id=user.id, updated_at=utcnow(), **data.model_dump()))
    db.commit()


@router.post("/entries/{entry_id}/draft/commit", status_code=204)
def commit_draft(entry_id: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    """Turns your draft into a revision (called when you leave the page)."""
    entry = get_page(db, user, entry_id, EDIT)
    draft = db.get(EntryDraft, (entry.id, user.id))
    if draft is None:
        return
    if draft.base_revision != entry.head.number:
        raise HTTPException(409, NEWER)
    _revise(db, entry, user, draft.title, draft.body, draft.blocks)
    db.delete(draft)
    db.commit()


@router.delete("/entries/{entry_id}/draft", status_code=204)
def discard_draft(entry_id: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    get_page(db, user, entry_id)
    if draft := db.get(EntryDraft, (entry_id, user.id)):
        db.delete(draft)
        db.commit()


# ---------------------------------------------------------------- revisions


@router.get("/entries/{entry_id}/revisions", response_model=list[RevisionOut])
def list_revisions(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return get_page(db, user, entry_id).revisions


@router.get("/entries/{entry_id}/revisions/{number}", response_model=RevisionDetail)
def get_revision(entry_id: int, number: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_page(db, user, entry_id)
    rev = db.scalar(
        select(Revision).where(Revision.entry_id == entry_id, Revision.number == number)
    )
    if rev is None:
        raise HTTPException(404, "revision not found")
    return RevisionDetail(
        **RevisionOut.model_validate(rev).model_dump(),
        body=rev.body,
        blocks=rev.blocks or "",
        html=render_markdown(rev.body),
    )


@router.get("/entries/{entry_id}/compare/{old}/{new}")
def compare_revisions(entry_id: int, old: int, new: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                      settings: Settings = Depends(get_settings)):
    """Two revisions side by side: the rows that are the same, changed, removed and added."""
    get_page(db, user, entry_id)
    revs = {r.number: r for r in db.scalars(select(Revision).where(Revision.entry_id == entry_id, Revision.number.in_((old, new))))}
    if old not in revs or new not in revs:
        raise HTTPException(404, "versão não encontrada")
    a, b = revs[old], revs[new]
    rows = compare(*(pieces(db, settings.attachments_dir, r) for r in (a, b)))
    return {"old": RevisionOut.model_validate(a), "new": RevisionOut.model_validate(b), "rows": rows,
            "looks": looks(blocks_of(a), blocks_of(b)), "other": a.blocks != b.blocks}  # colors, columns…: they are in the blocks but not in the text


@router.get("/entries/{entry_id}/verify", response_model=VerifyOut)
def verify_entry(entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings)):
    entry = get_page(db, user, entry_id)
    problems = verify_chain(entry.revisions)
    problems += verify_signatures(entry)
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
    entry = get_page(db, user, entry_id, EDIT)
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
    attachment_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings)
):
    att = db.get(Attachment, attachment_id)
    if att is None or not access.level(db, user, att.entry):
        raise HTTPException(404, "attachment not found")
    path = storage.path_for(settings.attachments_dir, att.sha256)
    if not path.exists():
        raise HTTPException(410, "attachment file is missing from storage")
    return FileResponse(path, media_type=att.media_type, filename=att.filename)


# ---------------------------------------------------------------- templates


def _template_out(t: EntryTemplate, user: User) -> TemplateOut:
    return TemplateOut(id=t.id, name=t.name, description=t.description, icon=t.icon, blocks=t.blocks,
                       tags=[x for x in t.tags.split(",") if x], shared=t.shared,
                       author=t.created_by.display_name if t.created_by else None, mine=t.created_by_id == user.id,
                       updated_at=t.updated_at)


def _template(db: Session, tid: int, user: User, edit: bool = False) -> EntryTemplate:
    t = db.get(EntryTemplate, tid)
    if t is None or not (t.shared or t.created_by_id == user.id):
        raise HTTPException(404, "modelo não encontrado")
    if edit and t.created_by_id != user.id and not user.can("admin"):
        raise HTTPException(403, "só quem criou o modelo (ou um admin) pode mudá-lo")
    return t


@router.get("/entry-templates", response_model=list[TemplateOut])
def list_templates(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Your own templates and the ones shared with everybody (the built-in ones live in the interface)."""
    rows = db.scalars(select(EntryTemplate).where(or_(EntryTemplate.shared, EntryTemplate.created_by_id == user.id))
                      .order_by(EntryTemplate.name))
    return [_template_out(t, user) for t in rows]


@router.post("/entry-templates", response_model=TemplateOut, status_code=201)
def create_template(data: TemplateIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    t = EntryTemplate(name=data.name.strip(), description=data.description, icon=data.icon, blocks=data.blocks,
                      tags=",".join(sorted({x.strip().lower() for x in data.tags if x.strip()})), shared=data.shared,
                      created_by_id=user.id)
    db.add(t)
    db.flush()
    audit(db, user, "entry_template.create", t)
    db.commit()
    db.refresh(t)
    return _template_out(t, user)


@router.put("/entry-templates/{tid}", response_model=TemplateOut)
def update_template(tid: int, data: TemplateIn, user: User = Depends(writer), db: Session = Depends(get_db)):
    t = _template(db, tid, user, edit=True)
    t.name, t.description, t.icon, t.blocks, t.shared = data.name.strip(), data.description, data.icon, data.blocks, data.shared
    t.tags = ",".join(sorted({x.strip().lower() for x in data.tags if x.strip()}))
    t.updated_at = utcnow()
    audit(db, user, "entry_template.update", t)
    db.commit()
    db.refresh(t)
    return _template_out(t, user)


@router.delete("/entry-templates/{tid}", status_code=204)
def delete_template(tid: int, user: User = Depends(writer), db: Session = Depends(get_db)):
    t = _template(db, tid, user, edit=True)
    audit(db, user, "entry_template.delete", t)
    db.delete(t)
    db.commit()


# ---------------------------------------------------------------- files put into entries by the block editor


@router.post("/notebook-files", status_code=201)
def upload_notebook_file(file: UploadFile, user: User = Depends(writer), db: Session = Depends(get_db),
                         settings: Settings = Depends(get_settings)):
    sha, size = storage.store(settings.attachments_dir, file.file)
    name = (file.filename or "arquivo").replace("\\", "/").rsplit("/", 1)[-1][:255]
    f = NotebookFile(filename=name, sha256=sha, size=size, media_type=file.content_type or "application/octet-stream",
                     uploaded_by_id=user.id)
    db.add(f)
    db.commit()
    # the hash in the address ties the entry (and its revision hash) to the exact file content
    return {"id": f.id, "url": f"/api/notebook-files/{f.id}/{sha[:16]}/{quote(name)}", "sha256": sha, "size": size}


@router.get("/notebook-files/{fid}/{short}/{name}")
def get_notebook_file(fid: int, short: str, name: str, db: Session = Depends(get_db),
                      settings: Settings = Depends(get_settings)):
    f = db.get(NotebookFile, fid)
    if f is None or not f.sha256.startswith(short):
        raise HTTPException(404, "arquivo não encontrado")
    path = storage.path_for(settings.attachments_dir, f.sha256)
    if not path.exists():
        raise HTTPException(410, "o arquivo sumiu do armazenamento")
    inline = f.media_type.startswith(("image/", "video/", "audio/")) or f.media_type == "application/pdf"
    return FileResponse(path, media_type=f.media_type, filename=f.filename,
                        content_disposition_type="inline" if inline else "attachment")


# ---------------------------------------------------------------- tags & misc


@router.get("/tags", response_model=list[str])
def list_tags(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Tags used in the pages you can see."""
    pages = Pages(db, user)
    rows = db.execute(select(Tag.name, entry_tags.c.entry_id).join(entry_tags, entry_tags.c.tag_id == Tag.id))
    return sorted({name for name, eid in rows if eid in pages})


class RenderIn(BaseModel):
    body: str = ""


@router.post("/render")
def render_preview(payload: RenderIn):
    return {"html": render_markdown(payload.body)}

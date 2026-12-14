import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator



class ProjectIn(BaseModel):
    """A new page already marked as a project (see Project)."""
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    scope: Literal["private", "server"] = "private"
    server_role: Literal["view", "edit"] = "view"


class ProjectOut(BaseModel):
    id: int
    page_id: int
    name: str
    icon: str = ""
    created_at: datetime


MAX_BLOCKS = 5_000_000  # characters of block JSON


def _check_blocks(v: str) -> str:
    if not v:
        return ""
    if len(v) > MAX_BLOCKS:
        raise ValueError("entrada grande demais")
    try:
        doc = json.loads(v)
    except ValueError:
        raise ValueError("blocos inválidos (JSON)") from None
    if not isinstance(doc, list):
        raise ValueError("blocos inválidos: esperava uma lista")
    return v


class EntryIn(BaseModel):
    title: str = Field("", max_length=300)  # empty shows as "untitled"
    body: str = ""
    blocks: str = ""  # BlockNote document as JSON text; body is then its Markdown version
    tags: list[str] | None = None  # None: leave them as they are
    base_revision: int | None = None  # the revision this text started from; refused if there is a newer one

    _blocks = field_validator("blocks")(classmethod(lambda cls, v: _check_blocks(v)))

    @field_validator("tags")
    @classmethod
    def _normalize_tags(cls, tags: list[str] | None) -> list[str] | None:
        if tags is None:
            return None
        clean = {t.strip().lower() for t in tags if t.strip()}
        if any(len(t) > 64 for t in clean):
            raise ValueError("tag longer than 64 characters")
        return sorted(clean)


class EntryCreate(EntryIn):
    parent_id: int | None = None
    project_id: int | None = None  # same as giving the project's page as parent_id
    scope: Literal["private", "server"] = "private"  # only for pages outside any other
    key: str | None = Field(None, max_length=40)  # sent again with the same key, it is the same page


class DraftIn(BaseModel):
    title: str = Field("", max_length=300)
    body: str = ""
    blocks: str = ""
    base_revision: int

    _blocks = field_validator("blocks")(classmethod(lambda cls, v: _check_blocks(v)))


class DraftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str
    body: str
    blocks: str
    base_revision: int
    updated_at: datetime


class RevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    number: int
    title: str
    author: str
    created_at: datetime
    hash: str
    prev_hash: str


class RevisionDetail(RevisionOut):
    body: str
    blocks: str = ""
    html: str


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    filename: str
    sha256: str
    size: int
    media_type: str
    created_at: datetime


class EntrySummary(BaseModel):
    id: int
    parent_id: int | None
    title: str
    tags: list[str]
    author: str
    author_name: str
    created_at: datetime
    updated_at: datetime
    revision: int
    snippet: str | None = None
    icon: str = ""
    cover: str = ""
    level: Literal["view", "edit", "full"]
    trashed_at: datetime | None = None


class EntryOut(EntrySummary):
    body: str
    blocks: str = ""
    html: str
    attachments: list[AttachmentOut]
    draft: DraftOut | None = None  # yours, not yet a revision
    project_id: int | None = None  # when this page is offered as a project in bookings and purchases


class VerifyOut(BaseModel):
    entry_id: int
    ok: bool
    revisions: int
    problems: list[str]


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=300)
    icon: str = Field("", max_length=8)
    blocks: str
    tags: list[str] = []
    shared: bool = False

    _blocks = field_validator("blocks")(classmethod(lambda cls, v: _check_blocks(v)))


class TemplateOut(BaseModel):
    id: int
    name: str
    description: str
    icon: str
    blocks: str
    tags: list[str]
    shared: bool
    author: str | None
    mine: bool
    updated_at: datetime

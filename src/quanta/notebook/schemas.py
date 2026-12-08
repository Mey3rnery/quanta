import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Kind = Literal["experimental", "computational", "mixed"]


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    kind: Kind = "mixed"


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str
    kind: Kind
    created_at: datetime
    entry_count: int = 0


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
    title: str = Field(min_length=1, max_length=300)
    body: str = ""
    blocks: str = ""  # BlockNote document as JSON text; body is then its Markdown version
    tags: list[str] = []

    _blocks = field_validator("blocks")(classmethod(lambda cls, v: _check_blocks(v)))

    @field_validator("tags")
    @classmethod
    def _normalize_tags(cls, tags: list[str]) -> list[str]:
        clean = {t.strip().lower() for t in tags if t.strip()}
        if any(len(t) > 64 for t in clean):
            raise ValueError("tag longer than 64 characters")
        return sorted(clean)


class EntryCreate(EntryIn):
    project_id: int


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
    project_id: int
    title: str
    tags: list[str]
    author: str
    author_name: str
    created_at: datetime
    updated_at: datetime
    revision: int
    snippet: str | None = None


class EntryOut(EntrySummary):
    body: str
    blocks: str = ""
    html: str
    attachments: list[AttachmentOut]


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

"""Tamper-evidence for notebook entries.

Every revision stores the hash of the previous one, so editing or deleting any
past revision in the database breaks the chain and is detected by `verify_chain`.
"""

import hashlib
import json
from datetime import UTC, datetime

from .models import Revision

GENESIS = "0" * 64


def timestamp(dt: datetime) -> str:
    # SQLite drops tzinfo on read; all our datetimes are UTC.
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def revision_hash(
    *,
    entry_id: int,
    number: int,
    title: str,
    body: str,
    author: str,
    created_at: datetime,
    prev_hash: str,
    blocks: str = "",
) -> str:
    fields = {
        "entry_id": entry_id,
        "number": number,
        "title": title,
        "body": body,
        "author": author,
        "created_at": timestamp(created_at),
        "prev_hash": prev_hash,
    }
    if blocks:  # only block-editor revisions carry it, so the hashes of older revisions don't change
        fields["blocks"] = blocks
    payload = json.dumps(
        fields,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def hash_of(rev: Revision) -> str:
    return revision_hash(
        entry_id=rev.entry_id,
        number=rev.number,
        title=rev.title,
        body=rev.body,
        author=rev.author,
        created_at=rev.created_at,
        prev_hash=rev.prev_hash,
        blocks=rev.blocks or "",
    )


def verify_chain(revisions: list[Revision]) -> list[str]:
    """Return a list of problems; empty means the chain is intact."""
    problems = []
    prev = GENESIS
    for expected_number, rev in enumerate(revisions, start=1):
        if rev.number != expected_number:
            problems.append(f"revision {rev.number}: expected number {expected_number}")
        if rev.prev_hash != prev:
            problems.append(f"revision {rev.number}: prev_hash does not match")
        if hash_of(rev) != rev.hash:
            problems.append(f"revision {rev.number}: content hash mismatch")
        prev = rev.hash
    return problems

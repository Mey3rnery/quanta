"""Full-text search over the current title/body of each entry.

SQLite uses an FTS5 table (created by the migrations). Other databases fall back to a
simple in-Python scan for now (PostgreSQL tsvector is on the roadmap).
"""

import html
import re

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .compare import words_under
from .models import Revision


def _is_sqlite(db: Session) -> bool:
    return db.get_bind().dialect.name == "sqlite"


def index_entry(db: Session, entry_id: int, title: str, body: str) -> None:
    if not _is_sqlite(db):
        return
    db.execute(text("DELETE FROM entry_fts WHERE rowid = :id"), {"id": entry_id})
    db.execute(
        text("INSERT INTO entry_fts(rowid, title, body) VALUES (:id, :t, :b)"),
        {"id": entry_id, "t": title, "b": body},
    )


def search_entries(db: Session, query: str, allowed: set[int], limit: int = 50) -> list[tuple[int, str]]:
    """Only looks at the `allowed` pages (the ones the person can see). Return (entry_id, snippet) pairs ranked by relevance. Snippets are HTML-safe,
    with matches wrapped in <mark>."""
    terms = [t for t in query.split() if t.strip()]
    if not terms:
        return []
    if _is_sqlite(db):
        # Quote each term so user input can't break FTS5 query syntax.
        fts_query = " ".join('"{}"*'.format(t.replace('"', '""')) for t in terms)
        rows = db.execute(
            text(
                "SELECT rowid, snippet(entry_fts, 1, char(2), char(3), '…', 16) "
                "FROM entry_fts WHERE entry_fts MATCH :q ORDER BY rank"
            ),
            {"q": fts_query},
        )
        return [(r[0], _mark(r[1])) for r in rows if r[0] in allowed][:limit]

    head = (
        select(Revision.entry_id, Revision.title, Revision.body, Revision.blocks)
        .order_by(Revision.entry_id, Revision.number.desc())
    )
    seen, out = set(), []
    for entry_id, title, body, blocks in db.execute(head):
        if entry_id in seen or entry_id not in allowed:
            continue
        seen.add(entry_id)
        body += words_under(blocks)
        hay = f"{title}\n{body}".lower()
        if all(t.lower() in hay for t in terms):
            i = hay.find(terms[0].lower())
            out.append((entry_id, html.escape(body[max(0, i - 60) : i + 100])))
            if len(out) >= limit:
                break
    return out


def _mark(snippet: str) -> str:
    # FTS markers are control chars, so we can escape the text first and then add tags.
    return re.sub("\x02", "<mark>", re.sub("\x03", "</mark>", html.escape(snippet)))


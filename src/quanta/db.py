from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .models import Base


def make_engine(db_path) -> Engine:
    engine = create_engine(
        f"sqlite:///{db_path}", connect_args={"check_same_thread": False}
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        # Full-text index over the *current* title/body of each entry (rowid = entry id).
        conn.execute(
            text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS entry_fts "
                "USING fts5(title, body, tokenize='unicode61 remove_diacritics 2')"
            )
        )
    return engine


def make_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


def index_entry(db: Session, entry_id: int, title: str, body: str) -> None:
    db.execute(text("DELETE FROM entry_fts WHERE rowid = :id"), {"id": entry_id})
    db.execute(
        text("INSERT INTO entry_fts(rowid, title, body) VALUES (:id, :t, :b)"),
        {"id": entry_id, "t": title, "b": body},
    )


def search_entries(db: Session, query: str, limit: int = 50) -> list[tuple[int, str]]:
    """Return (entry_id, snippet) pairs ranked by relevance."""
    # Quote each term so user input can't break FTS5 query syntax.
    terms = [t.replace('"', '""') for t in query.split() if t.strip()]
    if not terms:
        return []
    fts_query = " ".join(f'"{t}"*' for t in terms)
    rows = db.execute(
        text(
            "SELECT rowid, snippet(entry_fts, 1, '<mark>', '</mark>', '…', 16) "
            "FROM entry_fts WHERE entry_fts MATCH :q ORDER BY rank LIMIT :lim"
        ),
        {"q": fts_query, "lim": limit},
    ).all()
    return [(r[0], r[1]) for r in rows]


def session_dependency(factory: sessionmaker[Session]):
    def _get() -> Iterator[Session]:
        with factory() as db:
            yield db

    return _get

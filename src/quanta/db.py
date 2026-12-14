"""Database engine, declarative base and migrations (SQLite or PostgreSQL)."""

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


_last = datetime.min.replace(tzinfo=UTC)
_clock = threading.Lock()


def utcnow() -> datetime:
    """Never the same instant twice: the Windows clock can move in steps of some 15 ms, and what is done within one step would lose its
    order (or, in the trash, be taken for one thing). A clock that was set back is followed."""
    global _last
    with _clock:
        now = datetime.now(UTC)
        if timedelta(0) <= _last - now < timedelta(seconds=1):
            now = _last + timedelta(microseconds=1)
        _last = now
        return now


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC datetimes on every backend (SQLite drops tzinfo on its own)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None:
            if value.tzinfo is None:
                raise ValueError("naive datetime; use timezone-aware UTC")
            value = value.astimezone(UTC)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value


class Base(DeclarativeBase):
    type_annotation_map = {datetime: UTCDateTime}


def import_all_models() -> None:
    """Make sure every module's tables are registered on Base.metadata."""
    from .core import models as _core  # noqa: F401
    from .notebook import models as _notebook  # noqa: F401
    from .labs import models as _labs  # noqa: F401
    from .equipment import models as _equipment  # noqa: F401
    from .federation import models as _federation  # noqa: F401
    from .maintenance import models as _maintenance  # noqa: F401
    from .chat import models as _chat  # noqa: F401
    from .mail import models as _mail  # noqa: F401
    from .stickers import models as _stickers  # noqa: F401
    from .calsync import models as _calsync  # noqa: F401
    from .inventory import models as _inventory  # noqa: F401
    from .gases import models as _gases  # noqa: F401
    from .compute import models as _compute  # noqa: F401
    from .seminars import models as _seminars  # noqa: F401
    from .data import models as _data  # noqa: F401
    from .research import models as _research  # noqa: F401
    from .team import models as _team  # noqa: F401
    from .budgets import models as _budgets  # noqa: F401
    from .hub import models as _hub  # noqa: F401
    from .instruments import models as _instruments  # noqa: F401


def make_engine(url: str) -> Engine:
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)

    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


def migrate(engine: Engine, revision: str = "head") -> None:
    """Bring the database schema up to date (alembic upgrade)."""
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    with engine.connect() as conn:
        sqlite = engine.dialect.name == "sqlite"
        if sqlite:
            # SQLite changes a table by rebuilding it (copy, DROP, rename). With foreign keys on, the DROP deletes or
            # clears every row that points to the table, so they must be off; the pragma only works outside a transaction.
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.commit()
        try:
            with conn.begin():
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, revision)
        finally:
            if sqlite:
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
                conn.commit()


def set_aside_legacy_sqlite(url: str) -> Path | None:
    """Quanta 0.1 created its SQLite schema without migrations; that schema is incompatible.

    If such a database is found, rename it (and its WAL files) to a timestamped backup so a
    fresh database can be created. Nothing is deleted. Returns the backup path, if any.
    """
    if not url.startswith("sqlite:///"):
        return None
    path = Path(url.removeprefix("sqlite:///"))
    if not path.is_file():
        return None
    import sqlite3

    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        versioned = "alembic_version" in tables and con.execute(
            "SELECT count(*) FROM alembic_version"
        ).fetchone()[0] > 0
    finally:
        con.close()
    if versioned or "projects" not in tables or "users" in tables:
        return None

    backup = path.with_name(f"{path.name}.v0.1-backup-{utcnow():%Y%m%d-%H%M%S}")
    path.rename(backup)
    for suffix in ("-wal", "-shm"):
        side = path.with_name(path.name + suffix)
        if side.exists():
            side.rename(backup.with_name(backup.name + suffix))
    return backup


def make_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)

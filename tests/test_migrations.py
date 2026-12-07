from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from quanta.db import Base, import_all_models, make_engine, migrate


def _include_name(name, type_, parent_names):
    return not (type_ == "table" and name and name.startswith("entry_fts"))


def test_models_and_migrations_are_in_sync(tmp_path):
    """Fails when a model changes without a new Alembic migration."""
    import_all_models()
    engine = make_engine(f"sqlite:///{tmp_path / 'm.sqlite3'}")
    migrate(engine)
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn, opts={"include_name": _include_name, "compare_type": True})
        diff = compare_metadata(ctx, Base.metadata)
    assert diff == [], f"run `alembic revision --autogenerate`: {diff}"

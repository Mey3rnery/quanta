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


def test_upgrade_with_data_keeps_everything(tmp_path):
    """SQLite rebuilds tables when migrating: rows that point to them must survive, and projects become pages."""
    from sqlalchemy import text

    from quanta.notebook.integrity import verify_chain
    from quanta.notebook.models import Entry
    from sqlalchemy.orm import Session

    import_all_models()
    engine = make_engine(f"sqlite:///{tmp_path / 'm.sqlite3'}")
    migrate(engine, "f2c8a6e1b9d3")
    day = "'2026-01-01 00:00:00.000000'"
    with engine.begin() as c:
        for sql in (
            f"users(id,username,full_name,email,password_hash,role,locale,active,created_at,remote_username,totp_secret,totp_enabled,recovery_codes) values (1,'ana','','','x','admin','pt-BR',1,{day},'','',0,'[]')",
            f"projects(id,name,description,kind,created_by_id,created_at) values (7,'Hall','transporte','mixed',1,{day})",
            f"entries(id,project_id,created_by_id,created_at,updated_at) values (3,7,1,{day},{day})",
            f"revisions(entry_id,number,title,body,blocks,author,author_id,created_at,prev_hash,hash) values (3,1,'Medida','x','','ana',1,{day},'','')",
            f"entry_comments(entry_id,user_id,revision_number,body,deleted,created_at) values (3,1,1,'oi',0,{day})",
            f"labs(id,name,code,description,location,email,created_at) values (1,'L','L','','','',{day})",
            f"inventory_orders(lab_id,project_id,name,created_at) values (1,7,'acetona',{day})",
        ):
            c.execute(text("insert into " + sql))
    migrate(engine)
    with Session(engine) as db:
        assert db.execute(text("select count(*) from entry_comments")).scalar() == 1
        assert db.execute(text("select project_id from inventory_orders")).scalar() == 7
        assert db.execute(text("pragma foreign_key_check")).all() == []
        assert db.execute(text("pragma foreign_keys")).scalar() == 1
        page = db.execute(text("select page_id from projects where id = 7")).scalar()
        top, entry = db.get(Entry, page), db.get(Entry, 3)
        assert (top.head.title, top.head.body, top.scope, top.server_role) == ("Hall", "transporte", "server", "view")
        assert verify_chain(top.revisions) == []
        assert entry.parent_id == page and entry.scope == "inherit"

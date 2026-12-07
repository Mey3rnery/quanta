"""Alembic environment.

The app runs migrations programmatically (quanta.db.migrate) and passes a live
connection in `config.attributes["connection"]`. For autogenerating new migrations
during development:

    QUANTA_DATABASE_URL=sqlite:///./dev.sqlite3 uv run alembic -c alembic.ini revision --autogenerate -m "..."
"""

import os

from alembic import context
from sqlalchemy import create_engine

from quanta.db import Base, import_all_models

import_all_models()
target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",  # SQLite ALTER TABLE support
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    _run(connection)
else:
    url = os.environ.get("QUANTA_DATABASE_URL", "sqlite:///./dev.sqlite3")
    with create_engine(url).connect() as conn:
        _run(conn)
        conn.commit()

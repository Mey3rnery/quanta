import sqlite3

import pytest
from fastapi.testclient import TestClient

from quanta.app import create_app
from quanta.config import load_settings


@pytest.mark.parametrize("with_empty_alembic_table", [False, True])
def test_v01_database_is_backed_up_not_crashing(tmp_path, with_empty_alembic_table):
    """Quanta 0.1 created tables without migrations; starting 0.2 on it used to crash."""
    db = tmp_path / "quanta.sqlite3"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, name TEXT, kind TEXT)")
    con.execute("CREATE TABLE tags (id INTEGER PRIMARY KEY, name TEXT)")
    con.execute("INSERT INTO projects VALUES (1, 'old', 'experimental')")
    if with_empty_alembic_table:
        con.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
    con.commit()
    con.close()

    app = create_app(load_settings(tmp_path))
    with TestClient(app) as c:
        assert c.get("/api/auth/status").json() == {"needs_setup": True}

    backups = list(tmp_path.glob("quanta.sqlite3.v0.1-backup-*"))
    assert len(backups) == 1
    old = sqlite3.connect(backups[0])
    assert old.execute("SELECT name FROM projects").fetchall() == [("old",)]  # data preserved


def test_current_database_is_left_alone(tmp_path):
    create_app(load_settings(tmp_path))
    create_app(load_settings(tmp_path))  # second start: already migrated
    assert not list(tmp_path.glob("*backup*"))

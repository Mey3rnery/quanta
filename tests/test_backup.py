"""Backups: made from the interface (admin), checked, and restored into an empty data folder."""

import io
import zipfile
from dataclasses import replace

from conftest import PASSWORD
from fastapi.testclient import TestClient

from quanta.app import create_app
from quanta.config import load_settings
from quanta.core import backup


def test_backup_and_restore(app, admin, member, tmp_path):
    p = admin.post("/api/projects", json={"name": "Hall", "kind": "experimental"}).json()
    e = admin.post("/api/entries", json={"project_id": p["id"], "title": "Antes do backup", "body": "x"}).json()
    att = admin.post(f"/api/entries/{e['id']}/attachments", files={"file": ("dados.txt", b"1 2 3\n")}).json()
    admin.post(f"/api/entries/{e['id']}/sign", json={"password": PASSWORD})

    assert member.get("/api/admin/backups").status_code == 403
    made = admin.post("/api/admin/backups").json()
    listed = admin.get("/api/admin/backups").json()
    assert listed["sqlite"] is True and [b["name"] for b in listed["backups"]] == [made["name"]]
    raw = admin.get(f"/api/admin/backups/{made['name']}").content
    names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
    assert {"manifest.json", "quanta.sqlite3"} <= set(names)  # + secret.key once something was encrypted
    assert any(n.startswith("attachments/") for n in names)
    assert admin.get("/api/admin/backups/../quanta.sqlite3").status_code == 404

    # restore into a brand-new folder and use it
    zip_path = tmp_path / "copia.zip"
    zip_path.write_bytes(raw)
    other = load_settings(tmp_path / "restaurado")
    backup.restore(other, zip_path)
    with TestClient(create_app(other)) as c:
        assert c.post("/api/auth/login", json={"username": "ana", "password": PASSWORD}).status_code == 200
        assert [x["title"] for x in c.get("/api/entries").json()] == ["Antes do backup"]
        assert c.get(f"/api/attachments/{att['id']}").content == b"1 2 3\n"
        assert c.get(f"/api/entries/{e['id']}/verify").json()["ok"] is True

    assert admin.delete(f"/api/admin/backups/{made['name']}").status_code == 204
    assert admin.get("/api/admin/backups").json()["backups"] == []


def test_corrupted_backup_is_refused(app, admin, tmp_path):
    made = admin.post("/api/admin/backups").json()
    raw = admin.get(f"/api/admin/backups/{made['name']}").content
    src = zipfile.ZipFile(io.BytesIO(raw))
    bad = tmp_path / "ruim.zip"
    with zipfile.ZipFile(bad, "w") as z:
        for n in src.namelist():
            z.writestr(n, src.read(n) + (b"!" if n == "quanta.sqlite3" else b""))
    try:
        backup.check(bad)
        raise AssertionError("should refuse")
    except backup.BackupError as err:
        assert "corrompido" in str(err)


def test_postgres_has_no_ui_backup(app):
    s = replace(app.state.settings, database_url="postgresql://x/y")
    try:
        backup.make_backup(s)
        raise AssertionError("should refuse")
    except backup.BackupError as err:
        assert "pg_dump" in str(err)

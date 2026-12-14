"""The lab's hub: who gets in with a code, and who is left out."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from conftest import PASSWORD
from quanta.app import create_app
from quanta.config import load_settings
from quanta.db import make_engine, migrate
from quanta.hub.service import proof, tidy

HUB, PC, PHONE = "a" * 64, "b" * 64, "c" * 64
KEY = {"X-Quanta-App": "segredo"}


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANTA_APP_KEY", "segredo")
    return create_app(load_settings(tmp_path))


@pytest.fixture
def hub(app, admin):
    """The app's side: `hub()` tells the server how things are and hears what to do."""
    def say(**kw):
        return admin.post("/api/hub/app/sync", json={"id": HUB, **kw}, headers=KEY).json()
    say()
    assert admin.put("/api/hub", json={"on": True, "name": "Laboratório X"}).status_code == 200
    return say


def enter(app, admin, code, key=PC, name="Notebook"):
    r = admin.post("/api/hub/app/pair", json={"device": key, "hub": HUB, "proof": proof(code, "device", key, HUB), "name": name}, headers=KEY)
    return r.json(), TestClient(app)


def test_codes_are_forgiving():
    assert tidy("abcd-efgh") == tidy("ABCD EFGH") and tidy("oil") == "011"


def test_my_other_computer(app, admin, hub):
    assert hub()["devices"] == []
    made = admin.post("/api/hub/codes", json={"kind": "me"}).json()
    assert made["link"] == f"quanta:{HUB}:{made['code']}:rede"  # only on its own network
    said, new = enter(app, admin, made["code"])
    assert said["proof"] == proof(made["code"], "hub", HUB, PC) and said["name"] == "Laboratório X"
    assert hub()["devices"] == [PC]
    assert new.get("/api/auth/me").status_code == 401
    assert new.get("/api/hub/join", params={"ticket": said["ticket"]}).json()["kind"] == "me"
    assert new.post("/api/hub/join", json={"ticket": said["ticket"]}).json()["username"] == admin.get("/api/auth/me").json()["username"]
    assert new.get("/api/auth/me").status_code == 200
    # neither the code nor the ticket works twice
    assert TestClient(app).post("/api/hub/join", json={"ticket": said["ticket"]}).status_code == 410
    assert "detail" in enter(app, admin, made["code"], PHONE)[0]
    hub(connected=[PC])
    d = admin.get("/api/hub").json()["devices"][0]
    assert d["connected"] and d["last_seen"] and d["name"] == "Notebook"
    assert admin.delete(f"/api/hub/devices/{d['id']}").status_code == 204 and hub()["devices"] == []


def test_somebody_new(app, admin, member, hub):
    lab = admin.post("/api/labs", json={"name": "Lab X", "code": "X"}).json()["id"]
    assert member.post("/api/hub/codes", json={"kind": "person", "lab_id": lab}).status_code == 403
    assert member.post("/api/hub/codes", json={"kind": "person"}).status_code == 403
    code = admin.post("/api/hub/codes", json={"kind": "person", "lab_id": lab}).json()["code"]
    said, new = enter(app, admin, code, PHONE, "Celular")
    assert hub()["devices"] == [PHONE]  # can open the page that creates the account
    assert new.post("/api/hub/join", json={"ticket": said["ticket"]}).status_code == 422
    person = {"username": "beatriz", "password": PASSWORD, "full_name": "Beatriz", "role": "admin"}
    out = new.post("/api/hub/join", json={"ticket": said["ticket"], "person": person}).json()
    assert out.get("role") == "member", out  # an invitation never makes an administrator
    assert [x["id"] for x in new.get("/api/labs").json()] == [lab]
    assert [d["name"] for d in new.get("/api/hub").json()["devices"]] == ["Celular"]
    assert new.put("/api/hub", json={"on": False}).status_code == 403
    # an account turned off takes its devices along
    admin.patch(f"/api/users/{out['id']}", json={"active": False})
    assert hub()["devices"] == []


def test_the_apps_door_is_only_for_the_app(admin, hub):
    assert admin.post("/api/hub/app/sync", json={}).status_code == 404
    assert admin.post("/api/hub/app/sync", json={}, headers={"X-Quanta-App": "outro"}).status_code == 404
    assert admin.post("/api/hub/app/pair", json={"device": PC, "hub": HUB, "proof": "0" * 64}, headers=KEY).status_code == 403
    admin.put("/api/hub", json={"on": False})
    assert admin.post("/api/hub/codes", json={"kind": "me"}).status_code == 409
    assert hub()["on"] is False


def test_only_a_server(tmp_path, monkeypatch):
    """Without the app there is nobody to make the connections."""
    monkeypatch.delenv("QUANTA_APP_KEY", raising=False)
    with TestClient(create_app(load_settings(tmp_path))) as c:
        c.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        assert c.get("/api/hub").json()["app"] is False
        assert c.put("/api/hub", json={"on": True}).status_code == 409
        assert c.post("/api/hub/app/sync", json={}, headers={"X-Quanta-App": ""}).status_code == 404


def test_same_proof_as_the_app():
    """desktop/link/proof.txt is checked by the Rust side too."""
    from pathlib import Path

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    a, b = (Ed25519PrivateKey.from_private_bytes(bytes([n]) * 32).public_key().public_bytes_raw().hex() for n in (1, 2))
    assert proof("abcd-efgh", "device", a, b) == (Path(__file__).parent.parent / "desktop/link/proof.txt").read_text().strip()


def test_database_is_kept_before_an_update(tmp_path):
    settings = load_settings(tmp_path)
    engine = make_engine(settings.database_url)
    migrate(engine, "f8c0e2a4b6d7")
    engine.dispose()
    create_app(settings)
    kept = tmp_path / "backups" / "antes-de-atualizar-f8c0e2a4b6d7.sqlite3"
    db = sqlite3.connect(kept)
    version = db.execute("select version_num from alembic_version").fetchone()
    db.close()  # left open, its -wal and -shm files would count below
    assert version == ("f8c0e2a4b6d7",)
    create_app(settings)
    assert len(list((tmp_path / "backups").iterdir())) == 1

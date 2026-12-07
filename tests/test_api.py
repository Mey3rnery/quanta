import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from quanta.app import create_app
from quanta.config import load_settings


@pytest.fixture
def client(tmp_path):
    app = create_app(load_settings(tmp_path))
    with TestClient(app) as c:
        c.app_ref = app
        yield c


@pytest.fixture
def project(client):
    r = client.post("/api/projects", json={"name": "Efeito Hall", "kind": "experimental"})
    assert r.status_code == 201
    return r.json()


def make_entry(client, project, **kw):
    data = {"project_id": project["id"], "title": "Medida 1", "body": "B = $0.5$ T", **kw}
    r = client.post("/api/entries", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def test_project_crud_and_duplicate(client, project):
    assert client.post("/api/projects", json={"name": "Efeito Hall"}).status_code == 409
    projects = client.get("/api/projects").json()
    assert [p["name"] for p in projects] == ["Efeito Hall"]
    assert projects[0]["kind"] == "experimental"


def test_entry_renders_math(client, project):
    e = make_entry(client, project, body="Energia: $E = mc^2$\n\n$$\\nabla \\cdot E = \\rho$$")
    assert 'class="math inline"' in e["html"]
    assert 'class="math block"' in e["html"]
    assert e["revision"] == 1
    # $$…$$ right under a text line (no blank line) must still be display math
    e2 = make_entry(client, project, body="Temos\n$$n = \\frac{IB}{qtV_H}$$")
    assert 'class="math display"' in e2["html"]


def test_edit_appends_revision_and_chain_verifies(client, project):
    e = make_entry(client, project, tags=["Hall", " calibração "])
    assert e["tags"] == ["calibração", "hall"]
    r = client.put(f"/api/entries/{e['id']}", json={"title": "Medida 1 (corrigida)", "body": "B = 0.51 T"})
    assert r.json()["revision"] == 2
    revs = client.get(f"/api/entries/{e['id']}/revisions").json()
    assert [r["number"] for r in revs] == [1, 2]
    assert revs[1]["prev_hash"] == revs[0]["hash"]
    old = client.get(f"/api/entries/{e['id']}/revisions/1").json()
    assert old["body"] == "B = $0.5$ T"
    v = client.get(f"/api/entries/{e['id']}/verify").json()
    assert v == {"entry_id": e["id"], "ok": True, "revisions": 2, "problems": []}


def test_unchanged_content_does_not_create_revision(client, project):
    e = make_entry(client, project)
    r = client.put(f"/api/entries/{e['id']}", json={"title": e["title"], "body": e["body"], "tags": ["x"]})
    assert r.json()["revision"] == 1
    assert r.json()["tags"] == ["x"]


def test_tampering_is_detected(client, project):
    e = make_entry(client, project)
    client.put(f"/api/entries/{e['id']}", json={"title": "v2", "body": "novo"})
    with client.app_ref.state.sessionmaker() as db:
        db.execute(text("UPDATE revisions SET body = 'forjado' WHERE number = 1"))
        db.commit()
    v = client.get(f"/api/entries/{e['id']}/verify").json()
    assert not v["ok"]
    assert any("revision 1" in p for p in v["problems"])


def test_search_and_filters(client, project):
    other = client.post("/api/projects", json={"name": "DFT grafeno", "kind": "computational"}).json()
    make_entry(client, project, title="Tensão Hall", body="medida com o lock-in", tags=["hall"])
    make_entry(client, other, title="Relaxação", body="pw.x com ecutwfc 60 Ry", tags=["qe"])
    hits = client.get("/api/entries", params={"q": "ecutwfc"}).json()
    assert [h["title"] for h in hits] == ["Relaxação"]
    assert "<mark>" in hits[0]["snippet"]
    # accent-insensitive
    assert len(client.get("/api/entries", params={"q": "tensao"}).json()) == 1
    # weird input doesn't crash FTS
    assert client.get("/api/entries", params={"q": 'a" OR (b'}).status_code == 200
    assert len(client.get("/api/entries", params={"project_id": other["id"]}).json()) == 1
    assert len(client.get("/api/entries", params={"tag": "HALL"}).json()) == 1
    assert client.get("/api/tags").json() == ["hall", "qe"]


def test_attachments_are_content_addressed(client, project):
    e = make_entry(client, project)
    data = b"t,V\n0,0.1\n1,0.2\n"
    a1 = client.post(f"/api/entries/{e['id']}/attachments",
                     files={"file": ("dados.csv", io.BytesIO(data), "text/csv")}).json()
    a2 = client.post(f"/api/entries/{e['id']}/attachments",
                     files={"file": ("copia.csv", io.BytesIO(data), "text/csv")}).json()
    assert a1["sha256"] == a2["sha256"] and a1["size"] == len(data)
    r = client.get(f"/api/attachments/{a1['id']}")
    assert r.content == data
    assert len(client.get(f"/api/entries/{e['id']}").json()["attachments"]) == 2
    assert client.get(f"/api/entries/{e['id']}/verify").json()["ok"]


def test_missing_things_404(client, project):
    assert client.get("/api/entries/999").status_code == 404
    assert client.post("/api/entries", json={"project_id": 999, "title": "x"}).status_code == 404

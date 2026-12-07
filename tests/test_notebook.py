import io

import pytest
from sqlalchemy import text


@pytest.fixture
def project(admin):
    r = admin.post("/api/projects", json={"name": "Efeito Hall", "kind": "experimental"})
    assert r.status_code == 201
    return r.json()


def make_entry(client, project, **kw):
    data = {"project_id": project["id"], "title": "Medida 1", "body": "B = $0.5$ T", **kw}
    r = client.post("/api/entries", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def test_project_crud_and_duplicate(admin, project):
    assert admin.post("/api/projects", json={"name": "Efeito Hall"}).status_code == 409
    projects = admin.get("/api/projects").json()
    assert [p["name"] for p in projects] == ["Efeito Hall"]
    assert projects[0]["kind"] == "experimental"


def test_entry_renders_math(admin, project):
    e = make_entry(admin, project, body="Energia: $E = mc^2$\n\n$$\\nabla \\cdot E = \\rho$$")
    assert 'class="math inline"' in e["html"]
    assert 'class="math block"' in e["html"]
    assert e["revision"] == 1 and e["author"] == "ana" and e["author_name"] == "Ana Admin"
    # $$…$$ right under a text line (no blank line) must still be display math
    e2 = make_entry(admin, project, body="Temos\n$$n = \\frac{IB}{qtV_H}$$")
    assert 'class="math display"' in e2["html"]


def test_raw_html_is_not_rendered(admin, project):
    e = make_entry(admin, project, body="<script>alert(1)</script>")
    assert "<script>" not in e["html"]


def test_edit_appends_revision_and_chain_verifies(admin, project):
    e = make_entry(admin, project, tags=["Hall", " calibração "])
    assert e["tags"] == ["calibração", "hall"]
    r = admin.put(f"/api/entries/{e['id']}", json={"title": "Medida 1 (corrigida)", "body": "B = 0.51 T"})
    assert r.json()["revision"] == 2
    revs = admin.get(f"/api/entries/{e['id']}/revisions").json()
    assert [r["number"] for r in revs] == [1, 2]
    assert revs[1]["prev_hash"] == revs[0]["hash"]
    old = admin.get(f"/api/entries/{e['id']}/revisions/1").json()
    assert old["body"] == "B = $0.5$ T"
    v = admin.get(f"/api/entries/{e['id']}/verify").json()
    assert v == {"entry_id": e["id"], "ok": True, "revisions": 2, "problems": []}


def test_unchanged_content_does_not_create_revision(admin, project):
    e = make_entry(admin, project)
    r = admin.put(f"/api/entries/{e['id']}", json={"title": e["title"], "body": e["body"], "tags": ["x"]})
    assert r.json()["revision"] == 1
    assert r.json()["tags"] == ["x"]


def test_tampering_is_detected(app, admin, project):
    e = make_entry(admin, project)
    admin.put(f"/api/entries/{e['id']}", json={"title": "v2", "body": "novo"})
    with app.state.sessionmaker() as db:
        db.execute(text("UPDATE revisions SET body = 'forjado' WHERE number = 1"))
        db.commit()
    v = admin.get(f"/api/entries/{e['id']}/verify").json()
    assert not v["ok"]
    assert any("revision 1" in p for p in v["problems"])


def test_permissions(admin, member, guest, project):
    e = make_entry(admin, project)
    # everyone logged in can read
    assert guest.get(f"/api/entries/{e['id']}").status_code == 200
    # guests can't write
    assert guest.post("/api/entries", json={"project_id": project["id"], "title": "x"}).status_code == 403
    # members write their own entries but can't edit others'
    mine = make_entry(member, project, title="do Bruno")
    assert member.put(f"/api/entries/{e['id']}", json={"title": "hack", "body": ""}).status_code == 403
    assert member.put(f"/api/entries/{mine['id']}", json={"title": "ok", "body": ""}).status_code == 200
    # admin may edit anyone's, and the revision records who did it
    admin.put(f"/api/entries/{mine['id']}", json={"title": "corrigido", "body": ""})
    revs = admin.get(f"/api/entries/{mine['id']}/revisions").json()
    assert [r["author"] for r in revs] == ["bruno", "bruno", "ana"]


def test_search_and_filters(admin, project):
    other = admin.post("/api/projects", json={"name": "DFT grafeno", "kind": "computational"}).json()
    make_entry(admin, project, title="Tensão Hall", body="medida com o lock-in <b>", tags=["hall"])
    make_entry(admin, other, title="Relaxação", body="pw.x com ecutwfc 60 Ry", tags=["qe"])
    hits = admin.get("/api/entries", params={"q": "ecutwfc"}).json()
    assert [h["title"] for h in hits] == ["Relaxação"]
    assert "<mark>" in hits[0]["snippet"]
    # snippets are HTML-escaped
    lock = admin.get("/api/entries", params={"q": "lock"}).json()
    assert "<b>" not in lock[0]["snippet"]
    # accent-insensitive
    assert len(admin.get("/api/entries", params={"q": "tensao"}).json()) == 1
    # weird input doesn't crash FTS
    assert admin.get("/api/entries", params={"q": 'a" OR (b'}).status_code == 200
    assert len(admin.get("/api/entries", params={"project_id": other["id"]}).json()) == 1
    assert len(admin.get("/api/entries", params={"tag": "HALL"}).json()) == 1
    assert admin.get("/api/tags").json() == ["hall", "qe"]


def test_attachments_are_content_addressed(admin, project):
    e = make_entry(admin, project)
    data = b"t,V\n0,0.1\n1,0.2\n"
    a1 = admin.post(f"/api/entries/{e['id']}/attachments",
                    files={"file": ("dados.csv", io.BytesIO(data), "text/csv")}).json()
    a2 = admin.post(f"/api/entries/{e['id']}/attachments",
                    files={"file": ("C:\\Users\\x\\copia.csv", io.BytesIO(data), "text/csv")}).json()
    assert a1["sha256"] == a2["sha256"] and a1["size"] == len(data)
    assert a2["filename"] == "copia.csv"
    assert admin.get(f"/api/attachments/{a1['id']}").content == data
    assert len(admin.get(f"/api/entries/{e['id']}").json()["attachments"]) == 2
    assert admin.get(f"/api/entries/{e['id']}/verify").json()["ok"]


def test_missing_things_404(admin, project):
    assert admin.get("/api/entries/999").status_code == 404
    assert admin.post("/api/entries", json={"project_id": 999, "title": "x"}).status_code == 404

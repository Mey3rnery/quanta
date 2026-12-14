import io

import pytest
from sqlalchemy import text


@pytest.fixture
def project(admin):
    r = admin.post("/api/projects", json={"name": "Efeito Hall", "scope": "server", "server_role": "view"})
    assert r.status_code == 201
    return r.json()


def make_entry(client, project, **kw):
    data = {"project_id": project["id"], "title": "Medida 1", "body": "B = $0.5$ T", **kw}
    r = client.post("/api/entries", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def test_projects(admin, project):
    # two people may use the same name: names are not a secret to bump into
    assert admin.post("/api/projects", json={"name": "Efeito Hall"}).status_code == 201
    assert [p["name"] for p in admin.get("/api/projects").json()] == ["Efeito Hall", "Efeito Hall"]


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
    # shared for reading only: members can't edit it nor put pages inside
    assert member.put(f"/api/entries/{e['id']}", json={"title": "hack", "body": ""}).status_code == 403
    assert member.post("/api/entries", json={"project_id": project["id"], "title": "x"}).status_code == 403
    # shared for editing: they can, and the revision records who did it
    admin.put(f"/api/entries/{project['page_id']}/access", json={"scope": "server", "server_role": "edit"})
    mine = make_entry(member, project, title="do Bruno")
    admin.put(f"/api/entries/{mine['id']}", json={"title": "corrigido", "body": ""})
    revs = admin.get(f"/api/entries/{mine['id']}/revisions").json()
    assert [r["author"] for r in revs] == ["bruno", "ana"]
    assert guest.put(f"/api/entries/{e['id']}", json={"title": "x"}).status_code == 403


def test_search_and_filters(admin, project):
    other = admin.post("/api/projects", json={"name": "DFT grafeno"}).json()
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


BLOCKS = '[{"type":"heading","props":{"level":2},"content":[{"type":"text","text":"Amostra"}]},' \
         '{"type":"table","content":{"type":"tableContent","rows":[{"cells":[["T (K)"],["R (Ω)"]]}]}}]'


def test_block_entry_is_hashed_and_tamper_evident(admin, project, app):
    e = make_entry(admin, project, body="## Amostra\n\n| T (K) | R (Ω) |", blocks=BLOCKS)
    assert e["blocks"] == BLOCKS and "<h2>Amostra</h2>" in e["html"]
    assert admin.get(f"/api/entries/{e['id']}/verify").json()["ok"]
    # same body, new blocks: still a new revision
    e2 = admin.put(f"/api/entries/{e['id']}", json={"title": "Medida 1", "body": e["body"], "blocks": "[]"}).json()
    assert e2["revision"] == 2 and admin.get(f"/api/entries/{e['id']}/revisions/1").json()["blocks"] == BLOCKS
    with app.state.sessionmaker() as db:
        db.execute(text("UPDATE revisions SET blocks = '[]' WHERE number = 1"))
        db.commit()
    v = admin.get(f"/api/entries/{e['id']}/verify").json()
    assert not v["ok"] and any("hash" in p for p in v["problems"])
    assert admin.post("/api/entries", json={"project_id": project["id"], "title": "x", "blocks": "{"}).status_code == 422


def test_markdown_entries_keep_their_old_hash(admin, project):
    from quanta.notebook.integrity import revision_hash
    from datetime import datetime, UTC
    kw = dict(entry_id=1, number=1, title="t", body="b", author="a", created_at=datetime(2026, 1, 1, tzinfo=UTC), prev_hash="0" * 64)
    assert revision_hash(**kw) == revision_hash(**kw, blocks="")
    assert revision_hash(**kw) != revision_hash(**kw, blocks="[]")


def test_entry_templates_personal_and_shared(admin, member, guest):
    t = member.post("/api/entry-templates", json={"name": "Medida de transporte", "icon": "🌡️", "blocks": BLOCKS,
                                                  "tags": ["Transporte"]}).json()
    assert t["mine"] and t["tags"] == ["transporte"] and not t["shared"]
    assert admin.get("/api/entry-templates").json() == []  # personal: only the author sees it
    assert guest.post("/api/entry-templates", json={"name": "x", "blocks": "[]"}).status_code == 403
    member.put(f"/api/entry-templates/{t['id']}", json={**{k: t[k] for k in ("name", "icon", "blocks", "tags")}, "shared": True})
    shared = admin.get("/api/entry-templates").json()
    assert [x["name"] for x in shared] == ["Medida de transporte"] and not shared[0]["mine"]
    assert admin.delete(f"/api/entry-templates/{t['id']}").status_code == 204  # admins can remove shared ones


def test_notebook_files(member, guest):
    r = member.post("/api/notebook-files", files={"file": ("foto amostra.png", b"\x89PNG fake", "image/png")}).json()
    assert r["url"].endswith("/foto%20amostra.png")
    got = guest.get(r["url"])
    assert got.status_code == 200 and got.content == b"\x89PNG fake" and got.headers["content-type"] == "image/png"
    assert guest.get(r["url"].replace(r["sha256"][:16], "0" * 16)).status_code == 404

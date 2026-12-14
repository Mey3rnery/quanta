"""Comments under entries and @mentions of people."""

from conftest import login_as

from quanta.notebook.comments import MENTION


def kinds(c):
    return [n["kind"] for n in c.get("/api/notifications").json()]


def test_mention_pattern():
    text = "@ana viu [@Filme #3](/inventory/3); mande para ze@ufx.br e @bruno.silva. Também @carla_2"
    assert [m.group(1) for m in MENTION.finditer(text)] == ["ana", "bruno.silva.", "carla_2"]


def test_comments_and_mentions(app, admin):
    aluno = login_as(app, admin, "aluno", "member")
    chefe = login_as(app, admin, "chefe", "member")
    tec = login_as(app, admin, "tec", "member")
    guest = login_as(app, admin, "visita", "guest")
    p = admin.post("/api/projects", json={"name": "P", "scope": "server", "server_role": "edit"}).json()
    e = aluno.post("/api/entries", json={"project_id": p["id"], "title": "Síntese 7", "body": "feito com @tec"}).json()
    assert kinds(tec) == ["entry.mentioned"]
    # saving again with the same mention does not warn again; a new one does
    aluno.put(f"/api/entries/{e['id']}", json={"title": "Síntese 7", "body": "feito com @tec, revisado", "tags": []})
    aluno.put(f"/api/entries/{e['id']}", json={"title": "Síntese 7", "body": "feito com @tec e @chefe", "tags": []})
    assert kinds(tec) == ["entry.mentioned"] and kinds(chefe) == ["entry.mentioned"]

    c = chefe.post(f"/api/entries/{e['id']}/comments", json={"body": "Faltou a massa. @tec, confere?"}).json()
    assert c["revision"] == 3 and c["mine"] is True
    assert kinds(tec).count("entry.mentioned") == 2
    assert "entry.commented" in kinds(aluno)
    assert guest.post(f"/api/entries/{e['id']}/comments", json={"body": "oi"}).status_code == 403
    assert len(guest.get(f"/api/entries/{e['id']}/comments").json()) == 1

    assert aluno.delete(f"/api/comments/{c['id']}").status_code == 403
    assert chefe.delete(f"/api/comments/{c['id']}").status_code == 204
    gone = aluno.get(f"/api/entries/{e['id']}/comments").json()[0]
    assert gone["deleted"] is True and gone["body"] == ""
    # comments never touch the signed record
    assert aluno.get(f"/api/entries/{e['id']}/verify").json()["ok"] is True

    people = aluno.get("/api/refs/search", params={"q": "che"}).json()
    assert {"kind": "user", "label": "chefe", "sub": "@chefe", "username": "chefe"}.items() <= next(x for x in people if x["kind"] == "user").items()

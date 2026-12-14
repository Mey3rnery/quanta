from conftest import login_as


def page(c, title, parent=None, **kw):
    r = c.post("/api/entries", json={"title": title, "body": title, "parent_id": parent, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_pages_go_to_somebody_else(app, admin):
    ana, bia, caio = (login_as(app, admin, n, "member") for n in ("aline", "bia", "caio"))
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    top = page(ana, "Filmes de ZnO")
    sub = page(ana, "Medida 1", top["id"])
    other = page(ana, "Só minha")
    listed = ana.get("/api/notebook/handover").json()
    assert {p["title"]: p["inside"] for p in listed} == {"Filmes de ZnO": 1, "Só minha": 0}
    # nobody gives what isn't theirs, the admin included, nor to somebody who can't have it
    for c in (bia, admin):
        assert c.post("/api/notebook/handover", json={"ids": [top["id"]], "to_id": ids["caio"]}).status_code == 404
    assert ana.post("/api/notebook/handover", json={"ids": [top["id"]], "to_id": ids["aline"]}).status_code == 422
    before = ana.get(f"/api/entries/{sub['id']}").json()
    r = ana.post("/api/notebook/handover", json={"ids": [top["id"]], "to_id": ids["bia"], "keep": True})
    assert r.status_code == 200 and r.json() == {"moved": 2}
    for p in (top, sub):
        assert bia.get(f"/api/entries/{p['id']}").status_code == 200
        assert ana.get(f"/api/entries/{p['id']}").status_code == 200  # still reads
        assert caio.get(f"/api/entries/{p['id']}").status_code == 404
    assert bia.get(f"/api/entries/{other['id']}").status_code == 404
    after = bia.get(f"/api/entries/{sub['id']}").json()
    assert after["author_name"] == before["author_name"] == "aline" and after["author"] == "bia"  # who wrote stays; whose it is changes
    assert bia.get(f"/api/entries/{sub['id']}/verify").json() == ana.get(f"/api/entries/{sub['id']}/verify").json()
    assert [p["title"] for p in ana.get("/api/notebook/handover").json()] == ["Só minha"]
    assert bia.post("/api/notebook/handover", json={"ids": [top["id"]], "to_id": ids["caio"], "keep": False}).status_code == 200
    assert bia.get(f"/api/entries/{top['id']}").status_code == 404

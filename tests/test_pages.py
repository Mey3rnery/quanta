"""Pages inside pages: privacy and sharing, moving, drafts, favorites, recents, trash, icon and cover."""

import io

import pytest
from conftest import PASSWORD, login_as


def ok(r, code=None):
    assert r.status_code < 300 and (code is None or r.status_code == code), r.text
    return r.json() if r.content else None


@pytest.fixture
def two(app, admin):
    """Two ordinary people, and the server's admin."""
    class W:
        ana, bia, boss = login_as(app, admin, "aline", "member"), login_as(app, admin, "bia", "member"), admin
        ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}

        @staticmethod
        def page(c, title, parent=None, body="hélio", **kw):
            return ok(c.post("/api/entries", json={"title": title, "parent_id": parent, "body": body, **kw}))["id"]

        def share(self, c, eid, scope="private", server_role="view", inherit=False, **people):
            return c.put(f"/api/entries/{eid}/access", json={
                "scope": "inherit" if inherit else scope, "server_role": server_role,
                "people": [{"user_id": self.ids[n], "role": r} for n, r in people.items()]})

        @staticmethod
        def tree(c):
            t = ok(c.get("/api/notebook/tree"))
            return {**t, "pages": {p["id"]: p for p in t["pages"]}}

        @staticmethod
        def move(c, eid, parent=None, **kw):
            return c.post("/api/notebook/move", json={"id": eid, "parent_id": parent, **kw})
    return W()


def test_a_private_page_is_invisible_everywhere(app, two):
    """Every door to a page is tried, by another member and by the server's admin."""
    w = two
    sample = ok(w.boss.post("/api/labs", json={"name": "L", "code": "L"}))["id"]
    item = ok(w.boss.post("/api/inventory/items", json={"lab_id": sample, "kind": "sample", "name": "Filme", "quantity": 1, "unit": "un"}))["id"]
    target = w.page(w.ana, "outra")
    p = ok(w.ana.post("/api/projects", json={"name": "Segredo projeto"}))
    e = w.page(w.ana, "Segredo hélio", p["page_id"], f"nióbio @bia @ana [@f](/inventory/{item}) [@o](/notebook/entries/{target})", tags=["sigilo"])
    att = ok(w.ana.post(f"/api/entries/{e}/attachments", files={"file": ("a.png", io.BytesIO(b"png"), "image/png")}))["id"]
    ok(w.ana.post(f"/api/entries/{e}/comments", json={"body": "oi @bia"}))
    ok(w.ana.post(f"/api/entries/{e}/sign", json={"password": PASSWORD}))
    ds = ok(w.ana.post("/api/data", params={"entry_id": e}, files=[("files", ("a.csv", b"x,y\n1,2\n2,3\n"))]))[0]
    for c in (w.bia, w.boss):
        for url in ("", "/revisions", "/revisions/1", "/compare/1/1", "/verify", "/comments", "/signatures", "/access"):
            assert c.get(f"/api/entries/{e}{url}").status_code == 404, url
        for ext in ("md", "tex", "zip", "pdf"):
            assert c.get(f"/api/export/entries/{e}.{ext}").status_code == 404
        for ext in ("tex", "eln", "pdf"):
            assert c.get(f"/api/export/pages/{e}.{ext}").status_code == 404
            assert c.get(f"/api/export/projects/{p['id']}.{ext}").status_code == 404
        assert c.get(f"/api/attachments/{att}").status_code == 404
        # listings and searches
        assert ok(c.get("/api/entries")) == [] and ok(c.get("/api/entries?q=nióbio")) == []
        assert ok(c.get(f"/api/entries?project_id={p['id']}")) == [] and ok(c.get("/api/entries?tag=sigilo")) == []
        assert ok(c.get("/api/tags")) == [] and ok(c.get("/api/projects")) == []
        assert w.tree(c)["pages"] == {}
        assert not [x for x in ok(c.get("/api/refs/search?q=Segredo")) if x["kind"] == "entry"]
        assert ok(c.get(f"/api/refs/item/{item}"))["entries"] == []
        assert ok(c.get(f"/api/inventory/items/{item}/tree"))["nodes"][0]["pages"] == []
        # projects, tasks and reviews
        assert ok(c.get("/api/research/projects")) == []
        for url in (f"projects/{p['id']}", f"projects/{p['id']}/plan", f"pages/{e}/tasks", f"pages/{e}/reviews"):
            assert c.get(f"/api/research/{url}").status_code == 404, url
        assert c.post("/api/research/tasks", json={"title": "x", "pages": [e]}).status_code == 404
        assert c.post(f"/api/research/pages/{e}/review", json={"reviewer_id": w.ids["bia"]}).status_code == 404
        # writing
        assert c.put(f"/api/entries/{e}", json={"title": "x"}).status_code == 404
        assert c.put(f"/api/entries/{e}/draft", json={"title": "x", "base_revision": 1}).status_code == 404
        assert c.post(f"/api/entries/{e}/trash").status_code == 404
        assert c.post(f"/api/entries/{e}/seen").status_code == 404
        assert c.post(f"/api/entries/{e}/comments", json={"body": "x"}).status_code == 404
        assert c.post("/api/entries", json={"parent_id": e, "title": "x"}).status_code == 404
        assert w.move(c, e).status_code == 404 and w.share(c, e, "server").status_code == 404
        # linking my own data to it must not reveal its title either
        mine = ok(c.post("/api/data", files=[("files", ("b.csv", b"x,y\n1,2\n2,3\n"))]))[0]["id"]
        assert c.patch(f"/api/data/{mine}", json={"entry_id": e}).status_code == 422
    # mentioning somebody who can't open the page does not send them its title
    assert "entry.mentioned" not in [n["kind"] for n in ok(w.bia.get("/api/notifications"))]
    # the author sees it all
    assert ok(w.ana.get(f"/api/entries/{e}"))["level"] == "full"
    assert [x["id"] for x in ok(w.ana.get(f"/api/refs/item/{item}"))["entries"]] == [e]
    assert ok(w.ana.get(f"/api/data/{ds['id']}"))["links"]["entry"]["label"] == "Segredo hélio"


def test_exporting_does_not_leak_someone_elses_image(two):
    w = two
    e = w.page(w.ana, "a")
    png = b"\x89PNG\r\n\x1a\n"
    att = ok(w.ana.post(f"/api/entries/{e}/attachments", files={"file": ("a.png", io.BytesIO(png), "image/png")}))["id"]
    b = w.page(w.bia, "b", body=f"![x](/api/attachments/{att})")
    assert f"att{att}" not in w.bia.get(f"/api/export/entries/{b}.tex").text


def test_sharing_with_people(two):
    w = two
    top = w.page(w.ana, "Tese")
    sub = w.page(w.ana, "Capítulo 1", top)
    ok(w.share(w.ana, top, bia="view"), 204)
    assert "entry.shared" in [n["kind"] for n in ok(w.bia.get("/api/notifications"))]
    t = w.tree(w.bia)["pages"]
    assert set(t) == {top, sub} and t[sub]["parent_id"] == top and t[top]["section"] == "shared" and t[sub]["level"] == "view"
    assert w.tree(w.ana)["pages"][top]["section"] == "shared"
    assert w.bia.get(f"/api/entries/{sub}").status_code == 200 and w.boss.get(f"/api/entries/{sub}").status_code == 404
    assert w.bia.put(f"/api/entries/{sub}", json={"title": "x"}).status_code == 403
    assert w.share(w.bia, sub, "server").status_code == 403
    ok(w.share(w.ana, top, bia="edit"))
    assert ok(w.bia.put(f"/api/entries/{sub}", json={"title": "revisto", "body": "x"}))["revision"] == 2
    assert w.bia.post(f"/api/entries/{top}/trash").status_code == 403  # editing is not owning
    # a page inside can be closed again, or opened alone
    ok(w.share(w.ana, sub))
    assert w.bia.get(f"/api/entries/{sub}").status_code == 404 and w.bia.get(f"/api/entries/{top}").status_code == 200
    ok(w.share(w.ana, top))
    ok(w.share(w.ana, sub, bia="view"))
    t = w.tree(w.bia)["pages"]
    assert set(t) == {sub} and t[sub]["parent_id"] is None  # doesn't even say there is a page above
    assert ok(w.bia.get(f"/api/entries/{sub}"))["parent_id"] is None
    ok(w.share(w.ana, sub, inherit=True))
    assert w.tree(w.bia)["pages"] == {}
    assert w.share(w.ana, top, inherit=True).status_code == 422


def test_sharing_with_everyone(two, guest):
    w = two
    e = w.page(w.ana, "POP", scope="server")
    assert w.tree(w.bia)["pages"][e]["section"] == "server" and w.tree(guest)["pages"][e]["level"] == "view"
    assert w.bia.put(f"/api/entries/{e}", json={"title": "x"}).status_code == 403
    ok(w.share(w.ana, e, "server", "edit"))
    ok(w.bia.put(f"/api/entries/{e}", json={"title": "x"}))
    assert guest.put(f"/api/entries/{e}", json={"title": "x"}).status_code == 403  # guests only read
    ok(w.share(w.ana, e))
    assert w.bia.get(f"/api/entries/{e}").status_code == 404


def test_a_witness_can_read_the_page_they_are_asked_about(two):
    w = two
    top = w.page(w.ana, "Tese")
    e = w.page(w.ana, "Medida", top)
    ok(w.ana.post(f"/api/entries/{e}/sign", json={"password": PASSWORD}))
    s = ok(w.ana.post(f"/api/entries/{e}/witnesses", json={"user_id": w.ids["bia"]}))
    assert ok(w.bia.get(f"/api/entries/{e}"))["level"] == "view" and w.bia.get(f"/api/entries/{top}").status_code == 404
    ok(w.bia.post(f"/api/signatures/{s['id']}/decline", json={}))
    assert w.bia.get(f"/api/entries/{e}").status_code == 404


def test_moving_and_order(two):
    w = two
    a, b, c = (w.page(w.ana, x) for x in "abc")

    def order(parent=None):
        return [i for i, p in w.tree(w.ana)["pages"].items() if p["parent_id"] == parent]
    assert order() == [a, b, c]
    ok(w.move(w.ana, c, after_id=a))
    assert order() == [a, c, b]
    ok(w.move(w.ana, b))
    assert order() == [b, a, c]
    ok(w.move(w.ana, b, a))
    ok(w.move(w.ana, c, a, last=True))
    assert order() == [a] and order(a) == [b, c]
    assert w.move(w.ana, a, c).status_code == 422 and w.move(w.ana, a, a).status_code == 422
    assert ok(w.ana.get(f"/api/entries/{b}"))["revision"] == 1 and ok(w.ana.get(f"/api/entries/{b}/verify"))["ok"]


def test_moving_changes_who_sees_it(two):
    w = two
    pub, e = w.page(w.ana, "Laboratório", scope="server"), w.page(w.ana, "minha")
    ok(w.move(w.ana, e, pub))
    assert w.bia.get(f"/api/entries/{e}").status_code == 200  # follows the page it is in
    ok(w.move(w.ana, e))
    assert w.bia.get(f"/api/entries/{e}").status_code == 404  # out of it, private again
    ok(w.move(w.ana, e, section="server"))
    assert w.bia.get(f"/api/entries/{e}").status_code == 200
    ok(w.move(w.ana, e, section="private"))
    assert w.bia.get(f"/api/entries/{e}").status_code == 404
    assert w.move(w.bia, pub, section="private").status_code == 403
    assert w.move(w.bia, w.page(w.bia, "da bia"), pub).status_code == 403  # can't write there


def test_drafts_are_private_and_become_one_revision(two):
    w = two
    e = w.page(w.ana, "Medida", scope="server")
    for n in range(5):
        ok(w.ana.put(f"/api/entries/{e}/draft", json={"title": "Medida", "body": f"texto {n}", "base_revision": 1}), 204)
    assert ok(w.ana.get(f"/api/entries/{e}"))["draft"]["body"] == "texto 4"
    got = ok(w.bia.get(f"/api/entries/{e}"))
    assert got["draft"] is None and got["body"] == "hélio"
    ok(w.ana.post(f"/api/entries/{e}/draft/commit"), 204)
    got = ok(w.ana.get(f"/api/entries/{e}"))
    assert (got["revision"], got["body"], got["draft"]) == (2, "texto 4", None)
    ok(w.ana.post(f"/api/entries/{e}/draft/commit"), 204)  # nothing left to do
    assert ok(w.ana.get(f"/api/entries/{e}/verify"))["ok"]


def test_two_people_writing_never_overwrite_each_other(two):
    w = two
    e = w.page(w.ana, "Medida", scope="server")
    ok(w.share(w.ana, e, "server", "edit"))
    ok(w.ana.put(f"/api/entries/{e}/draft", json={"title": "Medida", "body": "da aline", "base_revision": 1}))
    ok(w.bia.put(f"/api/entries/{e}", json={"title": "Medida", "body": "da bia", "base_revision": 1}))
    assert w.ana.post(f"/api/entries/{e}/draft/commit").status_code == 409
    assert w.ana.put(f"/api/entries/{e}", json={"title": "Medida", "body": "x", "base_revision": 1}).status_code == 409
    assert ok(w.ana.get(f"/api/entries/{e}"))["draft"]["body"] == "da aline"  # still there to decide
    ok(w.ana.delete(f"/api/entries/{e}/draft"))
    assert ok(w.ana.get(f"/api/entries/{e}"))["body"] == "da bia"


def test_trash_takes_the_pages_inside_and_gives_them_back(two):
    w = two
    top = w.page(w.ana, "a")
    mid = w.page(w.ana, "b", top)
    low = w.page(w.ana, "c", mid)
    ok(w.ana.post(f"/api/entries/{low}/trash"), 204)
    ok(w.ana.post(f"/api/entries/{top}/trash"), 204)
    assert w.tree(w.ana)["pages"] == {} and ok(w.ana.get("/api/entries?q=hélio")) == []
    assert {x["id"] for x in ok(w.ana.get("/api/notebook/trash"))} == {top, low} and ok(w.bia.get("/api/notebook/trash")) == []
    assert ok(w.ana.get(f"/api/entries/{mid}"))["trashed_at"] and ok(w.ana.get(f"/api/entries/{mid}/verify"))["ok"]
    assert w.ana.put(f"/api/entries/{mid}", json={"title": "x"}).status_code == 409
    ok(w.ana.post(f"/api/entries/{top}/restore"), 204)
    assert set(w.tree(w.ana)["pages"]) == {top, mid}  # what had been thrown away before stays there
    ok(w.ana.post(f"/api/entries/{top}/trash"))
    ok(w.ana.post(f"/api/entries/{low}/restore"))
    assert w.tree(w.ana)["pages"][low]["parent_id"] is None


def test_favorites_and_recents_are_personal(two):
    w = two
    a, b = w.page(w.ana, "a", scope="server"), w.page(w.ana, "b", scope="server")
    for i in (a, b, a):
        ok(w.ana.post(f"/api/entries/{i}/seen"))
    ok(w.ana.put(f"/api/entries/{b}/favorite", json={"on": True}))
    t = w.tree(w.ana)
    assert t["recent"] == [a, b] and t["favorites"] == [b]
    t = w.tree(w.bia)
    assert t["recent"] == [] and t["favorites"] == []
    ok(w.bia.put(f"/api/entries/{b}/favorite", json={"on": True}))
    ok(w.share(w.ana, b))
    assert w.tree(w.bia)["favorites"] == []


def test_icon_cover_and_project_flag(two):
    w = two
    e = w.page(w.ana, "a")
    url = ok(w.ana.post("/api/notebook-files", files={"file": ("minha foto (1).png", b"png", "image/png")}))["url"]
    for cover in ("c3", url, ""):
        ok(w.ana.put(f"/api/entries/{e}/look", json={"icon": "🧲", "cover": cover}))
        got = ok(w.ana.get(f"/api/entries/{e}"))
        assert (got["icon"], got["cover"], got["revision"]) == ("🧲", cover, 1)
    for bad in ("https://fora.example/x.png", "c9", "/api/notebook-files/1/x", "red;} body{"):
        assert w.ana.put(f"/api/entries/{e}/look", json={"cover": bad}).status_code == 422
    ok(w.ana.put(f"/api/entries/{e}/project", json={"on": True}))
    pid = ok(w.ana.get("/api/projects"))[0]["id"]
    assert ok(w.ana.get(f"/api/entries/{e}"))["project_id"] == pid
    ok(w.ana.put(f"/api/entries/{e}/project", json={"on": False}))
    assert ok(w.ana.get("/api/projects")) == []


def test_sharing_with_a_laboratory_or_a_team(app, two):
    """Whoever is in the group sees it, now or later; whoever leaves doesn't any more. Nobody else notices anything."""
    w = two
    lab = ok(w.boss.post("/api/labs", json={"name": "Física", "code": "LF"}))["id"]
    top, other = w.page(w.ana, "Receita"), w.page(w.ana, "Só minha")
    sub = w.page(w.ana, "Detalhe", top)

    def put(c, eid, groups, **kw):
        return c.put(f"/api/entries/{eid}/access", json={"scope": "private", "people": [], "groups": groups, **kw})
    ok(put(w.ana, top, [{"kind": "lab", "id": lab}]), 204)
    assert w.tree(w.ana)["pages"][top]["section"] == "shared"
    assert w.bia.get(f"/api/entries/{sub}").status_code == 404 and w.tree(w.bia)["pages"] == {}
    ok(w.boss.put(f"/api/labs/{lab}/members", json={"user_id": w.ids["bia"], "role": "member"}))
    t = w.tree(w.bia)["pages"]
    assert set(t) == {top, sub} and t[top]["level"] == "view" and t[top]["section"] == "shared"
    assert w.bia.get(f"/api/entries/{other}").status_code == 404 and w.boss.get(f"/api/entries/{top}").status_code == 404
    assert w.bia.put(f"/api/entries/{sub}", json={"title": "x"}).status_code == 403 and put(w.bia, top, []).status_code == 403
    assert [(g["kind"], g["name"], g["n"]) for g in ok(w.bia.get(f"/api/entries/{top}/access"))["groups"]] == [("lab", "Física", 1)]
    ok(put(w.ana, top, [{"kind": "lab", "id": lab, "role": "edit"}]))
    ok(w.bia.put(f"/api/entries/{sub}", json={"title": "revisto", "body": "x"}))
    ok(w.share(w.ana, top))  # a screen that doesn't know about groups leaves them alone
    assert w.bia.get(f"/api/entries/{top}").status_code == 200
    ok(w.share(w.ana, sub))  # closed again inside an open one
    assert w.bia.get(f"/api/entries/{sub}").status_code == 404
    ok(w.share(w.ana, sub, inherit=True))
    ok(w.boss.delete(f"/api/labs/{lab}/members/{w.ids['bia']}"))
    assert w.bia.get(f"/api/entries/{top}").status_code == 404 and w.tree(w.bia)["pages"] == {}

    # the team of a project: only of one you take part in, and its name is not told to the others
    p = ok(w.ana.post("/api/projects", json={"name": "Segredo"}))
    page = w.page(w.bia, "Minha")
    assert put(w.bia, page, [{"kind": "project", "id": p["id"]}]).status_code == 422
    assert put(w.ana, top, [{"kind": "project", "id": 999}]).status_code == 422 and put(w.ana, top, [{"kind": "lab", "id": 999}]).status_code == 422
    ok(put(w.ana, top, [{"kind": "project", "id": p["id"]}], people=[{"user_id": ok(w.boss.get("/api/auth/me"))["id"], "role": "view"}]))
    assert ok(w.boss.get(f"/api/entries/{top}/access"))["groups"][0]["name"] == ""
    ok(w.boss.get(f"/api/entries/{top}"))
    # moved elsewhere it is private again
    ok(w.move(w.ana, sub, other))
    ok(w.move(w.ana, top, other))
    ok(w.move(w.ana, top))
    assert w.boss.get(f"/api/entries/{top}").status_code == 404 and ok(w.ana.get(f"/api/entries/{top}/access"))["groups"] == []

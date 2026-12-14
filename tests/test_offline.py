"""A device keeps a copy of the notebook and sends later what was written without the hub."""

from test_pages import ok, two  # noqa: F401


def ask(c, have=None):
    return ok(c.post("/api/notebook/offline", json={"have": have or {}}))


def test_only_what_changed_comes(two):  # noqa: F811
    w = two
    a, b = w.page(w.ana, "a"), w.page(w.ana, "b")
    w.page(w.bia, "da bia")
    got = ask(w.ana)
    have = {p["entry"]["id"]: p["stamp"] for p in got["pages"]}
    assert set(have) == {a, b} and got["gone"] == [] and not got["more"]
    assert got["pages"][0]["entry"] == ok(w.ana.get(f"/api/entries/{b}"))
    assert ask(w.ana, have)["pages"] == []
    for change in (lambda: w.ana.put(f"/api/entries/{a}", json={"title": "a2"}), lambda: w.ana.put(f"/api/entries/{a}/tags", json={"tags": ["x"]}),
                   lambda: w.ana.put(f"/api/entries/{a}/look", json={"icon": "📓", "cover": ""}),
                   lambda: w.ana.put(f"/api/entries/{a}/draft", json={"title": "a3", "base_revision": 2})):
        ok(change())
        new = ask(w.ana, have)["pages"]
        assert [p["entry"]["id"] for p in new] == [a]
        have[a] = new[0]["stamp"]
    # shared, and then not any more: the copy has to go
    ok(w.share(w.ana, a, bia="view"))
    theirs = {p["entry"]["id"]: p["stamp"] for p in ask(w.bia)["pages"]}
    assert a in theirs
    ok(w.share(w.ana, a))
    assert ask(w.bia, theirs)["gone"] == [a]


def test_many_pages_come_in_parts(two):  # noqa: F811
    ids = {two.page(two.ana, str(n)) for n in range(45)}
    have, turns = {}, 0
    while True:
        got = ask(two.ana, have)
        have |= {p["entry"]["id"]: p["stamp"] for p in got["pages"]}
        turns += 1
        if not got["more"]:
            break
    assert set(have) == ids and turns == 2


def test_sending_again_makes_nothing_twice(two):  # noqa: F811
    w = two
    page = {"title": "no campo", "body": "chuva", "key": "k1"}
    one = ok(w.ana.post("/api/entries", json=page))
    assert ok(w.ana.post("/api/entries", json=page))["id"] == one["id"]
    assert ok(w.bia.post("/api/entries", json=page))["id"] != one["id"]  # somebody else's key means nothing
    text = {"title": "no campo", "body": "sol", "base_revision": 1}
    assert ok(w.ana.put(f"/api/entries/{one['id']}", json=text))["revision"] == 2
    assert ok(w.ana.put(f"/api/entries/{one['id']}", json=text))["revision"] == 2
    assert w.ana.put(f"/api/entries/{one['id']}", json={**text, "body": "outro"}).status_code == 409

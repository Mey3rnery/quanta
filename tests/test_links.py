"""Links between notebook, samples, equipment, bookings and data: `@` references and "cited in"."""

import io
from datetime import UTC, datetime, timedelta

import pytest
from conftest import login_as

from quanta.notebook.refs import extract_refs


def test_extract_refs_from_markdown():
    body = ("[@Si](/inventory/42) em http://lab:8701/equipment/3, não /partners/2/equipment/9; "
            "![g](/api/data/8/image) [d](/data/7) /bookings/remote/4 [r](/bookings/5) <a href=\"/notebook/entries/11\">")
    assert extract_refs(body) == {("item", 42), ("equipment", 3), ("dataset", 8), ("dataset", 7), ("booking", 5),
                                  ("entry", 11)}
    assert extract_refs("") == set()


@pytest.fixture
def world(app, admin):
    aluno = login_as(app, admin, "aluno", "member")
    outro = login_as(app, admin, "outro", "member")
    users = {u["username"]: u for u in admin.get("/api/users").json()}
    lab = admin.post("/api/labs", json={"name": "Materiais", "code": "LMM"}).json()
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": users["aluno"]["id"], "role": "member"})
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": users["ana"]["id"], "role": "technician"})
    eq = admin.post("/api/equipment", json={"lab_id": lab["id"], "name": "Difratômetro XRD",
                                            "responsible_id": users["ana"]["id"]}).json()
    sample = admin.post("/api/inventory/items", json={"lab_id": lab["id"], "kind": "sample", "name": "Filme de ZnO #3",
                                                     "quantity": 1, "unit": "un"}).json()
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=2)
    bk = aluno.post("/api/bookings", json={"equipment_id": eq["id"], "start": start.isoformat(),
                                           "end": (start + timedelta(hours=1)).isoformat()}).json()
    project = admin.post("/api/projects", json={"name": "ZnO", "kind": "experimental"}).json()
    return {"aluno": aluno, "outro": outro, "lab": lab, "eq": eq, "sample": sample, "bk": bk, "project": project}


def test_mentions_become_backlinks(world):
    w, aluno = world, world["aluno"]
    csv = io.BytesIO(b"2theta,I\n10,1\n20,5\n30,2\n")
    ds = aluno.post("/api/data", params={"booking_id": w["bk"]["id"], "item_id": w["sample"]["id"]},
                    files=[("files", ("xrd.csv", csv.getvalue()))]).json()[0]
    assert ds["equipment_id"] == w["eq"]["id"]  # taken from the booking
    body = (f"Medida da [@Filme](/inventory/{w['sample']['id']}) no [@XRD](/equipment/{w['eq']['id']}) "
            f"(reserva [@r](/bookings/{w['bk']['id']})).\n\n[📈 xrd](/data/{ds['id']})")
    e = aluno.post("/api/entries", json={"project_id": w["project"]["id"], "title": "XRD do filme", "body": body}).json()

    for kind, tid in (("item", w["sample"]["id"]), ("equipment", w["eq"]["id"]), ("booking", w["bk"]["id"]),
                      ("dataset", ds["id"])):
        bl = aluno.get(f"/api/refs/{kind}/{tid}").json()
        assert [x["title"] for x in bl["entries"]] == ["XRD do filme"], kind
    assert [d["id"] for d in aluno.get(f"/api/refs/booking/{w['bk']['id']}").json()["datasets"]] == [ds["id"]]
    assert [d["id"] for d in aluno.get(f"/api/refs/item/{w['sample']['id']}").json()["datasets"]] == [ds["id"]]
    # private data stays private in "cited in"
    assert w["outro"].get(f"/api/refs/item/{w['sample']['id']}").json()["datasets"] == []

    # a new revision without the sample drops that reference (old revisions stay as they were)
    aluno.put(f"/api/entries/{e['id']}", json={"title": "XRD do filme", "body": f"só o [@XRD](/equipment/{w['eq']['id']})", "tags": []})
    assert aluno.get(f"/api/refs/item/{w['sample']['id']}").json()["entries"] == []
    assert len(aluno.get(f"/api/refs/equipment/{w['eq']['id']}").json()["entries"]) == 1
    assert aluno.get("/api/refs/nada/1").status_code == 404


def test_search_for_at_menu(world):
    w, aluno = world, world["aluno"]
    got = aluno.get("/api/refs/search", params={"q": "zno"}).json()
    assert {"kind": "item", "id": w["sample"]["id"], "label": "Filme de ZnO #3", "sub": w["sample"]["code"],
            "item_kind": "sample"} in got
    kinds = {x["kind"] for x in aluno.get("/api/refs/search", params={"q": "difra"}).json()}
    assert kinds == {"equipment", "booking"}
    # nothing typed yet: samples, equipment and my recent bookings
    empty = {x["kind"] for x in aluno.get("/api/refs/search").json()}
    assert {"item", "equipment", "booking"} <= empty


def test_link_dataset_from_its_page(world):
    w, aluno = world, world["aluno"]
    ds = aluno.post("/api/data", files=[("files", ("a.csv", b"x,y\n1,2\n2,3\n"))]).json()[0]
    e = aluno.post("/api/entries", json={"project_id": w["project"]["id"], "title": "Notas", "body": "x"}).json()
    r = aluno.patch(f"/api/data/{ds['id']}", json={"booking_id": w["bk"]["id"], "entry_id": e["id"], "item_id": w["sample"]["id"]})
    assert r.status_code == 200, r.text
    links = r.json()["links"]
    assert links["equipment"]["label"] == "Difratômetro XRD" and links["item"]["label"] == "Filme de ZnO #3"
    assert links["entry"]["label"] == "Notas" and links["booking"]["id"] == w["bk"]["id"]
    assert [d["id"] for d in aluno.get(f"/api/refs/entry/{e['id']}").json()["datasets"]] == [ds["id"]]
    assert aluno.patch(f"/api/data/{ds['id']}", json={"booking_id": 999}).status_code == 422
    r = aluno.patch(f"/api/data/{ds['id']}", json={"item_id": None, "booking_id": None, "entry_id": None, "equipment_id": None})
    assert r.json()["links"] == {}

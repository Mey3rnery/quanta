from test_inventory import lab  # noqa: F401  (fixture)


def test_family_of_a_sample(admin, lab):  # noqa: F811
    tec, aluno, outro, lid = lab["tec"], lab["aluno"], lab["outro"], lab["lab"]["id"]
    new = lambda **k: tec.post("/api/inventory/items", json={"lab_id": lid, "kind": "sample", "quantity": 1, "unit": "un", **k}).json()  # noqa: E731
    salt = new(kind="chemical", name="Nitrato de ferro", quantity=100, unit="g")
    film = new(name="Filme 12", parent_id=salt["id"], formula="Fe3O4")
    step = lambda who, i, **k: who.post(f"/api/inventory/items/{i}/derive", json={"names": ["x"], "step": "Corte", "date": "2026-12-13", **k})  # noqa: E731
    a, b = step(aluno, film["id"], names=["12-a", " 12-b ", ""], used=1).json()
    hot = step(aluno, a["id"], names=["12-a1"], step="Recozimento", details="400 °C, 2 h, Ar").json()[0]
    page = aluno.post("/api/entries", json={"title": "Medida", "body": f"[@12-a1](/inventory/{hot['id']})"}).json()["id"]
    csv = [("files", ("mt.csv", b"x,y\n1,2\n2,3\n"))]
    ds = aluno.post("/api/data", params={"item_id": hot["id"]}, files=csv).json()[0]
    aluno.patch(f"/api/data/{ds['id']}", json={"item_id": hot["id"]})

    # the family is the same from any of its members; the salt is where it came from, not part of it
    for i in (film["id"], a["id"], hot["id"]):
        t = aluno.get(f"/api/inventory/items/{i}/tree").json()
        assert [n["name"] for n in t["nodes"]] == ["Filme 12", "12-a", "12-b", "12-a1"] and t["nodes"][0]["made_from"][0]["name"] == "Nitrato de ferro"
    last = t["nodes"][3]
    assert (last["parents"], last["step"], last["details"], last["date"]) == ([a["id"]], "Recozimento", "400 °C, 2 h, Ar", "2026-12-13")
    assert last["pages"] == [{"id": page, "title": "Medida"}] and [d["id"] for d in last["data"]] == [ds["id"]]
    other = outro.get(f"/api/inventory/items/{hot['id']}/tree").json()["nodes"][3]
    assert other["pages"] == [] and other["data"] == []  # private to who made them
    # the film was all cut; what it became is in its history, and the formula goes along
    assert aluno.get(f"/api/inventory/items/{film['id']}").json()["quantity"] == 0
    assert a["code"] in aluno.get(f"/api/inventory/items/{film['id']}/movements").json()[0]["note"]
    assert aluno.get(f"/api/inventory/items/{b['id']}").json()["formula"] == "Fe3O4"

    assert step(outro, film["id"]).status_code == 403
    assert step(aluno, film["id"], used=1).status_code == 422  # nothing left
    assert step(aluno, film["id"], names=[" "]).status_code == 422
    it = aluno.get(f"/api/inventory/items/{film['id']}").json()
    assert aluno.put(f"/api/inventory/items/{film['id']}", json={**it, "parent_id": hot["id"]}).status_code == 422
    it = aluno.get(f"/api/inventory/items/{hot['id']}").json()
    ok = aluno.put(f"/api/inventory/items/{hot['id']}", json={**it, "parent_id": b["id"]}).json()
    assert ok["parent"]["id"] == b["id"] and ok["extra"]["step"] == "Recozimento"


def test_a_sample_made_from_several(admin, lab):  # noqa: F811
    aluno, outro, lid = lab["aluno"], lab["outro"], lab["lab"]["id"]
    new = lambda name, **k: aluno.post("/api/inventory/items", json={"lab_id": lid, "kind": "sample", "name": name, "quantity": 1, "unit": "un", **k}).json()  # noqa: E731
    a, b, glue = new("Grafeno"), new("hBN"), new("PMMA", kind="chemical", quantity=10, unit="mL")
    body = {"names": ["Pilha"], "step": "Transferência", "date": "2026-12-13", "used": 1, "others": [{"id": b["id"], "used": 1}, {"id": glue["id"], "used": 2.5}]}
    assert aluno.post(f"/api/inventory/items/{a['id']}/derive", json={**body, "others": [{"id": glue["id"], "used": 11}]}).status_code == 422
    pile = aluno.post(f"/api/inventory/items/{a['id']}/derive", json=body).json()[0]
    get = lambda i: aluno.get(f"/api/inventory/items/{i}").json()  # noqa: E731
    assert [get(x["id"])["quantity"] for x in (a, b, glue)] == [0, 0, 7.5]
    assert [o["name"] for o in get(pile["id"])["also_from"]] == ["hBN", "PMMA"]
    for i in (a["id"], b["id"], pile["id"]):  # the same family seen from any side
        t = aluno.get(f"/api/inventory/items/{i}/tree").json()["nodes"]
        assert [(n["name"], n["parents"]) for n in t] == [("Grafeno", []), ("hBN", []), ("Pilha", [a["id"], b["id"]])]
        assert [o["name"] for o in t[2]["made_from"]] == ["PMMA"]
    # editing keeps the other origins unless they are sent, and a loop through any of them is refused
    it = get(pile["id"])
    assert [o["name"] for o in aluno.put(f"/api/inventory/items/{pile['id']}", json={**it, "parent_id": a["id"]}).json()["also_from"]] == ["hBN", "PMMA"]
    assert aluno.put(f"/api/inventory/items/{b['id']}", json={**get(b["id"]), "also_from_ids": [pile["id"]]}).status_code == 422
    out = aluno.put(f"/api/inventory/items/{pile['id']}", json={**it, "parent_id": a["id"], "also_from_ids": []}).json()
    assert out["also_from"] == []

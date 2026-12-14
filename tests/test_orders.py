"""Purchase orders with quotes, receiving into the inventory, and the costs report."""

from conftest import login_as
from test_inventory import acetone, lab, notes  # noqa: F401  (fixture)


def test_order_flow(app, lab):  # noqa: F811
    tec, aluno, outro = lab["tec"], lab["aluno"], lab["outro"]
    lab_id = lab["lab"]["id"]
    item = tec.post("/api/inventory/items", json=acetone(lab, quantity=100)).json()

    o = aluno.post("/api/inventory/orders", json={"lab_id": lab_id, "item_id": item["id"], "name": "Acetona P.A.",
                                                  "cas": "67-64-1", "quantity": 1000, "unit": "mL", "packages": 2,
                                                  "reason": "acabando; síntese da semana que vem"}).json()
    assert o["status"] == "requested" and o["can_edit"] and not o["can_decide"]
    assert "inventory.order_requested" in notes(app, "tec")
    assert outro.post("/api/inventory/orders", json={"lab_id": lab_id, "name": "x"}).status_code == 403
    assert outro.get(f"/api/inventory/orders/{o['id']}").status_code == 404

    # three quotes, one with the PDF
    aluno.post(f"/api/inventory/orders/{o['id']}/quotes", data={"supplier": "Synth", "price": "180.00"},
               files={"file": ("orcamento_synth.pdf", b"%PDF-1.4 fake", "application/pdf")})
    aluno.post(f"/api/inventory/orders/{o['id']}/quotes", data={"supplier": "Merck", "price": "320.50", "notes": "prazo 30 dias"})
    o = aluno.post(f"/api/inventory/orders/{o['id']}/quotes", data={"supplier": "Dinâmica", "price": "150"}).json()
    synth, merck, din = o["quotes"]
    assert synth["filename"] == "orcamento_synth.pdf"
    assert aluno.get(f"/api/inventory/orders/{o['id']}/quotes/{synth['id']}/file").content == b"%PDF-1.4 fake"

    assert aluno.post(f"/api/inventory/orders/{o['id']}/step", json={"action": "approve"}).status_code == 403
    o = tec.post(f"/api/inventory/orders/{o['id']}/step", json={"action": "approve", "quote_id": synth["id"],
                                                                "note": "a Dinâmica não tem P.A."}).json()
    assert (o["status"], o["supplier"], o["price"]) == ("approved", "Synth", 180)
    assert [q["chosen"] for q in o["quotes"]] == [True, False, False]
    assert "inventory.order_status" in notes(app, "aluno")
    assert aluno.put(f"/api/inventory/orders/{o['id']}", json={"lab_id": lab_id, "name": "outra"}).status_code == 403

    o = tec.post(f"/api/inventory/orders/{o['id']}/step", json={"action": "ordered", "reference": "NF 1234"}).json()
    assert o["status"] == "ordered" and o["reference"] == "NF 1234"
    # the student receives it: goes into the same bottle record (same unit), with the price per mL
    o = aluno.post(f"/api/inventory/orders/{o['id']}/step", json={"action": "receive", "lot": "B999",
                                                                  "expiry_date": "2029-01-31"}).json()
    assert o["status"] == "received" and o["item_id"] == item["id"]
    it = tec.get(f"/api/inventory/items/{item['id']}").json()
    assert (it["quantity"], it["lot"], it["expiry_date"], it["unit_price"]) == (2100, "B999", "2029-01-31", 0.09)
    assert tec.get(f"/api/inventory/items/{item['id']}/movements").json()[0]["note"] == "pedido de compra #1 (NF 1234)"
    assert aluno.post(f"/api/inventory/orders/{o['id']}/step", json={"action": "cancel"}).status_code == 403

    # a new product: receiving creates the item
    n = aluno.post("/api/inventory/orders", json={"lab_id": lab_id, "name": "Óxido de ferro", "cas": "1317-61-9",
                                                  "quantity": 25, "unit": "g", "price": 410, "supplier": "Sigma"}).json()
    tec.post(f"/api/inventory/orders/{n['id']}/step", json={"action": "approve"})
    n = tec.post(f"/api/inventory/orders/{n['id']}/step", json={"action": "receive", "location_id": lab["arm"]["id"],
                                                                "price": 400}).json()
    new = tec.get(f"/api/inventory/items/{n['item_id']}").json()
    assert (new["name"], new["quantity"], new["unit_price"], new["location"].endswith("Armário de inflamáveis")) == (
        "Óxido de ferro", 25, 16, True)

    # the requester cancels a new request; staff can't be bypassed
    c = aluno.post("/api/inventory/orders", json={"lab_id": lab_id, "name": "Luvas nitrílicas", "kind": "consumable",
                                                  "quantity": 100, "unit": "un"}).json()
    assert aluno.post(f"/api/inventory/orders/{c['id']}/step", json={"action": "cancel", "note": "achei no almoxarifado"}).json()["status"] == "cancelled"
    assert [x["name"] for x in tec.get("/api/inventory/orders", params={"status": "open"}).json()] == []
    assert len(tec.get("/api/inventory/orders").json()) == 3

    # use some and look at the costs
    tec.post(f"/api/inventory/items/{item['id']}/movements", json={"kind": "use", "amount": 500, "note": "síntese"})
    aluno.post(f"/api/inventory/items/{new['id']}/movements", json={"kind": "use", "amount": 5})
    r = tec.get("/api/inventory/costs").json()
    assert (r["spent"], r["orders"], r["committed"]) == (580, 2, 0)
    assert {s["name"]: s["total"] for s in r["by_supplier"]} == {"Sigma": 400, "Synth": 180}
    cons = {c["name"]: (c["used"], round(c["cost"], 2)) for c in r["consumption"]}
    assert cons == {"Acetona P.A.": (500, 45.0), "Óxido de ferro": (5, 80.0)}
    assert round(r["consumption_cost"], 2) == 125 and r["unpriced"] == 0
    assert {p["name"] for p in r["by_person"]} == {"tec", "aluno"}
    csv_text = tec.get("/api/inventory/orders.csv").content.decode("utf-8-sig")
    assert "Synth: 180.00 (escolhida)" in csv_text and "NF 1234" in csv_text and "180,00" in csv_text
    assert outro.get("/api/inventory/costs").json()["spent"] == 0


def test_guest_cannot_order(app, admin, lab):  # noqa: F811
    g = login_as(app, admin, "visita", "guest")
    gid = next(u["id"] for u in admin.get("/api/users").json() if u["username"] == "visita")
    admin.put(f"/api/labs/{lab['lab']['id']}/members", json={"user_id": gid, "role": "member"})
    assert g.post("/api/inventory/orders", json={"lab_id": lab["lab"]["id"], "name": "x"}).status_code == 403


def test_cost_days_follow_the_laboratory_clock(monkeypatch):
    from datetime import UTC, date, datetime
    from zoneinfo import ZoneInfo

    from quanta.inventory import orders

    night = datetime(2027, 1, 1, 1, 30, tzinfo=UTC)  # still 31/12, 22h30, in Brasília
    monkeypatch.setattr(orders, "utcnow", lambda: night)
    t0, t1, start, end = orders._range(None, None, ZoneInfo("America/Sao_Paulo"))
    assert (start, end) == (date(2026, 1, 1), date(2026, 12, 31)) and t0 <= night < t1

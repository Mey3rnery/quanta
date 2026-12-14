import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from conftest import login_as
from test_research import kinds, ok

TODAY = datetime.now(ZoneInfo("America/Sao_Paulo")).date()  # the lab's day, whatever the clock of who runs this


def day(n):
    return (TODAY + timedelta(days=n)).isoformat()


@pytest.fixture
def w(app, admin):
    class W:
        boss = admin
        marcos, joao, bia, fora = (login_as(app, admin, n, "member") for n in ("marcos", "joao", "bia", "fora"))

    W.ids = {u["username"]: u["id"] for u in ok(admin.get("/api/users"))}
    W.lab = ok(admin.post("/api/labs", json={"name": "Física", "code": "FIS"}))["id"]
    for n, role in (("marcos", "technician"), ("joao", "member"), ("bia", "member")):
        ok(admin.put(f"/api/labs/{W.lab}/members", json={"user_id": W.ids[n], "role": role}))
    W.eq = ok(W.marcos.post("/api/equipment", json={"lab_id": W.lab, "name": "SQUID", "requires_training": True}))["id"]
    return W


def test_trainings(w):
    url = f"/api/team/trainings?lab_id={w.lab}"
    assert w.fora.get(url).status_code == 404 and w.joao.post(f"/api/team/courses?lab_id={w.lab}", json={"name": "x"}).status_code == 403
    c = ok(w.marcos.post(f"/api/team/courses?lab_id={w.lab}", json={"name": "Radioproteção", "valid_months": 12, "everyone": True}), 201)["id"]
    ok(w.joao.post(f"/api/team/trainings/e{w.eq}/ask", json={"note": "para a tese"}), 201)
    assert w.joao.post(f"/api/team/trainings/e{w.eq}/ask", json={}).status_code == 409
    assert "training.asked" in kinds(w.marcos)
    j = w.ids["joao"]
    assert w.joao.put(f"/api/team/trainings/e{w.eq}/{j}").status_code == 403
    ok(w.marcos.put(f"/api/team/trainings/e{w.eq}/{j}", data={"expires": day(10)}, files={"file": ("c.pdf", io.BytesIO(b"%PDF"), "application/pdf")}), 204)
    ok(w.marcos.put(f"/api/team/trainings/c{c}/{j}", data={"date": "2025-02-28"}), 204)
    t = ok(w.marcos.get(url))
    cells = next(p for p in t["people"] if p["id"] == j)["cells"]
    assert t["requests"] == [] and cells[f"e{w.eq}"]["state"] == "soon" and cells[f"c{c}"] == {**cells[f"c{c}"], "expires": "2026-02-28", "state": "expired"}
    assert [p["id"] for p in ok(w.joao.get(url))["people"]] == [j]  # only his own row
    assert w.joao.get(f"/api/team/trainings/e{w.eq}/{j}/file").status_code == 200 and w.bia.get(f"/api/team/trainings/e{w.eq}/{j}/file").status_code == 403
    assert len(ok(w.joao.get("/api/home"))["trainings"]) == 2
    # an expired training doesn't let anyone use the instrument
    assert ok(w.joao.get(f"/api/equipment/{w.eq}"))["i_am_trained"] is True
    ok(w.marcos.put(f"/api/team/trainings/e{w.eq}/{j}", data={"date": day(-40), "expires": day(-1)}), 204)
    assert ok(w.joao.get(f"/api/equipment/{w.eq}"))["i_am_trained"] is False
    assert ok(w.marcos.put(f"/api/equipment/{w.eq}/training/{j}"))["trained"][0]["id"] == j  # renewed on the instrument's page


def test_notices(w):
    assert w.joao.post("/api/team/notices", json={"lab_id": w.lab, "title": "x"}).status_code == 403
    assert w.marcos.post("/api/team/notices", json={"title": "x"}).status_code == 403  # everyone: only the admin
    n = ok(w.marcos.post("/api/team/notices", json={"lab_id": w.lab, "title": "Sem hélio", "body": "até **sexta** <script>", "must_read": True}), 201)["id"]
    got = ok(w.joao.get("/api/team/notices"))
    assert got[0]["html"].count("<strong>") == 1 and "<script>" not in got[0]["html"] and not got[0]["read"]
    assert ok(w.fora.get("/api/team/notices")) == [] and w.fora.post(f"/api/team/notices/{n}/read").status_code == 404
    ok(w.joao.post(f"/api/team/notices/{n}/read"), 204)
    assert {r["username"]: bool(r["at"]) for r in ok(w.marcos.get(f"/api/team/notices/{n}/readers"))} == {"joao": True, "bia": False}
    assert w.joao.delete(f"/api/team/notices/{n}").status_code == 403


def test_loans(w):
    base = {"lab_id": w.lab, "what": "Multímetro", "person_id": w.ids["joao"], "taken": day(-10), "due": day(-1)}
    assert w.fora.post("/api/team/loans", json=base).status_code == 404
    assert w.bia.post("/api/team/loans", json={**base, "person_id": None}).status_code == 422
    x = ok(w.marcos.post("/api/team/loans", json=base), 201)
    assert x["late"] and ok(w.joao.get("/api/home"))["loans"][0]["what"] == "Multímetro"
    assert w.joao.post(f"/api/team/loans/{x['id']}/return", json={}).status_code == 403
    assert ok(w.marcos.get("/api/home/staff"))[0]["waiting"]["loans"] == 1
    assert ok(w.marcos.post(f"/api/team/loans/{x['id']}/return", json={}))["returned"] == TODAY.isoformat()
    assert ok(w.marcos.get("/api/team/loans")) == [] and len(ok(w.marcos.get("/api/team/loans?returned=true"))) == 1


def test_arrival_and_departure(w):
    j, b, m = (w.ids[n] for n in ("joao", "bia", "marcos"))
    data = {"lab_id": w.lab, "user_id": j, "kind": "out", "items": [{"text": "Devolver a chave", "who": "staff"}, {"text": "Organizar os dados"}]}
    assert w.bia.post("/api/team/checklists", json=data).status_code == 403
    c = ok(w.marcos.post("/api/team/checklists", json=data), 201)["id"]
    assert w.marcos.post("/api/team/checklists", json=data).status_code == 409 and ok(w.bia.get("/api/team/checklists")) == []
    assert w.joao.put(f"/api/team/checklists/{c}/items/0", json={"on": True}).status_code == 403
    ok(w.joao.put(f"/api/team/checklists/{c}/items/1", json={"on": True}))
    assert ok(w.marcos.put(f"/api/team/checklists/{c}/items/0", json={"on": True}))["done"] == 2
    ok(w.marcos.post(f"/api/team/checklists/{c}/close"))
    it = ok(w.joao.post("/api/inventory/items", json={"lab_id": w.lab, "kind": "sample", "name": "Filme 1", "quantity": 1, "unit": "un", "owner_id": j}))["id"]
    assert w.bia.get(f"/api/team/holdings/{w.lab}/{j}").status_code == 403
    assert [i["id"] for i in ok(w.marcos.get(f"/api/team/holdings/{w.lab}/{j}"))["items"]] == [it]
    assert ok(w.marcos.post(f"/api/team/holdings/{w.lab}/{j}/handover", json={"to_id": b}))["moved"] == 1
    assert ok(w.marcos.get(f"/api/team/holdings/{w.lab}/{j}"))["items"] == []
    assert w.marcos.post(f"/api/team/holdings/{w.lab}/{m}/handover", json={"to_id": m}).status_code == 422


def test_safety_is_personal(w):
    j = w.ids["joao"]
    x = ok(w.joao.post("/api/team/incidents", json={"lab_id": w.lab, "at": f"{day(0)}T10:00:00Z", "description": "respingo de ácido", "severity": 2}), 201)
    assert "incident.reported" in kinds(w.marcos) and "respingo" not in str(ok(w.marcos.get("/api/notifications")))
    assert ok(w.bia.get("/api/team/incidents")) == [] and w.bia.put(f"/api/team/incidents/{x['id']}", json={"lab_id": w.lab, "at": f"{day(0)}T10:00:00Z", "description": "y"}).status_code == 404
    body = {"lab_id": w.lab, "at": f"{day(0)}T10:00:00Z", "description": "respingo de ácido", "action": "óculos novos", "status": "closed"}
    assert ok(w.joao.put(f"/api/team/incidents/{x['id']}", json=body))["status"] == "open"  # only the staff closes it
    assert ok(w.marcos.put(f"/api/team/incidents/{x['id']}", json=body))["status"] == "closed"
    ok(w.marcos.post(f"/api/team/ppe?lab_id={w.lab}", json={"user_id": j, "item": "Óculos", "ca": "12345", "date": day(0)}), 201)
    assert len(ok(w.joao.get(f"/api/team/ppe?lab_id={w.lab}"))) == 1 and ok(w.bia.get(f"/api/team/ppe?lab_id={w.lab}")) == []
    assert w.joao.put(f"/api/team/doses?lab_id={w.lab}", json={"user_id": j, "month": "2026-01-15", "body": 1}).status_code == 403
    for month, v in ((1, 3), (2, 4), (1, 2.5)):  # January typed twice: the second one corrects
        ok(w.marcos.put(f"/api/team/doses?lab_id={w.lab}", json={"user_id": j, "month": f"2026-{month:02d}-15", "body": v}), 204)
    d = ok(w.joao.get(f"/api/team/doses?lab_id={w.lab}&year=2026"))["people"][0]
    assert d["body"] == 6.5 and d["state"] == "look" and d["five"] == pytest.approx(1.3)
    assert ok(w.bia.get(f"/api/team/doses?lab_id={w.lab}&year=2026"))["people"] == []


def test_documents(w):
    x = ok(w.marcos.post("/api/team/documents", json={"lab_id": w.lab, "title": "POP do forno", "must_read": True, "expires": day(20)}), 201)
    up = lambda raw: ok(w.marcos.post(f"/api/team/documents/{x['id']}/file", files={"file": ("pop.pdf", io.BytesIO(raw), "application/pdf")}))  # noqa: E731
    assert up(b"%PDF 1")["version"] == 1 and x["state"] == "soon"
    assert len(ok(w.joao.get("/api/home"))["documents"]) == 1
    ok(w.joao.post(f"/api/team/documents/{x['id']}/read"), 204)
    assert ok(w.joao.get("/api/team/documents"))[0]["read"] and ok(w.marcos.get("/api/team/documents"))[0]["readers"] == 1
    assert up(b"%PDF 2")["version"] == 2 and not ok(w.joao.get("/api/team/documents"))[0]["read"]
    assert ok(w.fora.get("/api/team/documents")) == [] and w.fora.get(f"/api/team/documents/{x['id']}/file").status_code == 404


def test_funds(w):
    g = ok(w.marcos.post("/api/team/grants", json={"lab_id": w.lab, "name": "Universal", "agency": "CNPq", "holder_id": w.ids["bia"],
                                                   "budgets": {"material": 1000, "travel": 500}, "end": day(40)}), 201)["id"]
    assert ok(w.joao.get("/api/team/grants")) == [] and w.joao.get(f"/api/team/grants/{g}").status_code == 404
    o = ok(w.joao.post("/api/inventory/orders", json={"lab_id": w.lab, "name": "Acetona", "quantity": 1, "unit": "L", "price": 100}))["id"]
    assert w.joao.put(f"/api/team/orders/{o}/grant", json={"grant_id": g}).status_code == 403
    ok(w.marcos.put(f"/api/team/orders/{o}/grant", json={"grant_id": g, "category": "material"}), 204)
    left = lambda: {k: ok(w.bia.get(f"/api/team/grants/{g}"))[k] for k in ("spent", "promised", "left")}  # noqa: E731
    assert left() == {"spent": 0, "promised": 0, "left": 1500}  # only asked for
    ok(w.marcos.post(f"/api/inventory/orders/{o}/step", json={"action": "approve"}))
    assert left() == {"spent": 0, "promised": 100, "left": 1400}
    ok(w.marcos.post(f"/api/inventory/orders/{o}/step", json={"action": "receive", "price": 120}))
    out = ok(w.bia.post(f"/api/team/grants/{g}/expenses", data={"date": day(0), "description": "Passagem", "value": 300, "category": "travel"}), 201)
    assert left() == {"spent": 420, "promised": 0, "left": 1080} and len(out["rows"]) == 2
    assert next(x for x in out["lines"] if x["category"] == "travel")["left"] == 200
    assert w.marcos.delete(f"/api/team/grants/{g}").status_code == 409
    assert ok(w.boss.get("/api/home/overview"))[0]["funds_left"] == 1080


def test_home_for_each_person(w):
    h = ok(w.joao.get("/api/home"))
    assert not h["staff"] and not h["advises"] and not h["coordinates"] and ok(w.joao.get("/api/home/staff")) == []
    assert ok(w.joao.get("/api/home/overview")) == []
    assert ok(w.marcos.get("/api/home"))["staff"] and ok(w.marcos.get("/api/home/staff"))[0]["waiting"]["bookings"] == 0

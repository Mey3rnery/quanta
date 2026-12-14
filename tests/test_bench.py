"""The bench: stock that follows what the notebook says, and waste bottles."""
import pytest

from quanta.inventory.usage import convert, uses_in
from test_inventory import lab  # noqa: F401  (fixture)


def test_units():
    assert convert(250, "mg", "g") == pytest.approx(0.25) and convert(0.5, "L", "mL") == pytest.approx(500)
    assert convert(0.1, "mol", "g", 58.44) == pytest.approx(5.844) and convert(0.1, "mol", "g") is None
    assert convert(1, "g", "mL") is None and convert(2, "un", "un") == 2 and convert(5, "μL", "mL") == pytest.approx(0.005)
    assert uses_in("[@A · 2,5 µL](/inventory/5?usou=2.5,%C2%B5L,ab12cd) e [@B](/inventory/6)") == {"ab12cd": (5, 2.5, "µL")}


@pytest.fixture
def bench(lab):  # noqa: F811
    tec, lid = lab["tec"], lab["lab"]["id"]

    class B:
        aluno, outro, staff = lab["aluno"], lab["outro"], tec

        def item(self, name, **k):
            r = tec.post("/api/inventory/items", json={"lab_id": lid, "name": name, "quantity": 100, "unit": "g", **k})
            assert r.status_code == 201, r.text
            return r.json()["id"]

        def qty(self, i):
            return tec.get(f"/api/inventory/items/{i}").json()["quantity"]

        def bottle(self, **k):
            r = self.aluno.post("/api/inventory/waste", json={"lab_id": lid, "name": "Orgânicos", "capacity": 5, "unit": "L", **k})
            assert r.status_code == 201, r.text
            return r.json()

        def pour(self, b, who=None, **k):
            return (who or self.aluno).post(f"/api/inventory/items/{b}/waste", json={"amount": 100, "unit": "mL", **k})
    return B()


def use(item, amount, unit, key):
    return f"[@x](/inventory/{item}?usou={amount},{unit},{key})"


def test_stock_follows_the_page(bench):
    b, me = bench, bench.aluno
    salt = b.item("NaCl", molar_mass=58.44)
    page = me.post("/api/entries", json={"title": "Solução", "body": "usei " + use(salt, "2.5", "g", "aaaa1")}).json()
    put = lambda body, who=me, e=page["id"]: who.put(f"/api/entries/{e}", json={"title": "Solução", "body": body})  # noqa: E731
    uses = lambda e=page["id"]: me.get(f"/api/inventory/uses?entry_id={e}").json()  # noqa: E731
    assert b.qty(salt) == 97.5 and uses() == {"aaaa1": {"taken": 2.5, "unit": "g", "problem": ""}}

    put("texto novo " + use(salt, "2.5", "g", "aaaa1"))  # the rest of the page changed: nothing happens to the stock
    assert b.qty(salt) == 97.5
    put(use(salt, "2000", "mg", "aaaa1") + use(salt, "0.1", "mol", "aaaa2"))  # corrected, and one more in mol
    assert b.qty(salt) == pytest.approx(100 - 2 - 5.844)
    moves = me.get(f"/api/inventory/items/{salt}/movements").json()
    assert moves[0]["entry_id"] == page["id"] and b.staff.get(f"/api/inventory/items/{salt}/movements").json()[0]["entry_id"] is None

    # a draft is not a revision yet; a copy of the page doesn't take it again
    me.put(f"/api/entries/{page['id']}/draft", json={"title": "x", "body": use(salt, "50", "g", "aaaa3"), "blocks": "", "base_revision": 3})
    assert b.qty(salt) == pytest.approx(92.156)
    me.delete(f"/api/entries/{page['id']}/draft")
    copy = me.post("/api/entries", json={"title": "cópia", "body": use(salt, "2000", "mg", "aaaa1")}).json()["id"]
    assert b.qty(salt) == pytest.approx(92.156) and uses(copy) == {}

    # more than there is: nothing is taken, and it says why; when there is enough, the next revision takes it
    put(use(salt, "500", "g", "aaaa1"))
    assert b.qty(salt) == 98 and "só há 100 g" in uses()["aaaa1"]["problem"]
    put(use(salt, "1", "mL", "aaaa1"))
    assert b.qty(salt) == 98 and "converter" in uses()["aaaa1"]["problem"]
    put("nada")
    assert b.qty(salt) == 100 and uses() == {}


def test_only_the_lab_takes_from_its_stock(bench):
    b = bench
    salt = b.item("NaCl")
    e = b.outro.post("/api/entries", json={"title": "x", "body": use(salt, "5", "g", "bbbb1")}).json()["id"]
    assert b.qty(salt) == 100 and "só quem é do laboratório" in b.outro.get(f"/api/inventory/uses?entry_id={e}").json()["bbbb1"]["problem"]
    assert b.aluno.get(f"/api/inventory/uses?entry_id={e}").status_code == 404


def test_waste_bottle(bench):
    b = bench
    acetone = b.item("Acetona", unit="mL", formula="C3H6O", hazards=["GHS02", "GHS07"], hazard_statements="H225 H319")
    nitric = b.item("Ácido nítrico", unit="mL", formula="HNO3", hazards=["GHS03", "GHS05"], hazard_statements="H272 H314")
    w = b.bottle()
    assert b.pour(w["id"], item_id=acetone, amount=500).json()["added"]
    r = b.pour(w["id"], item_id=nitric).json()
    assert not r["added"] and "Acetona: inflamável junto de oxidante" in r["warnings"][0] and len(r["bottle"]["contents"]) == 1
    assert any("clorado" in x for x in b.pour(w["id"], name="Clorofórmio").json()["warnings"])
    assert "não cabe" in b.pour(w["id"], name="Etanol", hazards=["GHS02"], amount=4.6, unit="L").json()["warnings"][0]
    r = b.pour(w["id"], item_id=nitric, confirm=True).json()
    out = r["bottle"]
    assert r["added"] and out["quantity"] == pytest.approx(0.6) and out["hazards"] == ["GHS02", "GHS03", "GHS05", "GHS07"]
    assert out["hazard_statements"] == "H225 H272 H314 H319" and out["contents"][1]["warnings"]
    # what it holds also counts for who it can stand next to, and the stock of the product is not touched
    assert b.qty(nitric) == 100
    assert b.outro.post(f"/api/inventory/items/{w['id']}/waste", json={"name": "x", "amount": 1, "unit": "mL"}).status_code == 403
    assert b.pour(acetone, name="x").status_code == 404

    wrong = out["contents"][1]["id"]
    out = b.aluno.delete(f"/api/inventory/waste/{wrong}").json()
    assert out["quantity"] == pytest.approx(0.5) and out["hazards"] == ["GHS02", "GHS07"]
    b.aluno.put(f"/api/inventory/items/{w['id']}/waste/closed", json={"closed": True})
    assert b.pour(w["id"], name="água").status_code == 409
    assert "Acetona" in b.aluno.get("/api/inventory/waste.csv").text
    b.staff.post(f"/api/inventory/items/{w['id']}/movements", json={"kind": "dispose", "amount": 0, "note": "coleta"})
    assert b.aluno.get("/api/inventory/waste").json() == [] and len(b.aluno.get("/api/inventory/waste?collected=true").json()) == 1

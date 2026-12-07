import io
from datetime import date, timedelta

import httpx
import pytest
from conftest import login_as
from sqlalchemy import select

from quanta.core.models import Notification, User
from quanta.inventory.api import cas_valid, check_all


@pytest.mark.parametrize("cas, ok", [
    ("7732-18-5", True),    # water
    ("67-64-1", True),      # acetone
    ("64-17-5", True),      # ethanol
    ("7647-01-0", True),    # HCl
    ("1317-61-9", True),    # Fe3O4
    ("7732-18-4", False),   # wrong check digit
    ("7732185", False),
    ("", False),
])
def test_cas_check_digit(cas, ok):
    assert cas_valid(cas) is ok


@pytest.fixture
def lab(app, admin):
    tec, aluno, outro = (login_as(app, admin, n, "member") for n in ("tec", "aluno", "outro"))
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    lab = admin.post("/api/labs", json={"name": "Materiais", "code": "LMM"}).json()
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids["tec"], "role": "technician"})
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids["aluno"], "role": "member"})
    sala = tec.post("/api/inventory/locations", json={"lab_id": lab["id"], "name": "Sala 104", "kind": "room"}).json()
    arm = tec.post("/api/inventory/locations", json={"lab_id": lab["id"], "name": "Armário de inflamáveis",
                                                    "kind": "cabinet", "parent_id": sala["id"]}).json()
    return {"lab": lab, "tec": tec, "aluno": aluno, "outro": outro, "arm": arm}


def notes(app, username):
    with app.state.sessionmaker() as db:
        uid = db.scalar(select(User.id).where(User.username == username))
        return [n.kind for n in db.scalars(select(Notification).where(Notification.user_id == uid))]


def acetone(lab, **kw):
    return {"lab_id": lab["lab"]["id"], "name": "Acetona P.A.", "cas": "67-64-1", "formula": "C3H6O", "quantity": 1000,
            "unit": "mL", "min_quantity": 200, "location_id": lab["arm"]["id"], "hazards": ["GHS07", "GHS02"],
            "hazard_statements": "H225 H319 H336", "supplier": "Synth", "lot": "A123", **kw}


def test_create_use_restock_and_history(app, lab):
    tec, aluno = lab["tec"], lab["aluno"]
    assert tec.get("/api/inventory/locations").json()[1]["path"] == "Sala 104 › Armário de inflamáveis"
    it = aluno.post("/api/inventory/items", json=acetone(lab)).json()
    assert it["code"] == "LMM-000001" and it["hazards"] == ["GHS02", "GHS07"]
    assert it["location"] == "Sala 104 › Armário de inflamáveis" and it["alerts"] == []
    # use some; can't take more than there is
    it = aluno.post(f"/api/inventory/items/{it['id']}/movements", json={"kind": "use", "amount": 300, "note": "limpeza de substratos"}).json()
    assert it["quantity"] == 700 and it["opened_on"] == str(date.today())
    assert aluno.post(f"/api/inventory/items/{it['id']}/movements", json={"kind": "use", "amount": 701}).status_code == 409
    # going below the minimum alerts the technician once
    aluno.post(f"/api/inventory/items/{it['id']}/movements", json={"kind": "use", "amount": 550})
    aluno.post(f"/api/inventory/items/{it['id']}/movements", json={"kind": "use", "amount": 10})
    assert notes(app, "tec").count("inventory.low") == 1
    it = tec.post(f"/api/inventory/items/{it['id']}/movements", json={"kind": "in", "amount": 1000, "note": "compra NF 991"}).json()
    assert it["quantity"] == 1140 and it["alerts"] == []
    hist = tec.get(f"/api/inventory/items/{it['id']}/movements").json()
    assert [(m["kind"], m["delta"]) for m in hist] == [("in", 1000), ("use", -10), ("use", -550), ("use", -300), ("in", 1000)]
    assert hist[3]["user"] == "aluno" and hist[3]["note"] == "limpeza de substratos"
    # find it by QR code, by CAS, by formula
    assert tec.get("/api/inventory/items/by-code/lmm-000001").json()["id"] == it["id"]
    assert [i["name"] for i in tec.get("/api/inventory/items", params={"q": "67-64"}).json()] == ["Acetona P.A."]


def test_permissions_and_validation(lab):
    aluno, outro, tec = lab["aluno"], lab["outro"], lab["tec"]
    assert outro.post("/api/inventory/items", json=acetone(lab)).status_code == 403  # not in the lab
    assert aluno.post("/api/inventory/items", json=acetone(lab, cas="67-64-2")).status_code == 422
    assert aluno.post("/api/inventory/items", json=acetone(lab, hazards=["GHS99"])).status_code == 422
    assert aluno.post("/api/inventory/locations", json={"lab_id": lab["lab"]["id"], "name": "x"}).status_code == 403
    it = tec.post("/api/inventory/items", json=acetone(lab)).json()
    # a member who isn't the owner can't dispose; staff can
    assert aluno.post(f"/api/inventory/items/{it['id']}/movements", json={"kind": "dispose", "amount": 0}).status_code == 403
    d = tec.post(f"/api/inventory/items/{it['id']}/movements", json={"kind": "dispose", "amount": 0, "note": "resíduo"}).json()
    assert d["status"] == "disposed" and d["quantity"] == 0
    assert tec.get("/api/inventory/items").json() == []  # disposed items hidden by default
    assert len(tec.get("/api/inventory/items", params={"include_inactive": True}).json()) == 1
    # can't delete a location that still holds items
    tec.post("/api/inventory/items", json=acetone(lab, name="Etanol", cas="64-17-5"))
    assert tec.delete(f"/api/inventory/locations/{lab['arm']['id']}").status_code == 409


def test_expiry_alerts_and_samples(app, lab):
    tec, aluno = lab["tec"], lab["aluno"]
    soon = tec.post("/api/inventory/items", json=acetone(lab, name="Padrão LaB6", cas="", expiry_date=str(date.today() + timedelta(days=10)), min_quantity=None)).json()
    old = tec.post("/api/inventory/items", json=acetone(lab, name="Ácido nítrico", cas="7697-37-2", expiry_date=str(date.today() - timedelta(days=3)), min_quantity=None)).json()
    assert soon["alerts"] == ["expiring"] and old["alerts"] == ["expired"]
    with app.state.sessionmaker() as db:
        assert check_all(db) == 2
        assert check_all(db) == 0  # not repeated
    assert sorted(notes(app, "tec")) == ["inventory.expired", "inventory.expiring"]
    s = tec.get("/api/inventory/summary").json()
    assert (s["expiring"], s["expired"]) == (1, 1)
    # a sample made from a reagent keeps its origin; empty samples stay active
    filme = aluno.post("/api/inventory/items", json={"lab_id": lab["lab"]["id"], "kind": "sample", "name": "Filme Fe3O4 #12",
                                                     "quantity": 1, "unit": "un", "parent_id": soon["id"]}).json()
    assert filme["parent"]["name"] == "Padrão LaB6"
    assert aluno.post(f"/api/inventory/items/{filme['id']}/movements", json={"kind": "use", "amount": 1}).json()["status"] == "active"


def test_files_reports_and_controlled(lab):
    tec = lab["tec"]
    it = tec.post("/api/inventory/items", json=acetone(lab, controlled=True)).json()
    r = tec.post(f"/api/inventory/items/{it['id']}/files", files={"file": ("FDS acetona.pdf", io.BytesIO(b"%PDF-1.4 fds"), "application/pdf")})
    f = r.json()["files"][0]
    assert f["filename"] == "FDS acetona.pdf" and f["kind"] == "sds"
    assert tec.get(f"/api/inventory/files/{f['id']}").content == b"%PDF-1.4 fds"
    tec.post(f"/api/inventory/items/{it['id']}/movements", json={"kind": "use", "amount": 100, "note": "síntese sol-gel"})
    csv_all = tec.get("/api/inventory/export.csv").content.decode("utf-8-sig")
    assert "Acetona P.A." in csv_all and "GHS02 GHS07" in csv_all
    rep = tec.get("/api/inventory/controlled.csv", params={"start": str(date.today()), "end": str(date.today())})
    lines = rep.content.decode("utf-8-sig").strip().splitlines()
    assert len(lines) == 3 and "síntese sol-gel" in lines[2] and "-100" in lines[2]


def test_pubchem_lookup(app, lab):
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "pubchem.ncbi.nlm.nih.gov" and "67-64-1" in str(req.url)
        return httpx.Response(200, json={"PropertyTable": {"Properties": [
            {"CID": 180, "Title": "Acetone", "IUPACName": "propan-2-one", "MolecularFormula": "C3H6O", "MolecularWeight": "58.08"}]}})

    app.state.federation_transport = httpx.MockTransport(handler)
    r = lab["tec"].get("/api/inventory/pubchem", params={"q": "67-64-1"}).json()
    assert r == {"cid": 180, "name": "Acetone", "iupac": "propan-2-one", "formula": "C3H6O", "molar_mass": 58.08}
    app.state.federation_transport = httpx.MockTransport(lambda req: httpx.Response(404, json={}))
    assert lab["tec"].get("/api/inventory/pubchem", params={"q": "nada"}).status_code == 404

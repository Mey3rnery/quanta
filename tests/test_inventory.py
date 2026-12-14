import io
import json
from pathlib import Path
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
    ghs = json.loads((Path(__file__).parent / "data" / "pubchem_ghs_acetone.json").read_text())  # real PubChem record

    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "pubchem.ncbi.nlm.nih.gov"
        if "pug_view" in str(req.url):
            assert "/compound/180/" in str(req.url)
            return httpx.Response(200, json=ghs)
        assert "67-64-1" in str(req.url)
        return httpx.Response(200, json={"PropertyTable": {"Properties": [
            {"CID": 180, "Title": "Acetone", "IUPACName": "propan-2-one", "MolecularFormula": "C3H6O", "MolecularWeight": "58.08"}]}})

    app.state.federation_transport = httpx.MockTransport(handler)
    r = lab["tec"].get("/api/inventory/pubchem", params={"q": "67-64-1"}).json()
    assert r == {"cid": 180, "name": "Acetone", "iupac": "propan-2-one", "formula": "C3H6O", "molar_mass": 58.08,
                 "hazards": ["GHS02", "GHS07"], "hazard_statements": "H225 H319 H336", "signal": "Danger",
                 "ghs_source": "Regulation (EC) No 1272/2008 of the European Parliament and of the Council"}
    app.state.federation_transport = httpx.MockTransport(lambda req: httpx.Response(404, json={}))
    assert lab["tec"].get("/api/inventory/pubchem", params={"q": "nada"}).status_code == 404


def test_radioactive_source_decay_and_leak_test(app, lab):
    from quanta.inventory.physics import current_activity

    # Co-60 (T½ = 5.2714 y): after exactly one half-life the activity halves
    ref = date(2020, 1, 1)
    one_half_life = ref + timedelta(days=round(5.2714 * 365.25))
    a = current_activity({"isotope": "Co-60", "activity": 37, "activity_unit": "kBq", "activity_date": str(ref)}, today=one_half_life)
    assert abs(a["value"] - 18.5) < 0.01 and a["unit"] == "kBq"
    # 1 µCi Cs-137 = 37 kBq; ~30 years later ≈ half
    b = current_activity({"isotope": "Cs-137", "activity": 1, "activity_unit": "µCi", "activity_date": "1995-06-01"}, today=date(2025, 6, 1))
    assert abs(b["bq"] - 37000 * 2 ** (-30 / 30.08)) / b["bq"] < 1e-3

    tec = lab["tec"]
    src = tec.post("/api/inventory/items", json={
        "lab_id": lab["lab"]["id"], "kind": "radioactive", "name": "Fonte de calibração Am-241", "quantity": 1, "unit": "un",
        "extra": {"isotope": "Am-241", "activity": 3.7, "activity_unit": "MBq", "activity_date": "2019-03-01",
                  "sealed": True, "serial": "AMS-0042", "license": "CNEN 12345",
                  "leak_test_due": str(date.today() + timedelta(days=10)), "bogus": "dropped"}}).json()
    assert src["extra"]["isotope"] == "Am-241" and "bogus" not in src["extra"]
    assert 3.6 < src["activity"]["value"] < 3.7 and src["alerts"] == ["leak_test_soon"]
    with app.state.sessionmaker() as db:
        assert check_all(db) == 1
    assert "inventory.leak_test_soon" in notes(app, "tec")
    bad = {"lab_id": lab["lab"]["id"], "kind": "radioactive", "name": "x", "extra": {"activity_unit": "furlongs"}}
    assert tec.post("/api/inventory/items", json=bad).status_code == 422
    rep = tec.get("/api/inventory/radioactive.csv").content.decode("utf-8-sig")
    assert "Am-241" in rep and "AMS-0042" in rep and "CNEN 12345" in rep
    assert any(i["isotope"] == "Cs-137" for i in tec.get("/api/inventory/isotopes").json())


def test_materials_and_software_licenses(lab):
    tec = lab["tec"]
    lid = lab["lab"]["id"]
    gd = tec.post("/api/inventory/items", json={"lab_id": lid, "kind": "material", "name": "Gadolínio metálico", "purity": "99.9% (REO)",
                                               "quantity": 25, "unit": "g", "extra": {"composition": "Gd", "form": "ingot"}}).json()
    assert gd["extra"] == {"composition": "Gd", "form": "ingot"} and gd["activity"] is None
    vasp = tec.post("/api/inventory/items", json={"lab_id": lid, "kind": "software", "name": "VASP 6", "quantity": 4, "unit": "un",
                                                 "expiry_date": str(date.today() + timedelta(days=20)),
                                                 "extra": {"version": "6.4.3", "seats": 4, "holders": "grupo de teoria"}}).json()
    assert vasp["alerts"] == ["expiring"] and vasp["extra"]["seats"] == 4
    assert tec.post("/api/inventory/items", json={"lab_id": lid, "kind": "software", "name": "x", "extra": {"seats": "many"}}).status_code == 422


def test_storage_compatibility(lab):
    tec = lab["tec"]
    arm = lab["arm"]["id"]
    other = tec.post("/api/inventory/locations", json={"lab_id": lab["lab"]["id"], "name": "Armário de bases", "kind": "cabinet"}).json()

    def add(name, hazards, h="", loc=arm, formula=""):
        return tec.post("/api/inventory/items", json={"lab_id": lab["lab"]["id"], "name": name, "quantity": 1, "unit": "L",
                                                     "hazards": hazards, "hazard_statements": h, "location_id": loc,
                                                     "formula": formula}).json()

    acetona = add("Acetona P.A.", ["GHS02", "GHS07"], "H225 H319 H336")
    nitrico = add("Ácido nítrico 65%", ["GHS03", "GHS05"], "H272 H314", formula="HNO3")
    naoh = add("Hidróxido de sódio", ["GHS05"], "H314", formula="NaOH")
    add("Cloreto de sódio", [], loc=arm)
    got = tec.get("/api/inventory/storage-check").json()
    pairs = {(c["a"]["name"], c["b"]["name"], c["reason"].split(":")[0]) for c in got}
    assert pairs == {("Acetona P.A.", "Ácido nítrico 65%", "inflamável junto de oxidante"),
                     ("Ácido nítrico 65%", "Hidróxido de sódio", "ácido junto de base")}
    assert len(tec.get("/api/inventory/storage-check", params={"item_id": acetona["id"]}).json()) == 1
    # moving the base to its own cabinet solves that conflict
    tec.put(f"/api/inventory/items/{naoh['id']}", json={**naoh, "location_id": other["id"], "owner_id": None, "parent_id": None})
    assert [c["reason"][:10] for c in tec.get("/api/inventory/storage-check").json()] == ["inflamável"]
    assert tec.get("/api/inventory/storage-check", params={"item_id": nitrico["id"]}).json()[0]["b"]["name"] == "Ácido nítrico 65%"


def _sheet(rows) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_import_spreadsheet(lab):
    from datetime import datetime

    tec = lab["tec"]
    raw = _sheet([
        ["Inventário de reagentes - LMM 2026"],
        ["Reagente", "Nº CAS", "Quantidade", "Validade", "Local", "Pictogramas", "Controlado (PF)", "Marca", "Obs."],
        ["Acetona P.A.", "67-64-1", "500 mL", "31/12/2027", "Armário de inflamáveis", "GHS02, GHS07", "sim", "Synth", ""],
        ["Ácido sulfúrico 98%", "7664-93-9", "2,5 L", datetime(2028, 6, 30), "Armário de ácidos", "GHS05", "", "Merck", "frasco novo"],
        ["Etanol absoluto", "64-17-4", 1000, "", "", "", "não", "", ""],
        ["", "", "", "", "", "", "", "", "linha só com observação"],
        ["Sulfato de cobre", "", "dez gramas", "", "", "", "", "", ""],
    ])
    files = {"file": ("estoque.xlsx", raw)}
    lab_id = str(lab["lab"]["id"])
    prev = tec.post("/api/inventory/import", data={"lab_id": lab_id}, files=files).json()
    assert [c["field"] for c in prev["columns"]] == ["name", "cas", "quantity", "expiry_date", "location", "hazards",
                                                     "controlled", "supplier", "notes"]
    assert prev["ok"] == 3 and prev["errors"] == 2 and prev["created"] == 0
    assert prev["new_locations"] == ["Armário de ácidos"]
    acet, acido, etanol = (r["item"] for r in prev["rows"][:3])
    assert (acet["quantity"], acet["unit"], acet["expiry_date"], acet["hazards"]) == (500, "mL", "2027-12-31", ["GHS02", "GHS07"])
    assert (acido["quantity"], acido["unit"], acido["expiry_date"]) == (2.5, "L", "2028-06-30")
    assert etanol["cas"] == "" and "CAS 64-17-4 inválido" in prev["rows"][2]["warnings"][0]
    assert "sem unidade" in prev["rows"][2]["warnings"][1]
    assert [(r["line"], r["error"][:10]) for r in prev["rows"][3:]] == [(6, "sem nome"), (7, "quantidade")]
    assert tec.get("/api/inventory/items").json() == []  # the preview saves nothing

    # the user says "Obs." is not notes but the lot, then imports
    done = tec.post("/api/inventory/import", data={"lab_id": lab_id, "dry_run": "false", "mapping": json.dumps({"8": "lot"})},
                    files=files).json()
    assert done["created"] == 3
    items = {i["name"]: i for i in tec.get("/api/inventory/items").json()}
    assert items["Acetona P.A."]["location"].endswith("Armário de inflamáveis") and items["Acetona P.A."]["controlled"] is True
    assert items["Ácido sulfúrico 98%"]["lot"] == "frasco novo" and items["Ácido sulfúrico 98%"]["location"] == "Armário de ácidos"
    assert tec.get(f"/api/inventory/items/{items['Acetona P.A.']['id']}/movements").json()[0]["note"] == "importado de estoque.xlsx"

    csv_raw = "Nome;Quantidade;Unidade;Validade\nNitrogênio líquido;30;L;\nCloreto de sódio;1,5;kg;01/02/2029\n".encode("cp1252")
    r = tec.post("/api/inventory/import", data={"lab_id": lab_id}, files={"file": ("velho.csv", csv_raw)}).json()
    assert [(x["item"]["name"], x["item"]["quantity"], x["item"]["unit"]) for x in r["rows"]] == [
        ("Nitrogênio líquido", 30, "L"), ("Cloreto de sódio", 1.5, "kg")]
    assert lab["outro"].post("/api/inventory/import", data={"lab_id": lab_id}, files=files).status_code == 403
    assert tec.post("/api/inventory/import", data={"lab_id": lab_id}, files={"file": ("x.pdf", b"%PDF")}).status_code == 422

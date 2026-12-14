import io
import json
import zipfile
from datetime import date, timedelta

import pytest
from docx import Document
from openpyxl import load_workbook

from quanta.budgets import calc, gov


def test_numbers():
    s = calc.summary([10, 11, 12], "auto")
    assert (s["mean"], s["median"], s["lowest"], s["method"], s["value"]) == (11, 11, 10, "mean", 11)
    s = calc.summary([10, 12, 50], "auto")
    assert s["cv"] > 25 and s["method"] == "median" and s["value"] == 12
    assert calc.summary([10, 12, 50], "lowest")["value"] == 10
    assert calc.summary([], "auto")["value"] is None
    assert calc.far([10, 12, 50]) == ["", "", "high"] and calc.far([10, 100]) == ["", ""]
    assert calc.cnpj_valid("32.479.123/0001-43") and not calc.cnpj_valid("32.479.123/0001-44") and not calc.cnpj_valid("00000000000000")


def test_a_pasted_list():
    got = calc.read_list("Item\tQuantidade\tUnidade\nAcetona PA 1 L\t10\tL\n\n5 un Béquer 250 mL\n- 2x agitador magnético\n3,5 kg de cloreto de sódio\nLuva nitrílica M\n")
    assert [(r["name"], r["quantity"], r["unit"]) for r in got] == [
        ("Acetona PA 1 L", 10, "L"), ("Béquer 250 mL", 5, "un"), ("agitador magnético", 2, "un"), ("cloreto de sódio", 3.5, "kg"), ("Luva nitrílica M", 1, "un")]


@pytest.fixture
def official(monkeypatch):
    """The government's answers, as they came on 13/12/2026 (shortened)."""
    recent = str(date.today() - timedelta(days=40))

    def fetch(client, path, **q):
        rows = []
        if "PdmMaterial" in path:
            rows = [{"codigoPdm": 848, "nomePdm": "ACETONA", "nomeClasse": "PRODUTOS QUÍMICOS", "statusPdm": True},
                    {"codigoPdm": 490, "nomePdm": "BALANÇA ANALÍTICA", "nomeClasse": "INSTRUMENTOS", "statusPdm": True}]
        elif "consultarMaterial" in path:
            rows = [{"idCompra": 7810, "idCompraItem": f"78{n}", "dataCompra": recent, "precoUnitario": v, "codigoItemCatalogo": 436025, "quantidade": 20.0, "nomeUnidadeFornecimento": "LITRO",
                     "capacidadeUnidadeFornecimento": 0, "nomeFornecedor": "MARCOM LTDA", "niFornecedor": "07280674000136", "marca": "X", "nomeUasg": "COMANDO", "estado": "RJ", "descricaoItem": "Acetona"}
                    for n, v in enumerate((20.0, 22.0, 24.0))]
        elif "ARPItem" in path and q["dataVigenciaInicialMax"] == str(date.today()):
            rows = [{"numeroAtaRegistroPreco": "00038/2026", "numeroItem": "1", "codigoItem": 1, "descricaoItem": "ACETONA, PA", "nomePdm": "ACETONA", "dataVigenciaFinal": str(date.today() + timedelta(days=9)),
                     "valorUnitario": 19.0, "quantidadeHomologadaVencedor": 30, "quantidadeEmpenhada": 5, "nomeRazaoSocialFornecedor": "ALPINE", "niFornecedor": "1", "numeroControlePncpAta": "a"}]
        return {"resultado": rows, "paginasRestantes": 0}

    monkeypatch.setattr(gov, "fetch", fetch)
    gov._kinds.clear()
    gov._atas.clear()
    yield
    gov._kinds.clear()
    gov._atas.clear()


def test_the_whole_way(admin, member, official):
    lab = admin.post("/api/labs", json={"name": "Química", "code": "LQ"}).json()["id"]
    b = admin.post("/api/budgets", json={"lab_id": lab, "title": "Reagentes 2027"}).json()
    assert member.get(f"/api/budgets/{b['id']}").status_code == 404
    assert admin.get(f"/api/budgets/{b['id']}/paper/survey.docx").status_code == 422
    admin.post("/api/inventory/items", json={"lab_id": lab, "kind": "chemical", "name": "Acetona PA", "quantity": 1, "unit": "L", "min_quantity": 2})
    b = admin.post(f"/api/budgets/{b['id']}/items", json={"text": "10 L acetona\n2 béquer", "low_stock": True}).json()
    assert [i["name"] for i in b["items"]] == ["acetona", "béquer", "Acetona PA"]
    i = b["items"][0]
    assert i["stock"][0]["name"] == "Acetona PA" and i["missing"] == ["prices"]

    assert admin.get("/api/budgets/catalog", params={"q": "balanças analiticas"}).json()[0]["code"] == 490
    assert admin.get("/api/budgets/atas", params={"q": "acetona"}).json()[0]["price"] == 19
    rows = admin.get("/api/budgets/paid", params={"code": 436025}).json()
    assert len(rows) == 3 and rows[0]["pack"] == "LITRO" and "raw" not in rows[0]
    b = admin.post(f"/api/budgets/items/{i['id']}/official", json={"code": 436025, "ids": ["780", "781", "782"]}).json()
    i = b["items"][0]
    assert i["missing"] == [] and i["stats"]["value"] == 22 and i["total"] == 220 and i["catmat"] == 436025
    record = admin.get(f"/api/budgets/prices/{i['prices'][0]['id']}/file").json()
    assert record["registro"]["precoUnitario"] == 20 and record["consulta"].startswith("https://dadosabertos.compras.gov.br")
    b = admin.post(f"/api/budgets/items/{i['id']}/official", json={"code": 436025, "ids": ["780"]}).json()
    assert len(b["items"][0]["prices"]) == 3  # never the same purchase twice

    form = {"kind": "supplier", "supplier": "=Loja & Cia <x>", "price": "90", "day": str(date.today() - timedelta(days=200)), "cnpj": "32.479.123/0001-43"}
    url = f"/api/budgets/items/{i['id']}/prices"
    assert admin.post(url, data={**form, "cnpj": "32.479.123/0001-44"}).status_code == 422
    assert admin.post(url, data={**form, "url": "javascript:alert(1)"}).status_code == 422
    i = admin.post(url, data=form, files={"file": ("proposta.pdf", b"%PDF-1.4", "application/pdf")}).json()["items"][0]
    p = i["prices"][-1]
    assert p["old"] and p["far"] == "high" and i["missing"] == ["old", "reason"] and i["stats"]["method"] == "median"
    i = admin.put(f"/api/budgets/prices/{p['id']}", json={"left_out": "muito acima dos demais"}).json()["items"][0]
    assert i["missing"] == [] and i["stats"]["value"] == 22

    words = Document(io.BytesIO(admin.get(f"/api/budgets/{b['id']}/paper/survey.docx").content))
    text = "\n".join(x.text for x in words.paragraphs) + "\n".join(c.text for t in words.tables for r in t.rows for c in r.cells)
    assert "muito acima dos demais" in text and "R$ 220,00" in text and "coeficiente de variação" in text
    ask = Document(io.BytesIO(admin.get(f"/api/budgets/{b['id']}/paper/request.docx").content))
    assert "R$ 22" not in "\n".join(c.text for t in ask.tables for r in t.rows for c in r.cells) and any("32.479.123/0001-43" in x.text for x in ask.paragraphs)
    ws = load_workbook(io.BytesIO(admin.get(f"/api/budgets/{b['id']}/paper/survey.xlsx").content))["Preços"]
    assert ws["D5"].value == "'=Loja & Cia <x>"
    names = zipfile.ZipFile(io.BytesIO(admin.get(f"/api/budgets/{b['id']}/paper/proofs.zip").content)).namelist()
    assert "comprovantes/item-01/04-proposta.pdf" in names and len([n for n in names if n.endswith(".json")]) == 3

    i = admin.post(f"/api/budgets/items/{i['id']}/buy").json()["items"][0]
    o = admin.get(f"/api/inventory/orders/{i['order_id']}").json()
    assert o["price"] == 220 and o["packages"] == 10 and [q["price"] for q in o["quotes"]] == [200, 220, 240]
    assert admin.post(f"/api/budgets/items/{i['id']}/buy").status_code == 409
    assert admin.delete(f"/api/budgets/{b['id']}").status_code == 204
    assert json.loads(admin.get("/api/budgets").text) == []


def test_the_site_is_away(admin, monkeypatch):
    def away(*a, **k):
        raise gov.Away("o Compras.gov.br não respondeu")

    monkeypatch.setattr(gov, "fetch", away)
    gov._kinds.clear()
    r = admin.get("/api/budgets/catalog", params={"q": "acetona"})
    assert r.status_code == 503 and "não respondeu" in r.json()["detail"]

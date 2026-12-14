"""Suppliers, asking them for prices by e-mail and reading what they answer."""

import dataclasses
import email
import imaplib
import io
import smtplib
import zipfile
from datetime import date, timedelta
from email import policy
from email.message import EmailMessage

import httpx
import pytest
from docx import Document
from test_mail import greenmail  # noqa: F401

from quanta.budgets import proposal, suppliers
from quanta.budgets.models import QuoteRequest
from quanta.research import reminders

TODAY = date(2026, 12, 13)
ITEMS = [{"id": 1, "name": "Acetona PA 1 L", "quantity": 10.0}, {"id": 2, "name": "Béquer de vidro 250 mL", "quantity": 5.0}, {"id": 3, "name": "Luva nitrílica M", "quantity": 2.0}]
TEXT = """QUÍMICA CAPIXABA LTDA        CNPJ: 07.280.674/0001-36
Cliente: Universidade Federal do Espírito Santo  CNPJ 32.479.123/0001-43
Telefone (27) 3333-4444   vendas@capixaba.com.br
Item  Descrição                     Qtd   Unit.      Total
1     ACETONA P.A. frasco 1 L       10    R$ 1.021,50   R$ 10.215,00
2     Béquer vidro borossilicato
      graduado 250 mL               5     18,90      94,50
3     Luva de látex                 2     30,00      60,00
Valor total da proposta: R$ 10.309,50
Validade da proposta: 60 (sessenta) dias
Vitória, 10 de dezembro de 2026
"""


def test_reading_a_proposal():
    r = proposal.read(TEXT, ITEMS, TODAY, ("32479123000143",))
    assert r["cnpj"] == "07280674000136" and r["day"] == date(2026, 12, 10) and r["valid"] == date(2027, 2, 8)
    assert r["total"] == 10309.5 and r["phone"] == "(27) 3333-4444" and r["email"] == "vendas@capixaba.com.br"
    assert r["prices"] == {1: 1021.5, 2: 18.9}  # gloves of another kind are not guessed
    nothing = proposal.read("", ITEMS, TODAY)
    assert not nothing["read"] and nothing["prices"] == {} and nothing["total"] is None
    # a line that doesn't close is not a price
    assert proposal.read("Acetona PA 1 L  10  20,00  190,00", ITEMS, TODAY)["prices"] == {}
    d = Document()
    t = d.add_table(rows=1, cols=4)
    for c, v in zip(t.rows[0].cells, ("Acetona PA", "10", "20,00", "200,00"), strict=True):
        c.text = v
    out = io.BytesIO()
    d.save(out)
    assert proposal.read(proposal.text_of(out.getvalue(), "p.docx"), ITEMS, TODAY)["prices"] == {1: 20.0}
    assert proposal.text_of(b"%PDF-1.4 broken", "x.pdf") == "" and proposal.text_of(b"\x89PNG", "x.png") == ""


def test_the_register(admin, member, guest, monkeypatch):
    s = {"name": "Capixaba", "cnpj": "07.280.674/0001-36", "email": "vendas@capixaba.com.br", "site": "capixaba.com.br", "sells": "reagentes"}
    sid = member.post("/api/suppliers", json=s).json()["id"]
    assert member.post("/api/suppliers", json=s).status_code == 409 and guest.post("/api/suppliers", json={"name": "x"}).status_code == 403
    for bad in ({"cnpj": "07280674000137"}, {"email": "a b@c.d"}, {"email": "a@b.c, d@e.f"}, {"email": "sem arroba"}):
        assert member.post("/api/suppliers", json={"name": "x", **bad}).status_code == 422
    member.post("/api/suppliers", json={"name": "Alfa"})
    assert [x["name"] for x in member.get("/api/suppliers").json()] == ["Alfa", "Capixaba"]
    member.put(f"/api/suppliers/{sid}/star", json={"on": True})
    r = member.get("/api/suppliers").json()[0]
    assert r["name"] == "Capixaba" and r["star"] and r["site"] == "https://capixaba.com.br" and r["cnpj"] == "07280674000136"
    assert not admin.get("/api/suppliers").json()[1]["star"]
    assert member.put(f"/api/suppliers/{sid}", json={**s, "phone": "27"}).status_code == 204
    assert member.delete(f"/api/suppliers/{sid}").status_code == 204 and len(member.get("/api/suppliers").json()) == 1

    real = {"razao_social": "QUIMICA LTDA", "nome_fantasia": "", "descricao_tipo_de_logradouro": "RUA", "logradouro": "DAS FLORES", "numero": "10", "complemento": "", "bairro": "CENTRO", "municipio": "VITORIA", "uf": "ES",
            "cep": "29075010", "ddd_telefone_1": "2733334444", "email": None, "descricao_situacao_cadastral": "ATIVA", "cnae_fiscal_descricao": "Comércio de reagentes"}
    monkeypatch.setattr(suppliers.httpx, "get", lambda url, **k: httpx.Response(200, json=real, request=httpx.Request("GET", url)))
    r = member.get("/api/suppliers/cnpj/07280674000136").json()
    assert r["name"] == "QUIMICA LTDA" and r["phone"] == "(27) 3333-4444" and r["address"] == "Rua Das Flores, 10, Centro, Vitoria – ES, CEP 29075-010"
    assert member.get("/api/suppliers/cnpj/1").status_code == 422
    monkeypatch.setattr(suppliers.httpx, "get", lambda url, **k: (_ for _ in ()).throw(httpx.ConnectError("x")))
    assert member.get("/api/suppliers/cnpj/07280674000136").status_code == 503


@pytest.fixture
def shop(admin, member):
    lab = admin.post("/api/labs", json={"name": "Química", "code": "LQ"}).json()["id"]
    b = admin.post("/api/budgets", json={"lab_id": lab, "title": "Reagentes 2027"}).json()["id"]
    items = admin.post(f"/api/budgets/{b}/items", json={"text": "10 un Acetona PA 1 L\n5 un Béquer de vidro 250 mL\n2 un Luva nitrílica M"}).json()["items"]
    ids = [admin.post("/api/suppliers", json={"name": n, "email": m}).json()["id"] for n, m in (("Capixaba", "vendas@capixaba.test"), ("Alfa", "alfa@alfa.test"), ("Beta", ""))]
    return b, [i["id"] for i in items], ids


def test_asked_outside_and_typed_in(app, admin, member, shop):
    b, items, (one, two, three) = shop
    url = f"/api/budgets/{b}/requests"
    assert member.post(url, json={"suppliers": [{"id": one}], "how": "other"}).status_code == 404  # not of this lab
    r = admin.post(url, json={"suppliers": [{"id": one, "reason": "revenda"}], "subject": "x", "body": "y"})
    assert r.status_code == 409 and "conecte o seu e-mail" in r.json()["detail"]
    past = str(date.today() - timedelta(days=2))
    assert admin.post(url, json={"suppliers": [{"id": one}], "how": "other", "due": past}).status_code == 422
    r = admin.post(url, json={"suppliers": [{"id": one, "reason": "revenda"}, {"id": three}], "how": "other", "item_ids": items[:2]})
    assert r.status_code == 201 and r.json()["failed"] == [], r.text
    a, c = r.json()["requests"]
    assert a["missing"] == [] and c["missing"] == ["reason"] and a["item_ids"] == items[:2] and a["state"] == "waiting"
    assert admin.post(url, json={"suppliers": [{"id": one}], "how": "other"}).status_code == 409  # still waiting

    r = admin.post(f"/api/budgets/requests/{a['id']}/file", files={"file": ("proposta.txt", TEXT.encode(), "text/plain")}).json()
    assert r["found"]["prices"] == {str(items[0]): 1021.5, str(items[1]): 18.9}
    day = str(date.today() - timedelta(days=3))
    p = {"cnpj": "07.280.674/0001-36", "day": day, "valid": str(date.today() + timedelta(days=30)), "person": "Rui Lima", "total": 10309.5, "prices": {str(items[0]): 1021.5, str(items[1]): 18.9}}
    put = f"/api/budgets/requests/{a['id']}/proposal"
    assert admin.put(put, json={**p, "cnpj": "1"}).status_code == 422 and admin.put(put, json={**p, "prices": {"999": 1}}).status_code == 409
    out = admin.put(put, json=p).json()
    a = out["requests"][0]
    assert a["state"] == "answered" and a["total"] == 10309.5 and a["missing"] == ["phone", "address"]
    price = out["items"][0]["prices"][0]
    assert (price["kind"], price["price"], price["reason"], price["cnpj"], price["filename"]) == ("supplier", 1021.5, "revenda", "07280674000136", "proposta.txt")
    assert next(s for s in admin.get("/api/suppliers").json() if s["id"] == one)["contact"] == "Rui Lima"  # learned
    # written again: replaced, not doubled; a price taken away goes away; the sum no longer closes
    a = (out := admin.put(put, json={**p, "prices": {str(items[0]): 1000}}).json())["requests"][0]
    assert len(out["items"][0]["prices"]) == 1 and out["items"][1]["prices"] == [] and {"sum", "items"} <= set(a["missing"])
    assert admin.put(f"/api/budgets/requests/{a['id']}", json={"state": "declined"}).status_code == 409
    out = admin.put(f"/api/budgets/requests/{c['id']}", json={"state": "declined", "reason": "indicação"}).json()
    assert out["requests"][1]["state"] == "declined"

    d = Document(io.BytesIO(admin.get(f"/api/budgets/{b}/paper/survey.docx").content))
    cells = [x.text for t in d.tables for row in t.rows for x in row.cells]
    assert any(x.startswith("Apresentou proposta") for x in cells) and any(x.startswith("Respondeu que não fornece") for x in cells)
    z = zipfile.ZipFile(io.BytesIO(admin.get(f"/api/budgets/{b}/paper/proofs.zip").content))
    assert "fornecedores/01-Capixaba/proposta-proposta.txt" in z.namelist()
    out = admin.delete(f"/api/budgets/requests/{a['id']}").json()
    assert len(out["requests"]) == 1 and out["items"][0]["prices"] == []
    assert admin.delete(f"/api/budgets/{b}").status_code == 204


def test_asked_by_mail(app, admin, shop, greenmail):  # noqa: F811
    app.state.settings = dataclasses.replace(app.state.settings, mail_allow_private_hosts=True)
    b, items, (one, two, three) = shop
    gm, me = greenmail, "compras@lab.test"
    acc = {"email": me, "display_name": "Ana", "password": "x", "imap_host": "127.0.0.1", "imap_port": gm["imap"], "imap_security": "none", "smtp_host": "127.0.0.1", "smtp_port": gm["smtp"], "smtp_security": "none", "save_sent": False}
    assert admin.put("/api/mail/account", json=acc).status_code == 200
    text = admin.get(f"/api/budgets/{b}/letter").json()
    assert text["from"] == me and "{prazo}" in text["body"]
    url = f"/api/budgets/{b}/requests"
    ask = {"subject": text["subject"], "body": text["body"], "due": text["due"], "item_ids": items[:2]}
    r = admin.post(url, json={**ask, "suppliers": [{"id": one}, {"id": three}]})
    assert r.status_code == 422 and "Beta" in r.json()["detail"]
    r = admin.post(url, json={**ask, "suppliers": [{"id": one, "reason": "revenda"}, {"id": two, "reason": "já atendeu"}]})
    assert r.status_code == 201 and len(r.json()["requests"]) == 2, r.text

    c = imaplib.IMAP4("127.0.0.1", gm["imap"])
    c.login("vendas@capixaba.test", "x")
    c.select("INBOX")
    raw = c.fetch(b"1", "(RFC822)")[1][0][1]
    c.logout()
    got = email.message_from_bytes(raw, policy=policy.default)
    assert got["To"] == "vendas@capixaba.test" and "alfa" not in raw.decode(errors="replace").lower()  # nobody sees who else was asked
    due = date.fromisoformat(text["due"])
    assert f"{due:%d/%m/%Y}" in got.get_body(("plain",)).get_content()
    cells = [x.text for t in Document(io.BytesIO(next(got.iter_attachments()).get_content())).tables for row in t.rows for x in row.cells]
    assert any("Acetona" in x for x in cells) and not any("Luva" in x for x in cells)

    assert admin.post(f"{url}/check").json()["new"] == 0
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["In-Reply-To"], m["Message-ID"] = "Rui <rui@outro.test>", me, "Re: orçamento", got["Message-ID"], "<r1@outro.test>"  # from another address
    m.set_content("Segue a proposta.")
    m.add_attachment(TEXT.encode(), maintype="text", subtype="plain", filename="proposta.txt")
    with smtplib.SMTP("127.0.0.1", gm["smtp"]) as s:
        s.send_message(m)
    out = admin.post(f"{url}/check").json()
    a, other = out["requests"]
    assert out["new"] == 1 and a["reply"]["files"] == [{"index": 0, "filename": "proposta.txt"}] and a["reply"]["from"] == "rui@outro.test" and other["reply"] is None
    assert admin.post(f"{url}/check").json()["new"] == 0 and admin.get("/api/mail/unread").json()["count"] == 1
    r = admin.post(f"/api/budgets/requests/{a['id']}/file", params={"index": 0}).json()
    assert r["filename"] == "proposta.txt" and r["found"]["prices"][str(items[0])] == 1021.5

    r = admin.post(f"/api/budgets/requests/{other['id']}/remind", json={"body": "Conseguiram ver?"})
    assert r.status_code == 200 and r.json()["requests"][1]["reminded_at"]
    assert admin.post(f"/api/budgets/requests/{other['id']}/remind", json={"body": "E aí?"}).status_code == 409
    assert admin.get(f"/api/budgets/requests/{a['id']}/sent").content.startswith(b"From:")
    with app.state.sessionmaker() as db:
        for q in db.query(QuoteRequest):
            q.due = date.today() - timedelta(days=1)
        db.commit()
        assert reminders.run(db, date.today()) == 2 and reminders.run(db, date.today()) == 0
    assert "quote_late" in [n["kind"] for n in admin.get("/api/notifications").json()]

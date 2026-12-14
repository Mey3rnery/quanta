"""The PDF for UFES, FAPES, CAPES or CNPq: three prices, the lowest, the signatures and a page for each proof."""

import base64
import io

from fpdf import FPDF
from PIL import Image, ImageDraw
from pypdf import PdfReader

from test_shops import AMAZON, ML


def shot(text="Loja", size=(1180, 1500)):
    im = Image.new("RGBA", size, "white")
    ImageDraw.Draw(im).rectangle((60, 120, 600, 700), fill="#88aadd")
    ImageDraw.Draw(im).text((640, 200), text, fill="black", font_size=48)
    out = io.BytesIO()
    im.save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


def proposal(pages=2):
    d = FPDF()
    for n in range(pages):
        d.add_page()
        d.set_font("helvetica", size=16)
        d.cell(text=f"PROPOSTA pagina {n + 1}")
    return bytes(d.output())


def test_the_file_to_send(admin, member):
    lab = admin.post("/api/labs", json={"name": "Física", "code": "LF"}).json()["id"]
    b = admin.post("/api/budgets", json={"lab_id": lab, "title": "Impressora 3D"}).json()
    bid, url = b["id"], f"/api/budgets/{b['id']}/paper/send.pdf"
    assert admin.get(url).status_code == 422

    r = admin.post(f"/api/budgets/{bid}/seen", json={"url": "https://www.mercadolivre.com.br/p/1", "html": ML, "shot": shot("R$ 4.292,18")}).json()["budget"]
    i = r["items"][0]["id"]
    assert r["items"][0]["prices"][0]["picture"] is True
    # a broken picture doesn't stop the price; it can come later
    r = admin.post(f"/api/budgets/{bid}/seen", json={"url": "https://www.amazon.com.br/dp/B0", "html": AMAZON, "shot": "bm90IGEgcGljdHVyZQ==", "item": i}).json()["budget"]
    p = r["items"][0]["prices"][1]
    assert p["picture"] is False
    at = f"/api/budgets/prices/{p['id']}/shot"
    assert admin.post(at, json={"url": "https://outra.com/1", "html": AMAZON, "shot": shot()}).status_code == 422
    assert admin.post(at, json={"url": "https://www.amazon.com.br/dp/B0", "html": AMAZON.replace("3.963,69", "3.500,00"), "shot": shot()}).json() == {"ok": False, "now": 3500.0, "budget": None}
    assert member.post(at, json={"url": "https://www.amazon.com.br/dp/B0", "html": AMAZON, "shot": shot()}).status_code == 404
    assert admin.post(at, json={"url": "https://www.amazon.com.br/dp/B0", "html": AMAZON, "shot": shot()}).json()["budget"]["items"][0]["prices"][1]["picture"] is True
    form = {"kind": "supplier", "supplier": "Ção & Cia ™ “Labs” μ", "price": "4500", "day": p["day"], "cnpj": "07280674000136", "reason": "x"}
    admin.post(f"/api/budgets/items/{i}/prices", data=form, files={"file": ("proposta.pdf", proposal(), "application/pdf")})

    what = {"lab_id": lab, "title": "Impressora 3D", "form": {"agency": "fapes", "project": "Filmes finos", "process": "123/2026", "advisor": "Profa. Orientadora", "contact": "Pedro", "purpose": "Peças de bancada"}}
    assert admin.put(f"/api/budgets/{bid}", json=what).status_code == 200
    f = admin.get(url)
    assert f.headers["content-type"] == "application/pdf"
    pages = [x.extract_text() for x in PdfReader(io.BytesIO(f.content)).pages]
    assert len(pages) == 6  # the comparison, three prices and the two pages of the proposal
    one = pages[0]
    assert "FAPES" in one and "Filmes finos" in one and "123/2026" in one and "Profa. Orientadora" in one and "MENOR PREÇO" in one
    assert "Menor preço: ECOM ELETRO, R$ 3.963,69" in one and "CNPJ não informado" in one and "07.280.674/0001-36" in one
    assert "Orçamento 1 de 3" in pages[1] and "PROPOSTA pagina 2" in pages[5]
    assert len(PdfReader(io.BytesIO(f.content)).pages[1].images) == 1

    # UFES estimates by the mean; a broken file of a supplier is only mentioned
    what["form"]["agency"] = "ufes"
    admin.put(f"/api/budgets/{bid}", json=what)
    last = admin.get(f"/api/budgets/{bid}").json()["items"][0]["prices"][2]["id"]
    admin.post(f"/api/budgets/prices/{last}/file", files={"file": ("ruim.pdf", b"%PDF-1.4 nada", "application/pdf")})
    pages = [x.extract_text() for x in PdfReader(io.BytesIO(admin.get(url).content)).pages]
    assert len(pages) == 4 and "Valor estimado (média): R$ 4.251,96" in pages[0] and "ruim.pdf" in pages[3]
    assert admin.post("/api/budgets", json={"lab_id": lab, "title": "Outro"}).json()["form"]["advisor"] == "Profa. Orientadora"


def test_a_long_picture_goes_in_sheets():
    from quanta.budgets.pdf import slices

    im = Image.new("RGB", (1280, 2944), "white")
    ImageDraw.Draw(im).rectangle((100, 1200, 900, 1300), fill="black")
    parts = slices(im, 1.0, 1.4)
    assert [p.width for p in parts] == [1280, 1280] and sum(p.height for p in parts) == 2944 and parts[0].height < 1200
    assert len(slices(im.crop((0, 0, 1280, 1300)), 1.0, 1.4)) == 1


def test_a_long_list_fits(admin):
    lab = admin.post("/api/labs", json={"name": "Física", "code": "LF"}).json()["id"]
    b = admin.post("/api/budgets", json={"lab_id": lab, "title": "Lista"}).json()["id"]
    r = admin.post(f"/api/budgets/{b}/items", json={"text": "\n".join(f"{n} un Reagente número {n} com um nome bem comprido para ocupar a linha" for n in range(1, 13))}).json()
    for i in r["items"]:
        for n in range(3):
            admin.post(f"/api/budgets/items/{i['id']}/prices", data={"kind": "site", "supplier": f"Loja {n} " + "nome " * 20, "price": str(10 + n), "day": b and r["created_at"][:10], "url": "https://loja.com/" + "x" * 400, "about": "coisa " * 100})
    pages = PdfReader(io.BytesIO(admin.get(f"/api/budgets/{b}/paper/send.pdf").content)).pages
    assert len(pages) > 36 and "Coordenador(a) do projeto" in "".join(p.extract_text() for p in pages[:12])

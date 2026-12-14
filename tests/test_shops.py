"""Links to products: what the page says, and whether two offers are the same thing. No store is visited: the pages are made here."""

import httpx
import pytest

from quanta.budgets import compare, page

LD = """<html><head><meta charset="utf-8"><title>Loja</title><script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"BreadcrumbList"},
{"@type":"Product","name":"Acetona PA ACS 1L Synth","brand":{"@type":"Brand","name":"Synth"},"gtin13":"7891234567895","offers":{"@type":"Offer","price":"42.90","priceCurrency":"BRL","availability":"https://schema.org/InStock","seller":{"name":"Lab Vendas"}}}]}
</script></head><body><script>var x="11.111.111/0001-11"</script><footer>Lab Vendas LTDA CNPJ 07.280.674/0001-36</footer></body></html>"""
META = '<html><head><meta property="og:title" content="Agitador magnético 220V"><meta property="product:price:amount" content="1.234,50"><meta property="og:site_name" content="Casa X"></head><body></body></html>'


def test_reading_a_page():
    r = page.read(LD.encode(), "https://www.loja.com.br/p/1")
    assert (r["name"], r["price"], r["brand"], r["ean"], r["seller"], r["cnpj"], r["available"]) == ("Acetona PA ACS 1L Synth", 42.9, "Synth", "7891234567895", "Lab Vendas", "07280674000136", True)
    r = page.read(META.encode(), "https://www.x.com.br/p")
    assert (r["name"], r["price"], r["seller"], r["cnpj"]) == ("Agitador magnético 220V", 1234.5, "Casa X", "")
    assert page.read(b'<p itemprop="price" content="10.00">R$ 10</p><h1 itemprop="name">Luva</h1>', "https://a.com")["price"] == 10
    assert page.read(LD.replace('"BRL"', '"USD"').encode(), "https://a.com")["price"] is None  # never dollars as reais
    agg = '<script type="application/ld+json">[{"@type":["Product"],"name":"A","offers":{"@type":"AggregateOffer","lowPrice":5,"highPrice":9}}]</script>'
    assert page.read(agg.encode(), "https://a.com")["from"] is True
    for bad in (b"", b"\x00\xff", b"<html>", b'<script type="application/ld+json">{bad</script><p>x'):
        assert page.read(bad, "https://a.com")["price"] is None
    assert [page.money(v) for v in (1234.5, "1.234,50", "R$ 1.234", "1234.50", "1,234.50", "", None, 0)] == [1234.5, 1234.5, 1234, 1234.5, 1234.5, None, None, None]


def test_a_link_never_reaches_the_inside(monkeypatch):
    for url in ("http://127.0.0.1/x", "http://localhost/x", "file:///etc/passwd", "http://192.168.0.1/", "http://93.184.216.34:8642/", "nada"):
        with pytest.raises(page.Unreadable):
            page.fetch(url)
    hops = []

    def answer(req):
        hops.append(str(req.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/secret"})
    real = httpx.Client
    monkeypatch.setattr(page.httpx, "Client", lambda **k: real(transport=httpx.MockTransport(answer), **k))
    with pytest.raises(page.Unreadable):
        page.fetch("http://93.184.216.34/")
    assert hops == ["http://93.184.216.34/"]


def test_same_thing_or_not():
    def same(a, b, **kw):
        return compare.same({"name": a, **kw}, {"name": b})
    for a, b in (("Acetona PA 1 L Synth", "Acetona P.A. 1000 mL - Synth"), ("Multímetro digital Minipa ET-2042F", "Minipa ET2042F True RMS"), ("Luva nitrílica M c/ 100", "Luvas nitrílicas M caixa com 100 un")):
        assert same(a, b) == "yes", (a, b)
    for a, b in (("Acetona PA 1L", "Acetona PA 5L"), ("Agitador magnético 110V", "Agitador magnético 220V"), ("Tubo 15 mL c/ 50", "Tubo 15 mL c/ 100"), ("Luva nitrílica M cx 100", "Luva nitrílica G cx 100"), ("Agitador com aquecimento", "Agitador sem aquecimento"),
                 ("Minipa ET-1002", "Minipa ET-2042F"), ("Termopar tipo K 1 m", "Termopar tipo J 1 m"), ("Acetona PA 1 L", "Parafuso sextavado")):
        assert same(a, b) == "no", (a, b)
    assert same("Papel filtro qualitativo 12,5 cm", "Papel filtro quantitativo 12,5 cm") == "doubt"
    assert compare.same({"name": "a", "ean": "0789"}, {"name": "b", "ean": "789"}) == "yes"
    assert compare.per_unit("Cloreto de sódio 500 g", 20) == {"per": "kg", "price": 40} and compare.per_unit("Luva M caixa com 100 unidades", 50) == {"per": "un", "price": 0.5}
    assert compare.per_unit("Caixa com 50 tubos de 15 mL", 25) == {"per": "un", "price": 0.5} and compare.per_unit("Agitador", 10) is None
    assert compare.sizes("Fonte bivolt 5A")["v"] == {127, 220} and compare.sizes("Agitador 110V") == {"v": {127}}


def test_links_in_a_budget(admin, monkeypatch):
    lab = admin.post("/api/labs", json={"name": "Química", "code": "LQ"}).json()["id"]
    b = admin.post("/api/budgets", json={"lab_id": lab, "title": "R"}).json()["id"]
    pages = {"https://a.com/1": LD, "https://b.com/2": LD.replace("Lab Vendas", "Outra").replace("42.90", "45.00").replace("07.280.674/0001-36", ""), "https://c.com/3": "<html><title>x</title><p>oi</p></html>", "https://d.com/4": META}

    def fetch(url, allow_private=False):
        if url not in pages:
            raise page.Unreadable("não abriu")
        return url, pages[url].encode()
    monkeypatch.setattr(page, "fetch", fetch)
    r = admin.post("/api/budgets/page", json={"url": "https://a.com/1"}).json()
    assert r["price"] == 42.9
    assert admin.post("/api/budgets/page", json={"url": "https://z.com/9"}).status_code == 422
    out = admin.post(f"/api/budgets/{b}/links", json={"urls": [*pages, "https://z.com/9"]}).json()
    assert len(out["failed"]) == 2 and [len(i["prices"]) for i in out["items"]] == [2, 1]
    p = out["items"][0]["prices"][0]
    assert p["kind"] == "site" and p["cnpj"] == "07280674000136" and p["filename"] == "pagina-Lab-Vendas.html" and p["per"] == {"per": "L", "price": 42.9} and not p["other"]
    f = admin.get(f"/api/budgets/prices/{p['id']}/file")  # somebody else's page never runs inside Quanta
    assert f.headers["content-disposition"].startswith("attachment") and f.headers["content-type"] == "application/octet-stream" and f.content == LD.encode()
    # the same store twice, and another product
    i = out["items"][0]["id"]
    form = {"kind": "site", "supplier": "Lab Vendas", "price": "90", "day": p["day"], "cnpj": p["cnpj"], "url": "https://a.com/5", "about": "Acetona PA 5 L"}
    item = admin.post(f"/api/budgets/items/{i}/prices", data=form).json()["items"][0]
    assert "twice" in item["missing"] and item["prices"][2]["other"] and item["prices"][2]["per"]["price"] == 18


def test_added_from_the_store_window(admin, member):
    """The app sends the page the person is looking at: nothing is fetched."""
    lab = admin.post("/api/labs", json={"name": "Química", "code": "LQ"}).json()["id"]
    b = admin.post("/api/budgets", json={"lab_id": lab, "title": "R"}).json()["id"]

    def seen(url, html=LD, **kw):
        return admin.post(f"/api/budgets/{b}/seen", json={"url": url, "html": html, **kw})
    r = seen("https://a.com/1?sku=9&utm_source=x#foto").json()
    p = r["budget"]["items"][0]["prices"][0]
    assert r["added"] == {"item": "Acetona PA ACS 1L Synth", "price": 42.9, "seller": "Lab Vendas", "other": False, "out": False, "from": False, "full": None, "unsigned": False, "alike": False}
    assert p["url"] == "https://a.com/1?sku=9" and p["filename"] == "pagina-Lab-Vendas.html"
    assert admin.get(f"/api/budgets/prices/{p['id']}/file").content == LD.encode()
    assert seen("https://a.com/1?sku=9").status_code == 409
    # the same thing in another store falls in the same item; another thing in the chosen item is pointed out
    assert len(seen("https://b.com/1").json()["budget"]["items"][0]["prices"]) == 2
    i = r["budget"]["items"][0]["id"]
    assert seen("https://b.com/5", LD.replace("ACS 1L", "ACS 5L").replace("7891234567895", ""), item=i).json()["added"]["other"] is True
    # without a price it asks, and the typed one counts; the page came as text, whatever charset it claims
    bare = '<html><head><meta charset="iso-8859-1"><title>Béquer 250 mL</title></head><body>oi</body></html>'
    assert seen("https://c.com/2", bare).json() == {"added": None, "name": "Béquer 250 mL", "budget": None}
    last = seen("https://c.com/2", bare, price=12.5).json()["budget"]["items"][-1]
    assert last["name"] == "Béquer 250 mL" and last["prices"][0]["price"] == 12.5 and last["prices"][0]["supplier"] == "c.com"
    assert seen("https://c.com/3", item=99999).status_code == 404 and seen("file:///x").status_code == 422
    assert member.post(f"/api/budgets/{b}/seen", json={"url": "https://a.com/8", "html": LD}).status_code in (403, 404)


ML = """<html><head><script type="application/ld+json">{"@type":"Product","name":"Impressora 3d Bambu Lab A1 Com Ams Lite Combo 4 Cores","offers":{"@type":"Offer","price":4292.18,"priceCurrency":"BRL"}}</script></head><body>
<div class="ui-pdp-seller-summary__header__title"><span>Loja oficial</span><span>Tec Print </span></div><footer>Mercado Livre Brasil Ltda. CNPJ n.º 03.007.331/0001-41</footer></body></html>"""
AMAZON = """<html><head><title>Impressora A1 Combo com AMS : Amazon.com.br: Indústria e Comércio</title></head><body><span id="productTitle"> Impressora 3D Bambu Lab A1 Combo com AMS </span>
<div id="corePrice_feature_div"><span class="a-price"><span class="a-offscreen">R$3.963,69</span><span>R$3.963,69</span></span></div><div id="oneTimePaymentPrice_feature_div">5% off à vista no Pix</div>
em até 12x de R$ 349,09 sem juros (total parcelado R$ 4.188,64) <div id="merchantInfoFeature_feature_div">Vendido por <a id="sellerProfileTriggerId">ECOM ELETRO</a></div><footer>CNPJ 15.436.940/0001-03</footer></body></html>"""


def test_who_really_sells():
    """In a market the CNPJ of the page is of the site. The shapes are those of real pages of 14/12/2026."""
    r = page.read(ML.encode(), "https://www.mercadolivre.com.br/x/p/MLB1")
    assert (r["seller"], r["cnpj"], r["price"], r["full"]) == ("Tec Print", "", 4292.18, None)
    r = page.read(AMAZON.encode(), "https://www.amazon.com.br/dp/B0")
    assert (r["name"], r["seller"], r["cnpj"], r["price"], r["full"]) == ("Impressora 3D Bambu Lab A1 Combo com AMS", "ECOM ELETRO", "", 3963.69, 4188.64)
    own = AMAZON.replace('<a id="sellerProfileTriggerId">ECOM ELETRO</a>', "Amazon.com.br").encode()
    assert page.read(own, "https://www.amazon.com.br/dp/B0")["cnpj"] == "15436940000103"
    r = page.read(ML.replace("ui-pdp", "x").encode(), "https://www.mercadolivre.com.br/x")  # unknown: never the site's CNPJ
    assert r["seller"] == "mercadolivre.com.br" and r["cnpj"] == ""


def test_the_same_printer_three_times(admin, member):
    import io

    from docx import Document
    lab = admin.post("/api/labs", json={"name": "Física", "code": "LF"}).json()["id"]
    b = admin.post("/api/budgets", json={"lab_id": lab, "title": "R"}).json()["id"]

    def seen(url, html, **kw):
        return admin.post(f"/api/budgets/{b}/seen", json={"url": url, "html": html, **kw}).json()
    seen("https://www.mercadolivre.com.br/p/1", ML)
    seen("https://www.mercadolivre.com.br/p/2", ML.replace("Com Ams Lite Combo 4 Cores", "Combo com AMS Lite Multicolorida, de 4 Cores e Nivelamento Automático").replace("Tec Print", "Profit").replace("4292.18", "3933.96"))
    r = seen("https://www.amazon.com.br/dp/B0", AMAZON)
    assert r["added"]["full"] == 4188.64 and r["added"]["unsigned"] and r["added"]["alike"]
    out = r["budget"]
    ids = [i["id"] for i in out["items"]]
    assert len(ids) == 3 and out["alike"] == [ids]
    assert member.post(f"/api/budgets/{b}/merge", json={"ids": ids}).status_code == 404
    out = admin.post(f"/api/budgets/{b}/merge", json={"ids": ids}).json()
    assert out["alike"] == [] and len(out["items"]) == 1
    i = out["items"][0]
    assert i["id"] == ids[0] and [p["supplier"] for p in i["prices"]] == ["Tec Print", "Profit", "ECOM ELETRO"] and i["missing"] == [] and out["total"] == 4063.28
    assert "4.188,64" in i["prices"][2]["about"] and all(p["unsigned"] for p in i["prices"])
    assert admin.post(f"/api/budgets/{b}/merge", json={"ids": ids}).status_code == 404

    # corrected by hand, with the page that was kept to look at
    p = i["prices"][2]["id"]
    assert admin.get(f"/api/budgets/prices/{p}/page").json()["full"] == 4188.64
    assert admin.put(f"/api/budgets/prices/{p}", json={"cnpj": "123"}).status_code == 422
    assert admin.put(f"/api/budgets/prices/{p}", json={"price": 0}).status_code == 422
    q = admin.put(f"/api/budgets/prices/{p}", json={"price": 4188.64, "cnpj": "07280674000136", "supplier": "Ecom", "about": "Impressora A1"}).json()["items"][0]["prices"][2]
    assert (q["price"], q["supplier"], q["unsigned"], bool(q["filename"])) == (4188.64, "Ecom", False, True)
    q = admin.put(f"/api/budgets/prices/{p}", json={"supplier": "amazon.com.br"}).json()["items"][0]["prices"][2]  # the site is not who sells
    assert q["unsigned"]
    doc = Document(io.BytesIO(admin.get(f"/api/budgets/{b}/paper/survey.docx").content))
    cells = [c.text for t in doc.tables for row in t.rows for c in row.cells]
    assert any(c.startswith("Tec Print, em mercadolivre.com.br") for c in cells)

    # and back, when it was another thing
    out = admin.post(f"/api/budgets/prices/{p}/split").json()
    assert [len(x["prices"]) for x in out["items"]] == [2, 1] and out["items"][1]["name"] == "Impressora A1"
    assert admin.post(f"/api/budgets/prices/{p}/split").status_code == 409

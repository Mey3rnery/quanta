import io
import json
import struct
import zipfile
import zlib
from xml.etree import ElementTree

import pytest

from quanta.export.api import tex_engine
from quanta.export.latex import Converter

BODY = r"""## Objetivo

Medir o **efeito Hall** em um filme de *Bi₂Se₃* com $R_H = \frac{1}{ne}$ e o estado $\ket{\psi}$.

$$\pdv{E}{k} = \hbar v_F$$

- [x] limpar a amostra
- [ ] medir a 2 K

| T (K) | ρ (Ω·cm) |
|---|---|
| (2) | 1,2e-4 |
| 300 | 3,4e-4 |

```python
print("50% & $5")
```

Custos: R$ 50 & 20% de desconto_total #1.
"""


def png() -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * 4 for _ in range(4))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def test_markdown_to_latex():
    tex = Converter(lambda url: None).convert(BODY)
    assert r"\subsection*{Objetivo}" in tex
    assert r"\textbf{efeito Hall}" in tex and r"$R_H = \frac{1}{ne}$" in tex and r"$\ket{\psi}$" in tex
    assert "\\[\n\\pdv{E}{k} = \\hbar v_F\n\\]" in tex
    assert r"\item[{[x]}]" in tex and r"\item[{[\phantom{x}]}]" in tex
    assert r"\begin{longtable}{ll}" in tex
    wide = Converter(lambda url: None).convert("| T | Observação |\n|---|---|\n| 2 | " + "texto longo " * 12 + "|")
    assert wide.count("\\linewidth}") == 2  # the text breaks inside the column instead of leaving the page
    assert r"\ensuremath{\rho} (\ensuremath{\Omega}\ensuremath{\cdot}cm)" in tex and r"Bi\textsubscript{2}Se\textsubscript{3}" in tex
    assert 'print("50% & $5")' in tex  # verbatim, untouched
    assert r"R\$ 50 \& 20\% de desconto\_total \#1." in tex  # text escaped, money is not math


@pytest.fixture
def entry(admin):
    p = admin.post("/api/projects", json={"name": "Hall em Bi2Se3", "description": "Transporte"}).json()
    e = admin.post("/api/entries", json={"project_id": p["id"], "title": "Medida Hall 2 K", "body": BODY, "tags": ["hall", "transporte"]}).json()
    att = admin.post(f"/api/entries/{e['id']}/attachments", files={"file": ("curva.png", io.BytesIO(png()), "image/png")}).json()
    body = BODY + f"\n![curva R(T)](/api/attachments/{att['id']})\n"
    admin.put(f"/api/entries/{e['id']}", json={"title": "Medida Hall 2 K", "body": body, "tags": ["hall", "transporte"]})
    return {"project": p, "entry": e, "att": att}


def test_entry_exports(admin, entry):
    eid = entry["entry"]["id"]
    md = admin.get(f"/api/export/entries/{eid}.md")
    assert md.status_code == 200 and md.text.startswith("---\ntitle: \"Medida Hall 2 K\"") and "revision: 2" in md.text
    tex = admin.get(f"/api/export/entries/{eid}.tex").text
    assert r"\title{Medida Hall 2 K}" in tex and rf"\includegraphics" in tex and f"att{entry['att']['id']}.png" in tex
    assert r"\providecommand{\ket}[1]" in tex
    z = zipfile.ZipFile(io.BytesIO(admin.get(f"/api/export/entries/{eid}.zip").content))
    names = z.namelist()
    assert any(n.endswith("anexos/curva.png") for n in names) and any(n.endswith(".tex") for n in names)
    integ = json.loads(z.read(next(n for n in names if n.endswith("integridade.json"))))
    assert integ["chain_ok"] and len(integ["revisions"]) == 2 and integ["attachments"][0]["present"]


def test_eln_ro_crate(admin, entry):
    r = admin.get(f"/api/export/projects/{entry['project']['id']}.eln")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    meta = json.loads(z.read("Hall_em_Bi2Se3/ro-crate-metadata.json"))
    g = {n["@id"]: n for n in meta["@graph"]}
    assert g["ro-crate-metadata.json"]["conformsTo"]["@id"] == "https://w3id.org/ro/crate/1.1"
    root = g["./"]
    # the project page itself comes first (it has text), then the pages inside it
    assert [g[p["@id"]]["name"] for p in root["hasPart"]] == ["Hall em Bi2Se3", "Medida Hall 2 K"]
    folder = root["hasPart"][1]["@id"]
    assert g[folder]["name"] == "Medida Hall 2 K" and g[folder]["keywords"] == "hall, transporte"
    files = [g[p["@id"]] for p in g[folder]["hasPart"]]
    assert {f["name"] for f in files} == {"entry.md", "curva.png"}
    for f in files:  # every file listed in the crate is in the zip
        assert f"Hall_em_Bi2Se3/{f['@id']}" in z.namelist()


def test_forbidden_latex_is_refused(admin, entry):
    p = entry["project"]
    e = admin.post("/api/entries", json={"project_id": p["id"], "title": "x", "body": r"Olha: $\input{/etc/passwd}$"}).json()
    r = admin.get(f"/api/export/entries/{e['id']}.tex")
    assert r.status_code == 422 and "input" in r.json()["detail"]


@pytest.mark.skipif(tex_engine() is None, reason="no LaTeX on this machine")
def test_pdf_compiles(admin, entry):
    r = admin.get(f"/api/export/entries/{entry['entry']['id']}.pdf")
    assert r.status_code == 200, r.text
    assert r.content.startswith(b"%PDF")
    proj = admin.get(f"/api/export/projects/{entry['project']['id']}.pdf")
    assert proj.status_code == 200 and proj.content.startswith(b"%PDF")


def stroke(pts) -> dict:
    """As frontend/src/ink/sheet.ts saves it: tenths of px and hundredths of pressure, relative to the point before."""
    d, last = [], (0, 0, 0)
    for x, y, p in pts:
        q = (round(x * 10), round(y * 10), round(p * 100))
        d += [a - b for a, b in zip(q, last)]
        last = q
    return {"c": "#1c2a6b", "s": 2.4, "a": 0.4, "d": " ".join(map(str, d))}


def test_handwriting_becomes_a_vector_drawing():
    import numpy as np
    from pypdf import PdfReader

    from quanta.export import ink

    wave = [(50 + i * 4, 100 + 30 * np.sin(i / 6), 0.5) for i in range(80)]
    line = ink.smooth(ink.read(json.dumps([stroke(wave)]))[0]["pts"], 0.4)
    assert np.allclose(line[[0, -1], :2], [wave[0][:2], wave[-1][:2]], atol=0.06)  # the ends stay where the pen was
    assert max(abs(y - 100 - 30 * np.sin((x - 50) / 24)) for x, y, _ in line) < 1
    one = ink.drawing(json.dumps([stroke(wave), stroke([(5, 5, 0.3)])]), 340, "grid", png())
    letter = stroke([(9, 500 + i, 0.5) for i in range(30)])  # right where the first cut would be
    tall = ink.drawing(json.dumps([stroke(wave), letter, stroke([(5, 1400, 0.3)])]), 3000, "ruled")
    assert len(one) == 1 and [float(PdfReader(io.BytesIO(x)).pages[0].mediabox.height) for x in tall] == [476, 510, 444]
    for pdf in one + tall:
        assert PdfReader(io.BytesIO(pdf), strict=True).pages[0].mediabox.width == 800
    assert ink.read("lixo") == [] and ink.read('[{"c":"#000"}]') == []


def test_handwriting_goes_to_the_exports(admin):
    up = lambda name, data, kind: admin.post("/api/notebook-files", files={"file": (name, data, kind)}).json()  # noqa: E731
    photo = up("foto.png", png(), "image/png")
    pen = json.dumps([stroke([(50 + i, 60, 0.5) for i in range(40)])])
    blocks = [{"id": "a", "type": "sketch", "props": {"ink": pen, "height": 340, "paper": "dots", "bg": photo["url"]}, "children": []}]
    page = admin.post("/api/entries", json={"title": "Esquema", "blocks": json.dumps(blocks),
                                            "body": f"Antes\n\n✏️ Desenho à mão\n\nDepois\n\n![foto]({photo['url']})"}).json()["id"]
    tex = admin.get(f"/api/export/entries/{page}.tex").text
    assert tex.index("Antes") < tex.index(f"desenho{page}-1-1.pdf") < tex.index("Depois") < tex.index(f"img{photo['id']}.png")
    names = zipfile.ZipFile(io.BytesIO(admin.get(f"/api/export/entries/{page}.zip").content)).namelist()
    assert f"Esquema/desenho{page}-1-1.pdf" in names and f"Esquema/img{photo['id']}.png" in names

    # the other formats get the drawing too: inside the .md, as a file in the .zip and in the .eln
    md = admin.get(f"/api/export/entries/{page}.md").text
    assert md.index("Antes") < md.index("![desenho 1](data:image/svg+xml;base64,") < md.index("Depois") and "✏️" not in md
    z = zipfile.ZipFile(io.BytesIO(admin.get(f"/api/export/pages/{page}.eln").content))
    svg = z.read(next(n for n in z.namelist() if n.endswith("desenho-1.svg"))).decode()
    assert ElementTree.fromstring(svg).tag.endswith("svg") and "data:image/jpeg" in svg and "<path" in svg
    assert "![desenho 1](desenho-1.svg)" in z.read(next(n for n in z.namelist() if n.endswith("entry.md"))).decode()

    sheet = up("folha.json", pen.encode(), "application/json")
    leaf = lambda i, **p: {"id": f"s{i}", "type": "sheet", "props": {"paper": "ruled", **p}, "children": []}  # noqa: E731
    book = [leaf(1, src=sheet["url"], sha=sheet["sha256"], title="Forno"),
            leaf(2, ink=pen, links=[{"kind": "entry", "id": page, "label": "Esquema_1", "x": 1, "y": 1}])]
    bid = admin.post("/api/entries", json={"title": "Caderno", "blocks": json.dumps(book), "body": "## ✏️ Folha 1: Forno"}).json()["id"]
    tex = admin.get(f"/api/export/entries/{bid}.tex").text
    assert f"folha{bid}-1-1.pdf" in tex and f"folha{bid}-2-1.pdf" in tex and r"Esquema\_1" in tex and "Forno" in tex
    md = admin.get(f"/api/export/entries/{bid}.md").text
    assert md.index("## ✏️ Folha 1") < md.index("![folha 1]") < md.index("![folha 2]")
    if tex_engine():
        from pypdf import PdfReader
        for eid, pages in ((page, 2), (bid, 2)):
            r = admin.get(f"/api/export/entries/{eid}.pdf")
            assert r.status_code == 200, r.text
            assert len(PdfReader(io.BytesIO(r.content)).pages) == pages

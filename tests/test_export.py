import io
import json
import struct
import zipfile
import zlib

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
    assert r"\ensuremath{\rho} (\ensuremath{\Omega}\ensuremath{\cdot}cm)" in tex and r"Bi\textsubscript{2}Se\textsubscript{3}" in tex
    assert 'print("50% & $5")' in tex  # verbatim, untouched
    assert r"R\$ 50 \& 20\% de desconto\_total \#1." in tex  # text escaped, money is not math


@pytest.fixture
def entry(admin):
    p = admin.post("/api/projects", json={"name": "Hall em Bi2Se3", "kind": "experimental", "description": "Transporte"}).json()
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
    folder = root["hasPart"][0]["@id"]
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

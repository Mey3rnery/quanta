"""Compras.gov.br, the government's open data: what public bodies paid for each thing, UFES's price agreements (atas) and the
catalogue of materials (CATMAT). No key, no registration; nothing about the person goes along, only the code of the material.

The API doesn't search by word, so the list of kinds of material (20 thousand names, 4 MB) is kept here and searched locally."""

import json
import threading
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path

import httpx

BASE = "https://dadosabertos.compras.gov.br"
UFES = "153046"
KEEP = 60 * 86400  # the catalogue rarely changes
_lock = threading.Lock()
_kinds: dict[str, list] = {}
_atas: dict[str, tuple[float, list[dict]]] = {}


class Away(Exception):
    """The site of the government didn't answer."""


def fetch(client: httpx.Client, path: str, **params) -> dict:
    for wait in (1, 3, None):
        try:
            r = client.get(BASE + path, params=params)
            if r.status_code == 200:
                return r.json()
            if r.status_code < 500 and r.status_code != 429:
                raise Away(f"o Compras.gov.br recusou a consulta ({r.status_code})")
        except (httpx.HTTPError, ValueError):
            pass
        if wait is None:
            raise Away("o Compras.gov.br não respondeu. Tente daqui a pouco ou confira a internet")
        time.sleep(wait)
    raise AssertionError


def _client() -> httpx.Client:
    return httpx.Client(timeout=60, headers={"User-Agent": "quanta"})


def _all(client: httpx.Client, path: str, most: int = 2000, **params) -> list[dict]:
    out, page = [], 1
    while True:
        d = fetch(client, path, pagina=page, tamanhoPagina=500, **params)
        out += d.get("resultado") or []
        if not d.get("paginasRestantes") or len(out) >= most:
            return out
        page += 1


def plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


def kinds(folder: Path) -> list[dict]:
    file = folder / "catmat.json"
    with _lock:
        if str(file) in _kinds:
            return _kinds[str(file)]
        if not file.exists() or time.time() - file.stat().st_mtime > KEEP:
            try:
                with _client() as c:
                    got = [{"code": k["codigoPdm"], "name": k["nomePdm"], "of": k["nomeClasse"]}
                           for k in _all(c, "/modulo-material/3_consultarPdmMaterial", most=100_000) if k.get("statusPdm", True)]
                new = file.with_suffix(".new")
                new.write_text(json.dumps(got, ensure_ascii=False), encoding="utf-8")
                new.replace(file)
            except Away:
                if not file.exists():
                    raise
        _kinds[str(file)] = [{**k, "_": plain(k["name"])} for k in json.loads(file.read_text(encoding="utf-8"))]
        return _kinds[str(file)]


def _stem(w: str) -> str:
    """balanças → balanca, béqueres → bequer: the catalogue is in the singular."""
    if len(w) > 5 and w.endswith(("res", "zes")):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def search(folder: Path, q: str, n: int = 30) -> list[dict]:
    words = [_stem(w) for w in plain(q).replace(",", " ").split() if len(w) > 1 and w not in ("de", "da", "do", "para", "com")]
    if not words:
        return []
    hits = []
    for k in kinds(folder):
        have = [w in k["_"] for w in words]
        if any(have):
            hits.append((-sum(have), not have[0], not k["_"].startswith(words[0]), len(k["_"]), k))
    best = min((h[0] for h in hits), default=0)
    return [{f: k[f] for f in ("code", "name", "of")} for *_, k in sorted((h for h in hits if h[0] == best), key=lambda h: h[:4])[:n]]


def items(kind: int) -> list[dict]:
    with _client() as c:
        rows = _all(c, "/modulo-material/4_consultarItemMaterial", codigoPdm=kind, statusItem="true")
    return sorted(({"code": r["codigoItem"], "name": " ".join((r["descricaoItem"] or r["nomePdm"]).split())} for r in rows), key=lambda r: r["name"])


def pack(r: dict) -> str:
    """"FRASCO 1 L", "GRAMA": prices only compare within the same one."""
    size = float(r.get("capacidadeUnidadeFornecimento") or 0)
    name = r.get("nomeUnidadeFornecimento") or r.get("siglaUnidadeFornecimento") or ""
    return f"{name} {size:g} {r.get('siglaUnidadeMedida') or ''}".strip() if size else name


def prices(code: int, by_kind: bool = False, uf: str = "", days: int = 365) -> list[dict]:
    """What public bodies paid, newest first. `by_kind`: every item of the same kind of material, not only this one."""
    today = date.today()
    extra = {"estado": uf} if uf else {}
    with _client() as c:
        rows = _all(c, "/modulo-pesquisa-preco/1_consultarMaterial", tipo="codigoPdm" if by_kind else "codigoItemCatalogo", codigo=code,
                    dataCompraInicio=str(today - timedelta(days=days)), dataCompraFim=str(today), **extra)
    out = [{"id": str(r["idCompraItem"]), "code": r["codigoItemCatalogo"], "purchase": str(r["idCompra"]), "date": r["dataCompra"], "price": float(r["precoUnitario"]), "quantity": float(r.get("quantidade") or 0),
            "pack": pack(r), "supplier": r.get("nomeFornecedor") or "", "cnpj": r.get("niFornecedor") or "", "brand": r.get("marca") or "", "org": r.get("nomeUasg") or r.get("nomeOrgao") or "",
            "uf": r.get("estado") or "", "description": " ".join((r.get("descricaoDetalhadaItem") or r.get("descricaoItem") or "").split())[:600],
            "url": f"{BASE}/modulo-pesquisa-preco/1_consultarMaterial?pagina=1&tamanhoPagina=10&tipo=codigoItemCatalogo&codigo={r['codigoItemCatalogo']}&idCompra={r['idCompra']}", "raw": r}
           for r in rows if r.get("precoUnitario")]
    return sorted(out, key=lambda r: r["date"], reverse=True)


def atas(uasg: str) -> list[dict]:
    """Price agreements of this unit still in force: buying from them needs no new survey."""
    had = _atas.get(uasg)
    if had and time.time() - had[0] < 6 * 3600:
        return had[1]
    today, rows = date.today(), []
    with _client() as c:  # the API takes a year at a time; an agreement lasts one, extendable to two
        for n in (0, 1):
            rows += _all(c, "/modulo-arp/2_consultarARPItem", codigoUnidadeGerenciadora=uasg, dataVigenciaInicialMin=str(today - timedelta(days=365 * (n + 1))),
                         dataVigenciaInicialMax=str(today - timedelta(days=366 * n)))
    out = {}
    for r in rows:
        if (r.get("dataVigenciaFinal") or "") < str(today) or r.get("itemExcluido"):
            continue
        name = " ".join((r.get("descricaoItem") or r.get("nomePdm") or "").split())
        got, used = float(r.get("quantidadeHomologadaVencedor") or 0), float(r.get("quantidadeEmpenhada") or 0)
        one = {"ata": r["numeroAtaRegistroPreco"], "item": r.get("numeroItem") or "", "code": r.get("codigoItem"), "name": name, "supplier": r.get("nomeRazaoSocialFornecedor") or "",
               "cnpj": r.get("niFornecedor") or "", "price": float(r.get("valorUnitario") or 0), "until": r["dataVigenciaFinal"], "quantity": got, "used": used,
               "pncp": r.get("numeroControlePncpAta") or "", "_": " " + plain(f"{name} {r.get('nomePdm') or ''}")}
        out[(one["pncp"], one["item"], one["code"], one["cnpj"])] = one
    _atas[uasg] = (time.time(), list(out.values()))
    return _atas[uasg][1]


def in_atas(uasg: str, q: str, code: int | None = None) -> list[dict]:
    words = [_stem(w) for w in plain(q).split() if len(w) > 2]
    hits = [a for a in atas(uasg) if (code and a["code"] == code) or (words and all(" " + w in a["_"] for w in words))]
    return [{k: v for k, v in a.items() if k != "_"} for a in hits[:50]]

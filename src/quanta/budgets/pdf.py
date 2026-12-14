"""The one file to send: UFES, FAPES, CAPES and CNPq all ask the same, three prices for each thing, signed by who is responsible. A comparison first, with
the lines to sign, then a page for each price with the picture of the store or the supplier's own proposal. It isn't a form of any of them."""

import io
from datetime import date
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import numpy as np
from fpdf.enums import TableBordersLayout
from fpdf.fonts import FontFace
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter

from ..core.pdf import INK, SOFT, WIDE, Sheet
from ..notebook import storage
from . import calc
from .papers import METHOD, brl, clean, cnpj, day, num

AGENCY = {"ufes": "Universidade Federal do Espírito Santo (UFES)", "fapes": "Fundação de Amparo à Pesquisa e Inovação do Espírito Santo (FAPES)",
          "capes": "Coordenação de Aperfeiçoamento de Pessoal de Nível Superior (CAPES)", "cnpq": "Conselho Nacional de Desenvolvimento Científico e Tecnológico (CNPq)"}
KIND = {"official": "Compras.gov.br (compra pública)", "site": "Loja na internet", "supplier": "Proposta do fornecedor", "invoice": "Nota fiscal"}
BEST = (230, 244, 234)


def host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def picture(data: bytes) -> bytes | None:
    """Any picture, made small enough and free of whatever else it carried."""
    try:
        with Image.open(io.BytesIO(data)) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGBA")
        white = Image.new("RGB", im.size, "white")
        white.paste(im, mask=im.getchannel("A"))
        white.thumbnail((1400, 9000))
        out = io.BytesIO()
        white.save(out, "JPEG", quality=86)
        return out.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def slices(im: Image.Image, first: float, rest: float) -> list[Image.Image]:
    """A long page in as many sheets as it needs (the first has less room), each as wide as the sheet and cut where there is a blank line near.
    `first` and `rest`: heights in widths of the picture."""
    if im.height <= first * im.width * 1.3:
        return [im.copy()]
    flat = np.ptp(np.asarray(im.convert("L"), dtype=np.int16), axis=1) < 6
    out, top, room = [], 0, int(first * im.width)
    while im.height - top > room and len(out) < 7:
        near = flat[top + int(room * 0.8) : top + room]
        blank = np.flatnonzero(near)
        end = top + (int(room * 0.8) + int(blank[-1]) if len(blank) else room)
        out.append(im.crop((0, top, im.width, end)))
        top, room = end, int(rest * im.width)
    return [*out, im.crop((0, top, im.width, im.height))]


def _pages(data: bytes) -> PdfReader | None:
    try:
        r = PdfReader(io.BytesIO(data))
        if (r.is_encrypted and not r.decrypt("")) or not 0 < len(r.pages) <= 60:
            return None
        return r
    except Exception:  # whatever a supplier's file may have inside must not stop the document
        return None


def make(b, items: list[dict], today: date, settings) -> bytes:
    f, tz = b.form or {}, ZoneInfo(settings.timezone)
    agency = f.get("agency") or "ufes"
    by_lowest = agency != "ufes"
    d = Sheet(f"Pesquisa de preços · {f.get('project') or b.title}")
    d.set_title(f"Pesquisa de preços: {f.get('project') or b.title}")
    d.set_author(f.get("contact", ""))
    d.add_page()

    d.write_in("PESQUISA DE PREÇOS", 17, True)
    d.ln(1)
    d.write_in("Quadro comparativo de orçamentos", 10.5, color=SOFT)
    d.ln(2.5)
    d.line(18, d.get_y(), 18 + WIDE, d.get_y())
    d.ln(3)
    for label, value in (("Para", AGENCY.get(agency) or f.get("agency_name", "")), ("Projeto", f.get("project") or b.title), ("Processo ou termo nº", f.get("process", "")), ("Coordenador(a)", f.get("advisor", "")),
                         ("Setor", f.get("unit") or b.lab.name), ("Pesquisa feita por", " · ".join(x for x in (f.get("contact", ""), f.get("email", ""), f.get("phone", "")) if x)),
                         ("Objeto", f.get("purpose", "")), ("Local de entrega", f.get("place", "")), ("Data", day(today))):
        d.pair(label, value)

    total, annex = 0.0, []
    for n, i in enumerate(items, 1):
        s, kept = i["stats"], [p for p in i["prices"] if not p["left_out"]]
        d.head(f"Item {n}. {i['name']}", 60)
        d.write_in(f"Quantidade: {num(i['quantity'])} {i['unit']}" + (f" · CATMAT {i['catmat']}" if i["catmat"] else "") + (f"\n{i['details']}" if i["details"] else ""), 9, color=SOFT)
        d.ln(2)
        if not kept:
            d.write_in("Sem preços.", 9)
            continue
        low = min(p["price"] for p in kept)
        best = next(p for p in kept if p["price"] == low)
        d.set_font("L", "", 8.5)
        d.set_text_color(*INK)
        with d.table(col_widths=(9, 62, 45, 19, 24, 24), line_height=4.2, padding=1.4, borders_layout=TableBordersLayout.HORIZONTAL_LINES, text_align=("CENTER", "LEFT", "LEFT", "CENTER", "RIGHT", "RIGHT"),
                     headings_style=FontFace(emphasis="BOLD", color=INK, fill_color=(241, 243, 245)), width=WIDE) as t:
            t.row(("Nº", "Fornecedor", "Origem", "Data", "Valor unitário", "Valor total"))
            for m, p in enumerate(kept, 1):
                where = KIND[p["kind"]] + (f"\n{host(p['url'])}" if p["kind"] == "site" and p["url"] else "")
                row = t.row(style=FontFace(fill_color=BEST) if p is best else None)
                for v in (str(m), clean(p["supplier"]) + (f"\nCNPJ {cnpj(p['cnpj'])}" if p["cnpj"] else "\nCNPJ não informado") + ("\nMENOR PREÇO" if p is best else ""), where, day(p["day"]), brl(p["price"]), brl(calc.money(p["price"] * i["quantity"])) + (f"\n+ frete {brl(p['freight'])}" if p["freight"] else "\nfrete grátis" if p["freight"] == 0 else "")):
                    row.cell(v)
                annex.append((n, m, len(kept), i, p))
        d.ln(2)
        value = low if by_lowest else s["value"]
        total += calc.money(value * i["quantity"])
        d.write_in(f"Menor preço: {best['supplier']}, {brl(calc.money(low * i['quantity']))}" if by_lowest else f"Valor estimado ({METHOD[s['method']].lower()}): {brl(i['total'])}", 10, True)
        if not by_lowest:
            d.write_in(f"Média {brl(s['mean'])} · mediana {brl(s['median'])} · menor {brl(s['lowest'])} · variação {num(s['cv'] or 0)} %", 8.5, color=SOFT)
        if i["why"]:
            d.ln(1)
            d.write_in(f"Justificativa: {i['why']}", 9)
        for p in (p for p in i["prices"] if p["left_out"]):
            d.write_in(f"Preço não usado: {p['supplier']}, {brl(p['price'])}. {p['left_out']}", 8.5, color=SOFT)

    d.head("Total", 58)
    d.write_in(brl(calc.money(total)), 15, True)
    d.ln(1)
    d.write_in("Soma do menor preço de cada item." if by_lowest else "Soma dos valores estimados. Para cada item, usa-se a média quando a variação entre os preços é de até 25 % e a mediana quando é maior, salvo justificativa.", 8.5, color=SOFT)
    d.sign([(f.get("contact", ""), "Responsável pela pesquisa" + (f" · SIAPE {f['siape']}" if f.get("siape") else "")), (f.get("advisor", ""), "Coordenador(a) do projeto")])

    rows = {p.id: p for i in b.items for p in i.prices}
    for n, m, of, i, p in annex:
        x = rows[p["id"]]
        d.add_page()
        d.write_in(f"Orçamento {m} de {of}" + (f" · item {n}" if len(items) > 1 else ""), 13, True)
        d.write_in(i["name"], 9, color=SOFT)
        d.ln(2)
        d.pair("Fornecedor", p["supplier"] + (f" · CNPJ {cnpj(p['cnpj'])}" if p["cnpj"] else ""))
        d.pair("Produto", p["about"])
        d.pair("Valor unitário", brl(p["price"]))
        d.pair("Frete", "" if p["freight"] is None else brl(p["freight"]) if p["freight"] else "grátis")
        d.pair("Origem", KIND[p["kind"]])
        d.pair("Endereço", p["url"], p["url"])
        d.pair("Data do preço", day(p["day"]))
        if p["kind"] == "site":
            d.pair("Consultado em", f"{p['seen_at'].astimezone(tz):%d/%m/%Y às %H:%M}")
        d.ln(3)
        data = storage.path_for(settings.attachments_dir, x.shot or x.sha256).read_bytes() if x.shot or x.sha256 else b""
        if x.shot or x.media_type.startswith("image/"):
            if pic := picture(data):
                room = d.h - 18 - d.get_y()
                with Image.open(io.BytesIO(pic)) as im:
                    parts = slices(im, room / WIDE, (d.h - 18 - 24) / WIDE)
                for k, part in enumerate(parts):
                    if k:
                        d.add_page()
                        d.write_in(f"Orçamento {m} de {of}, continuação", 9, color=SOFT)
                        d.ln(2)
                        room = d.h - 18 - d.get_y()
                    jpg = io.BytesIO()
                    part.save(jpg, "JPEG", quality=86)
                    d.image(jpg, x=18, y=d.get_y(), w=min(WIDE, room * part.width / part.height))
                continue
        if data[:5] == b"%PDF-" and (r := _pages(data)):
            d.write_in("O documento do fornecedor está nas páginas seguintes.", 9, color=SOFT)
            d.follow.append((d.page_no(), r))
        elif x.filename:
            d.write_in(f"Comprovante em arquivo separado: {x.filename}", 9, color=SOFT)
        else:
            d.write_in("Sem comprovante anexado.", 9, color=SOFT)

    whole = PdfReader(io.BytesIO(bytes(d.output())))
    if not d.follow:
        out = io.BytesIO()
        PdfWriter(clone_from=whole).write(out)
        return out.getvalue()
    w = PdfWriter()
    after = dict(d.follow)
    for k, pg in enumerate(whole.pages, 1):
        w.add_page(pg)
        if k in after:
            for q in after[k].pages:
                w.add_page(q)
    w.add_metadata({"/Title": f"Pesquisa de preços: {clean(f.get('project') or b.title)}"})
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()

"""The documents, in the shape of UFES's own models (Anexo IV, Solicitação de Orçamento, and Anexo V, Documento de Formalização da
Pesquisa de Preços, downloaded on 13/12/2026). Word files, because each case is adapted and signed by somebody."""

import io
import re
import zipfile
from datetime import date
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from ..notebook import storage

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
UFES = "Universidade Federal do Espírito Santo"
KIND = {"official": "Compras.gov.br (art. 5º, I e II)", "site": "Site de domínio amplo (art. 5º, III)", "supplier": "Pesquisa direta com fornecedor (art. 5º, IV)",
        "invoice": "Nota fiscal eletrônica (art. 5º, V)"}
METHOD = {"mean": "Média", "median": "Mediana", "lowest": "Menor valor"}


def brl(v: float | None) -> str:
    return "" if v is None else "R$ " + f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def num(v: float) -> str:
    return f"{v:g}".replace(".", ",")


def day(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def clean(s: str) -> str:
    """What a Word file refuses (control characters, from a paste) goes away."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s or "")


def cnpj(s: str) -> str:
    return f"{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:]}" if len(s) == 14 and s.isalnum() else s


class _Doc:
    def __init__(self, wide: bool = False):
        self.d = Document()
        self.d.styles["Normal"].font.name, self.d.styles["Normal"].font.size = "Arial", Pt(10)
        s = self.d.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        if wide:
            s.orientation, s.page_width, s.page_height = WD_ORIENT.LANDSCAPE, s.page_height, s.page_width
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Cm(2)

    def title(self, *lines: str):
        for t in lines:
            p = self.d.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(clean(t))
            r.bold, r.font.size = True, Pt(12)

    def head(self, t: str):
        p = self.d.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.keep_with_next = Pt(10), True
        p.add_run(clean(t)).bold = True

    def line(self, label: str, value: str = "", style: str | None = None):
        p = self.d.add_paragraph(style=style)
        p.paragraph_format.space_after = Pt(3)
        if label:
            p.add_run(clean(label) + " ").bold = bool(value) or label.endswith(":")
        p.add_run(clean(value))

    def table(self, head: list[str], rows: list[list[str]], widths: list[float]):
        t = self.d.add_table(rows=0, cols=len(head), style="Table Grid")
        for n, row in enumerate([head, *rows]):
            cells = t.add_row().cells
            for c, v, w in zip(cells, row, widths, strict=True):
                c.width = Cm(w)
                c.text = ""
                r = c.paragraphs[0].add_run(clean(v))
                r.font.size, r.bold = Pt(8.5), n == 0
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)
        return t

    def save(self) -> bytes:
        out = io.BytesIO()
        self.d.save(out)
        return out.getvalue()


def _what(i: dict) -> str:
    return i["name"] + (f". {i['details']}" if i["details"] else "") + (f" (CATMAT {i['catmat']})" if i["catmat"] else "")


def request(b, items: list[dict], today: date, settings) -> bytes:
    """To send to the suppliers: what is wanted and what the proposal must have. No price of anybody goes in."""
    f, d = b.form or {}, _Doc()
    ufes = b.uasg == "153046"
    d.title(*([UFES.upper()] if ufes else []), "SOLICITAÇÃO DE ORÇAMENTO")
    unit = f.get("unit") or b.lab.name
    d.line("", f"{unit}{f', da {UFES} (UFES),' if ufes else ''} solicita a apresentação de orçamento para o fornecimento dos itens abaixo descritos, destinado à instrução de processo de contratação.")
    d.head("1. IDENTIFICAÇÃO DO DEMANDANTE")
    for label, k in (("Responsável pelo contato:", "contact"), ("E-mail:", "email"), ("Telefone:", "phone")):
        d.line(label, f.get(k, ""))
    d.head("2. INFORMAÇÕES SOBRE A CONTRATAÇÃO")
    for label, k in (("Descrição resumida do objeto:", "purpose"), ("Local de entrega:", "place"), ("Prazo estimado de entrega:", "deadline"), ("Outras condições relevantes:", "conditions")):
        d.line(label, f.get(k, "") or (b.title if k == "purpose" else ""), "List Bullet")
    d.head("3. REGRAS PARA PREENCHIMENTO DA PROPOSTA")
    for t in ("Mencionar valores unitários e totais de cada item, e o somatório global, conforme a tabela abaixo;", "Mencionar MARCA/MODELO do item oferecido;", "Utilizar “papel timbrado”;",
              "Mencionar CPF/CNPJ, bem como RAZÃO SOCIAL e NOME FANTASIA;", "Mencionar ENDEREÇO, TELEFONE DE CONTATO e NOME DO RESPONSÁVEL PELA PRECIFICAÇÃO;", "Mencionar prazo de entrega e validade da proposta;",
              "Mencionar garantias;", "Declarar que o orçamento apresentado contempla todos os custos, inclusive frete e impostos;", "Datar e assinar."):
        d.line("", t, "List Bullet")
    d.head("TABELA DEMONSTRATIVA")
    d.table(["Item", "Descrição", "Unidade", "Quantidade", "Valor unitário", "Valor total"], [[str(n), _what(i), i["unit"], num(i["quantity"]), "R$", "R$"] for n, i in enumerate(items, 1)]
            + [["", "Valor global da proposta", "", "", "", "R$"]], [1.2, 7.3, 1.8, 2.1, 2.3, 2.3])
    if ufes:
        d.head("4. DADOS DA UFES PARA EMISSÃO DO ORÇAMENTO")
        d.line("", UFES)
        d.line("CNPJ:", "32.479.123/0001-43")
        d.line("Endereço:", "Campus Goiabeiras, Avenida Fernando Ferrari, 514, Goiabeiras, Vitória – ES, CEP 29.075-910")
    d.line("Data:", day(today))
    d.line("", "\n\n______________________________________\nAssinatura do responsável pela solicitação")
    return d.save()


def _where(p: dict) -> str:
    """The site, when who sells has another name."""
    host = re.sub(r"^www\.", "", urlsplit(p["url"]).hostname or "") if p["kind"] == "site" else ""
    return f", em {host}" if host and host not in p["supplier"].lower() else ""


def survey(b, items: list[dict], today: date, settings) -> bytes:
    f, d, tz = b.form or {}, _Doc(), ZoneInfo(settings.timezone)
    d.title(*([UFES.upper()] if b.uasg == "153046" else []), (f.get("unit") or b.lab.name).upper(), "DOCUMENTO DE FORMALIZAÇÃO DA PESQUISA DE PREÇO")
    d.line("Objeto:", f.get("purpose") or b.title)
    d.line("Local:", f.get("place", ""))
    d.line("Data base:", day(today))
    for n, i in enumerate(items, 1):
        s, kept = i["stats"], [p for p in i["prices"] if not p["left_out"]]
        d.head(f"Item {n}: {_what(i)}")
        if not kept:
            d.line("", "Sem preços pesquisados.")
            continue
        d.table(["Fonte", "CNPJ", "Data", "Quantidade", "Valor unitário", "Valor total"],
                [[f"{p['supplier']}{_where(p)}\n{KIND[p['kind']]}", cnpj(p["cnpj"]), day(p["day"]), f"{num(i['quantity'])} {i['unit']}", brl(p["price"]), brl(p["price"] * i["quantity"])] for p in kept], [5.8, 3.3, 2, 2, 2, 2])
        d.table(["Média", "Mediana", "Menor valor", "Coef. de variação", "Método adotado", "Valor unitário", "Valor total"],
                [[brl(s["mean"]), brl(s["median"]), brl(s["lowest"]), f"{num(s['cv'])} %" if s["cv"] is not None else "", METHOD[s["method"]], brl(s["value"]), brl(i["total"])]],
                [2.4, 2.4, 2.4, 2.4, 2.5, 2.5, 2.5])
        if i["why"]:
            d.line("Justificativa:", i["why"])
        for p in (p for p in i["prices"] if p["left_out"]):
            d.line("Preço desconsiderado:", f"{p['supplier']}, {brl(p['price'])} ({day(p['day'])}): {p['left_out']}")
    d.line("Valor total estimado:", brl(sum(i["total"] or 0 for i in items)))
    used = {i["stats"]["method"] for i in items if i["stats"]["n"]}
    d.head("Justificativa para a metodologia utilizada")
    if used & {"mean", "median"}:
        d.line("Média/Mediana:", "o parâmetro para escolher entre a média e a mediana foi o coeficiente de variação, que fornece a oscilação dos dados em relação à média. Quando igual ou inferior a 25%, os preços são "
               "homogêneos e indica-se a média. Quando superior a 25%, há valores extremos afetando a média e recomenda-se a mediana como preço de referência."
               + (" Nos itens em que o método adotado é diferente do indicado pelo coeficiente, vale a justificativa do item." if any(i["method"] in ("mean", "median") and i["stats"]["method"] != i["stats"]["suggested"] for i in items) else ""))
    if "lowest" in used:
        d.line("Menor preço:", "como a pesquisa foi realizada com o intuito de contratar de forma direta com o fornecedor que apresentou a menor proposta, a metodologia do menor preço se justifica por garantir a utilização "
               "do princípio da economia para a contratação em questão.")
    asked = {(r.name, r.reason): r for r in b.requests}
    for p in (p for i in items for p in i["prices"] if p["kind"] == "supplier"):
        asked.setdefault((p["supplier"], p["reason"]), p)
    if asked:
        d.head("Justificativa da escolha dos fornecedores consultados")
        for (who, why) in asked:
            d.line(f"{who}:", why, "List Bullet")
    if b.requests:
        d.head("Relação dos fornecedores consultados (art. 5º, § 2º, IV)")
        d.table(["Fornecedor", "CNPJ", "Pedido em", "Meio", "Resposta"], [[r.name, cnpj((r.proposal or {}).get("cnpj") or (r.supplier.cnpj if r.supplier else "")), f"{r.sent_at.astimezone(tz):%d/%m/%Y}",
                f"E-mail: {r.email}" if r.how == "mail" else "Outro meio", {"answered": "Apresentou proposta", "declined": "Respondeu que não fornece", "waiting": "Sem resposta"}[r.state]
                + (f" em {r.answered_at.astimezone(tz):%d/%m/%Y}" if r.answered_at else "")] for r in b.requests], [5, 3.4, 2.2, 4, 2.6])
    d.head("Fontes consultadas")
    for n, i in enumerate(items, 1):
        for p in i["prices"]:
            d.line("", f"Item {n}, {p['supplier']}: {KIND[p['kind']]}. " + (f"{p['url']} " if p["url"] else "") + f"Registrado em {p['seen_at'].astimezone(tz):%d/%m/%Y às %H:%M}"
                   + (f", comprovante “{p['filename']}”" if p["filename"] else "") + ".", "List Bullet")
    d.line("\nAgente responsável pela cotação:", f.get("contact", "") + (f", SIAPE {f['siape']}" if f.get("siape") else ""))
    d.line("", "\n\n______________________________________\nAssinatura do responsável")
    return d.save()


def _safe(v):
    """A cell that starts like a formula, written by a supplier, must stay text."""
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@" and v else clean(v) if isinstance(v, str) else v


def sheet(b, items: list[dict], today: date, settings) -> bytes:
    wb = Workbook()
    a, p = wb.active, wb.create_sheet("Preços")
    a.title = "Resumo"
    a.append(["Item", "Descrição", "CATMAT", "Unidade", "Quantidade", "Preços usados", "Média", "Mediana", "Menor valor", "Coef. de variação (%)", "Método", "Valor unitário", "Valor total"])
    p.append(["Item", "Descrição", "Fonte", "Fornecedor", "CNPJ", "Valor unitário", "Data do preço", "Registrado em", "Link", "Detalhes", "Usado?", "Motivo de não usar", "Comprovante"])
    tz = ZoneInfo(settings.timezone)
    for n, i in enumerate(items, 1):
        s = i["stats"]
        a.append([_safe(v) for v in (n, i["name"] + (f". {i['details']}" if i["details"] else ""), i["catmat"], i["unit"], i["quantity"], s["n"], s["mean"], s["median"], s["lowest"], s["cv"],
                                     METHOD[s["method"]] if s["n"] else "", s["value"], i["total"])])
        for x in i["prices"]:
            p.append([_safe(v) for v in (n, i["name"], KIND[x["kind"]], x["supplier"], cnpj(x["cnpj"]), x["price"], x["day"], x["seen_at"].astimezone(tz).replace(tzinfo=None), x["url"], x["about"],
                                         "não" if x["left_out"] else "sim", x["left_out"], x["filename"])])
    a.append([None] * 11 + ["Total", f"=SUM(M2:M{len(items) + 1})"])
    for ws, cols in ((a, (7, 8, 9, 12, 13)), (p, (6,))):
        ws.freeze_panes = "A2"
        for c in ws[1]:
            c.font = Font(bold=True)
        for n in range(1, ws.max_column + 1):
            ws.column_dimensions[get_column_letter(n)].width = 45 if ws.cell(1, n).value in ("Descrição", "Detalhes", "Link", "Fornecedor") else 16
        for n in cols:
            for row in ws.iter_rows(min_row=2, min_col=n, max_col=n):
                row[0].number_format = 'R$ #,##0.00'
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def proofs(b, items: list[dict], today: date, settings) -> bytes:
    """Every proof, in the order of the list."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("pesquisa-de-precos.docx", survey(b, items, today, settings))
        z.writestr("pesquisa-de-precos.xlsx", sheet(b, items, today, settings))
        for n, i in enumerate(b.items, 1):
            for m, p in enumerate(i.prices, 1):
                if p.shot:
                    z.write(storage.path_for(settings.attachments_dir, p.shot), f"comprovantes/item-{n:02}/{m:02}-print.jpg")
                if p.sha256:
                    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", p.filename)
                    z.write(storage.path_for(settings.attachments_dir, p.sha256), f"comprovantes/item-{n:02}/{m:02}-{name}")
        for n, r in enumerate(b.requests, 1):
            who = re.sub(r"[^\w -]", "_", r.name)[:60]
            for sha, name in ((r.sent_sha, "pedido.eml"), (r.sha256, "proposta-" + re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", r.filename))):
                if sha:
                    z.write(storage.path_for(settings.attachments_dir, sha), f"fornecedores/{n:02}-{who}/{name}")
    return out.getvalue()

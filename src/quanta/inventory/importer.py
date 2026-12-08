"""Import the lab's existing inventory spreadsheet (.xlsx or .csv) as it is.

Columns are recognised by their header (Portuguese or English, accents and case ignored); the user can fix the
guess before importing. Values are read the way people type them in spreadsheets: "500 mL" in one cell, decimal
comma, dates as 31/12/2027 or Excel dates, pictograms as "GHS02, GHS07", "sim"/"x" for yes."""

import csv
import io
import re
import unicodedata
from datetime import date, datetime

from .api_utils import cas_valid
from .models import GHS

FIELDS = ["name", "cas", "formula", "quantity", "unit", "min_quantity", "supplier", "catalog_number", "lot", "purity",
          "expiry_date", "opened_on", "location", "hazards", "hazard_statements", "controlled", "kind", "notes", "molar_mass", "price"]

_SYN = {
    "name": ["nome", "reagente", "produto", "substancia", "item", "descricao", "material", "name", "chemical", "product",
             "description", "reagent", "composto"],
    "cas": ["cas", "n cas", "numero cas", "cas number", "cas no", "cas n"],
    "formula": ["formula", "formula quimica", "formula molecular", "molecular formula"],
    "quantity": ["quantidade", "qtd", "qtde", "quant", "estoque", "quantity", "qty", "amount", "volume", "massa"],
    "unit": ["unidade", "un", "und", "unit", "units"],
    "min_quantity": ["minimo", "estoque minimo", "quantidade minima", "min", "minimum", "min quantity", "reorder level"],
    "supplier": ["fornecedor", "marca", "fabricante", "supplier", "vendor", "manufacturer", "brand"],
    "catalog_number": ["catalogo", "codigo do fornecedor", "cod fornecedor", "referencia", "ref", "catalog", "catalog number",
                       "cat no", "part number", "sku"],
    "lot": ["lote", "lot", "batch", "lot number"],
    "purity": ["pureza", "grau", "teor", "purity", "grade", "assay"],
    "expiry_date": ["validade", "data de validade", "vencimento", "expira", "expiry", "expiration", "expiry date",
                    "expiration date", "best before"],
    "opened_on": ["aberto em", "data de abertura", "abertura", "opened", "opened on", "date opened"],
    "location": ["local", "localizacao", "armario", "prateleira", "lugar", "sala", "location", "storage", "cabinet", "shelf",
                 "place"],
    "hazards": ["ghs", "pictogramas", "pictograma", "perigos", "pictograms", "hazard pictograms", "hazards"],
    "hazard_statements": ["frases h", "frases de perigo", "advertencias", "hazard statements", "h statements", "h phrases"],
    "controlled": ["controlado", "controlada", "policia federal", "pf", "exercito", "controlled", "controlled substance"],
    "kind": ["tipo", "categoria", "kind", "type", "category"],
    "notes": ["observacoes", "observacao", "obs", "notas", "comentarios", "notes", "comments", "remarks"],
    "price": ["preco", "valor", "custo", "preco pago", "valor pago", "price", "cost", "unit price"],
    "molar_mass": ["massa molar", "peso molecular", "mm", "pm", "molar mass", "molecular weight", "mw"],
}
_KINDS = {"chemical": ["reagente", "quimico", "chemical", "reagent", "solvente", "gas"],
          "material": ["material", "alvo", "target", "substrato", "substrate"],
          "sample": ["amostra", "sample"], "consumable": ["consumivel", "consumable", "vidraria", "glassware"],
          "part": ["peca", "part", "componente", "component"], "software": ["software", "licenca", "license"],
          "radioactive": ["radioativo", "fonte radioativa", "radioactive", "source"]}
_UNITS = ["mL", "L", "µL", "uL", "g", "kg", "mg", "µg", "un", "pc", "m", "cm", "mm", "m3", "bar", "atm", "mol", "mmol"]


def fold(text) -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def guess_field(header: str) -> str:
    h = fold(header)
    if not h:
        return ""
    for field, names in _SYN.items():
        if h in names:
            return field
    for field, names in _SYN.items():  # "Quantidade (g)", "Data de validade do frasco"
        if any(len(n) >= 3 and re.search(rf"\b{n}\b", h) for n in names):
            return field
    return ""


def read_table(filename: str, raw: bytes) -> tuple[list[str], list[tuple[int, list]]]:
    """Header row + (line number in the sheet, cells) per data row (first sheet of an .xlsx; CSV with , ; or tab)."""
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
    elif filename.lower().endswith((".csv", ".txt", ".tsv")):
        for enc in ("utf-8-sig", "cp1252"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialect = csv.Sniffer().sniff(text[:5000], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(io.StringIO(text), dialect))
    else:
        raise ValueError("formato não suportado: envie .xlsx ou .csv (no Excel/LibreOffice: Salvar como → .xlsx)")
    rows = [(n, r) for n, r in enumerate(rows, start=1) if any(c not in (None, "") and str(c).strip() for c in r)]
    if not rows:
        raise ValueError("planilha vazia")
    # the header is the first row where at least two columns are recognised (some sheets start with a title)
    start = next((i for i, (_, r) in enumerate(rows[:10]) if sum(bool(guess_field(c)) for c in r if c is not None) >= 2), 0)
    header = [str(c or "").strip() for c in rows[start][1]]
    width = len(header)
    return header, [(n, list(r[:width]) + [None] * (width - len(r))) for n, r in rows[start + 1:]]


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):  # 1.250,5
        s = s.replace(".", "").replace(",", ".")
    s = s.replace(",", ".")
    m = re.match(r"-?\d+(\.\d+)?", s)
    return float(m.group()) if m else None


def _qty_unit(v) -> tuple[float | None, str]:
    """'500 mL' → (500, 'mL'); '2,5kg' → (2.5, 'kg')."""
    if isinstance(v, (int, float)):
        return float(v), ""
    s = str(v or "").strip()
    m = re.match(r"^\s*([-\d.,]+)\s*([^\d\s].*)?$", s)
    if not m:
        return None, ""
    unit = (m.group(2) or "").strip()
    known = {u.lower(): u for u in _UNITS}
    return _num(m.group(1)), known.get(unit.lower(), unit[:12])


def _date(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%m/%Y", "%m/%y"):
        try:
            d = datetime.strptime(s, fmt).date()
            return d
        except ValueError:
            continue
    raise ValueError(f"data não entendida: {s!r} (use 31/12/2027)")


def _yes(v) -> bool:
    return fold(v) in {"sim", "s", "x", "yes", "y", "true", "1", "verdadeiro", "pf", "exercito", "controlado"}


def _kind(v) -> str:
    f = fold(v)
    for k, names in _KINDS.items():
        if f in names or any(n in f for n in names if len(n) > 4):
            return k
    return "chemical"


def parse_row(values: dict) -> tuple[dict, list[str]]:
    """One spreadsheet row (field → cell) → item fields + warnings. Raises ValueError when it can't be used."""
    out: dict = {}
    warn: list[str] = []
    name = str(values.get("name") or "").strip()
    if not name:
        raise ValueError("sem nome")
    out["name"] = name[:300]
    for f in ("formula", "supplier", "catalog_number", "lot", "purity", "notes", "hazard_statements"):
        v = values.get(f)
        if v not in (None, ""):
            out[f] = (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)).strip()
    if "hazard_statements" in out:
        out["hazard_statements"] = " ".join(re.findall(r"EUH\d{3}|H\d{3}[A-Za-z]{0,2}", out["hazard_statements"]))
    cas = str(values.get("cas") or "").strip()
    if cas:
        if cas_valid(cas):
            out["cas"] = cas
        else:
            warn.append(f"CAS {cas} inválido (dígito verificador): deixado em branco")
    if values.get("quantity") not in (None, ""):
        q, u = _qty_unit(values["quantity"])
        if q is None or q < 0:
            raise ValueError(f"quantidade não entendida: {values['quantity']!r}")
        out["quantity"] = q
        if u:
            out["unit"] = u
    if values.get("unit") not in (None, ""):
        out["unit"] = str(values["unit"]).strip()[:12]
    if out.get("quantity") and "unit" not in out:
        warn.append("quantidade sem unidade: ficou em g (corrija no item se for outra)")
    if values.get("min_quantity") not in (None, ""):
        out["min_quantity"] = _qty_unit(values["min_quantity"])[0]
    if values.get("molar_mass") not in (None, ""):
        m = _num(values["molar_mass"])
        if m and m > 0:
            out["molar_mass"] = m
    if values.get("price") not in (None, "") and out.get("quantity"):  # price of the bottle → price per unit
        p = _num(str(values["price"]).replace("R$", "").replace("US$", "").replace("$", ""))
        if p and p > 0:
            out["unit_price"] = p / out["quantity"]
    for f in ("expiry_date", "opened_on"):
        out[f] = _date(values.get(f))
    if values.get("hazards") not in (None, ""):
        codes = [f"GHS0{int(n)}" for n in re.findall(r"GHS\s*0?(\d)", str(values["hazards"]), re.IGNORECASE)]
        out["hazards"] = sorted({c for c in codes if c in GHS})
    if values.get("controlled") not in (None, ""):
        out["controlled"] = _yes(values["controlled"])
    if values.get("kind") not in (None, ""):
        out["kind"] = _kind(values["kind"])
    loc = str(values.get("location") or "").strip()
    if loc:
        out["location"] = loc[:120]
    return {k: v for k, v in out.items() if v is not None}, warn

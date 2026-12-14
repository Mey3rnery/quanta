"""Reads the supplier's proposal (PDF, Word, Excel or text) to fill in the form. What it finds is a suggestion that a person checks; a unit
price is only suggested when the line closes: unit price × quantity = total. No database here."""

import io
import re
from datetime import date, timedelta

from . import calc
from .gov import plain

MONEY = re.compile(r"(?<![\d.,/-])(\d{1,3}(?:\.\d{3})+,\d{2,4}|\d+,\d{2,4}|\d+\.\d{2})(?![\d/-])")
CNPJ = re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)")
DAY = re.compile(r"(?<!\d)(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2}|\d{2})(?!\d)")
MONTHS = "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split()
LONG = re.compile(r"(\d{1,2})\s*(?:o|º)?\s+de\s+(" + "|".join(MONTHS) + r")\s+de\s+(20\d{2})")
MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\d)\(?\d{2}\)?\s?9?\d{4}[-\s]\d{4}(?!\d)")
MAX = 400_000


def text_of(data: bytes, filename: str) -> str:
    """"" when it is a picture, a scan or something else without text."""
    name = filename.lower()
    try:
        if data[:5] == b"%PDF-":
            from pypdf import PdfReader

            pages = PdfReader(io.BytesIO(data)).pages
            return "\n".join(p.extract_text(extraction_mode="layout") for p in pages[:40])[:MAX]
        if name.endswith(".docx"):
            from docx import Document

            d = Document(io.BytesIO(data))
            return "\n".join([p.text for p in d.paragraphs] + ["  ".join(c.text.replace("\n", " ") for c in r.cells) for t in d.tables for r in t.rows])[:MAX]
        if name.endswith((".xlsx", ".xlsm")):
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            out = []
            for ws in wb.worksheets[:5]:
                for row in ws.iter_rows(max_row=2000, max_col=40, values_only=True):
                    cells = [f"{v:.2f}".replace(".", ",") if isinstance(v, float) else v.strftime("%d/%m/%Y") if hasattr(v, "strftime") else str(v) for v in row if v is not None]
                    if cells:
                        out.append("  ".join(cells))
            return "\n".join(out)[:MAX]
        if name.endswith((".txt", ".csv", ".eml")):
            return data[:MAX].decode("utf-8", "replace")
    except Exception:  # a damaged or protected file is simply typed in by hand
        return ""
    return ""


def number(s: str) -> float:
    return float(s.replace(".", "").replace(",", ".") if "," in s else s)


def _days(line: str) -> list[date]:
    out = []
    for d, m, y in DAY.findall(line):
        try:
            out.append(date(int(y) + (2000 if len(y) == 2 else 0), int(m), int(d)))
        except ValueError:
            pass
    for d, m, y in LONG.findall(plain(line)):
        try:
            out.append(date(int(y), MONTHS.index(m) + 1, int(d)))
        except ValueError:
            pass
    return out


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", plain(s)) if len(w) > 2}


def read(text: str, items: list[dict], today: date, mine: tuple[str, ...] = ()) -> dict:
    """`items`: id, name, quantity. `mine`: CNPJs of who asked, which the proposal also carries."""
    lines = [x for x in (re.sub(r"\s+", " ", raw).strip() for raw in text.splitlines()) if x]
    out: dict = {"read": bool(lines), "cnpj": "", "day": None, "valid": None, "total": None, "email": "", "phone": "", "prices": {}}
    ids = [c for c in dict.fromkeys(re.sub(r"\D", "", x) for x in CNPJ.findall(text)) if calc.cnpj_valid(c) and c not in mine]
    out["cnpj"] = ids[0] if ids else ""

    valid_days, dated, any_day = None, [], []
    for line in lines:
        p, days = plain(line), _days(line)
        if "valid" in p:
            if m := re.search(r"(\d{1,3})\s*(?:\([^)]*\)\s*)?dias", p):
                valid_days = int(m.group(1))
            elif future := [d for d in days if d >= today]:
                out["valid"] = future[0]
            continue
        past = [d for d in days if today - timedelta(days=400) <= d <= today]
        any_day += past
        if past and re.search(r"\bdata\b|emiss|emitid|, \d{1,2} de ", p):
            dated += past
    if dated or any_day:
        out["day"] = dated[0] if dated else max(any_day)
    if valid_days and out["day"]:
        out["valid"] = out["day"] + timedelta(days=valid_days)
    if m := MAIL.search(text):
        out["email"] = m.group(0)
    if m := PHONE.search(text):
        out["phone"] = m.group(0)

    rows = [(_words(x), [number(v) for v in MONEY.findall(x)]) for x in lines]
    taken: set[int] = set()
    for i in items:
        want, best = _words(i["name"]), None
        for n in range(len(rows)):
            for size in (1, 2, 3):  # a long description breaks into a few lines
                part = rows[n:n + size]
                if len(part) < size or any(k in taken for k in range(n, n + size)):
                    continue
                values = [v for _, vs in part for v in vs]
                hit = len(want & set().union(*(w for w, _ in part))) / max(1, len(want))
                pair = next(((u, t) for a, u in enumerate(values) for t in values[a + 1:] if u and abs(u * i["quantity"] - t) <= max(0.011, 0.0005 * t)), None)
                if pair and hit > 0.5 and (best is None or (hit, -size) > best[0]):
                    best = ((hit, -size), pair[0], range(n, n + size))
        if best:
            out["prices"][i["id"]] = best[1]
            taken |= set(best[2])
    totals = [max(v) for (w, v) in rows if v and w & {"total", "global", "totais"}]
    out["total"] = max(totals) if totals else None
    return out

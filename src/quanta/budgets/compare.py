"""Are two offers the same thing, and how much does each cost per kilo, litre or unit? Rules only, no database: the code on the box, then the
sizes written in the name, then the words. In doubt it says so, and a person decides."""

import re

from rapidfuzz import fuzz

from .gov import plain

SIZE = {"kg": ("g", 1000), "g": ("g", 1), "mg": ("g", 0.001), "l": ("ml", 1000), "lt": ("ml", 1000), "litro": ("ml", 1000), "litros": ("ml", 1000), "ml": ("ml", 1), "ul": ("ml", 0.001), "µl": ("ml", 0.001), "m3": ("ml", 1e6),
        "km": ("mm", 1e6), "m": ("mm", 1000), "cm": ("mm", 10), "mm": ("mm", 1), "um": ("mm", 0.001), "metros": ("mm", 1000)}
OTHER = {"v": "v", "volts": "v", "w": "w", "watts": "w", "a": "a", "hz": "hz", "gb": "gb", "tb": "tb", "ohm": "ohm", "ohms": "ohm", "k": "k", "rpm": "rpm", "m": "m", "pol": "pol", "x": "x"}
NUM = r"(\d+(?:[.,]\d+)?)"
_MEASURE = re.compile(rf"(?<![\w.,]){NUM}\s*({'|'.join(sorted({*SIZE, *OTHER} - {'x', 'k'}, key=len, reverse=True))})\b")
_COUNT = [re.compile(p) for p in (r"\b(?:c/|com|cx|caixa|pct|pacote|pack|kit|embalagem|jogo)\s*(?:c/|com|de)?\s*(\d{1,5})\s*(?:un\w*|pcs?|pecas?|folhas|pares|rolos|ponteiras|tubos|laminas|luvas)\b",
                                  r"\b(\d{1,5})\s*(?:unidades?|unid|und|un|pcs|pecas|folhas|pares|ponteiras|laminas)\b", r"\b(?:c/|cx\s*c/|caixa\s+com|pacote\s+com|kit\s+com)\s*(\d{1,5})\b(?!\s*(?:kg|g|mg|l|ml|m|cm|mm|v|w)\b)")]
STOP = {"de", "da", "do", "com", "para", "e", "em", "un", "und", "unidade", "unidades", "c", "a", "o", "kit", "tam", "tamanho", "tipo", "caixa", "cx", "frasco", "pacote", "pct", "original", "novo", "pronta", "entrega", "frete", "gratis", "oferta"}


def _n(s: str) -> float:
    return float(s.replace(",", "."))


def sizes(name: str) -> dict[str, set[float]]:
    """Measures in the name, in base units: {"ml": {250.0}, "v": {220.0}}."""
    out: dict[str, set[float]] = {}
    for n, u in _MEASURE.findall(plain(name)):
        base, k = SIZE.get(u) or (OTHER[u], 1)
        out.setdefault(base, set()).add(round(_n(n) * k, 6))
    if "bivolt" in plain(name):
        out["v"] = {127.0, 220.0}
    out["v"] = {127.0 if v in (110, 115, 120) else v for v in out.get("v", ())}
    return {k: v for k, v in out.items() if v}


def count(name: str) -> int:
    """How many pieces come in the pack."""
    s = plain(name)
    return next((int(m.group(1)) for r in _COUNT if (m := r.search(s)) and int(m.group(1)) > 0), 1)


def per_unit(name: str, price: float) -> dict | None:
    """Price per kg, litre or piece, when the name says how much comes."""
    n, s = count(name), sizes(name)
    for base, label, k in (("g", "kg", 1000), ("ml", "L", 1000)):
        if len(s.get(base, ())) == 1:
            # "caixa com 100 tubos de 15 mL": the size is of the thing, not of what is inside it
            if n > 1 and not re.search(r"\b(frascos?|garrafas?|galao|galoes|ampolas?|sacos?|latas?)\b", plain(name)):
                break
            return {"per": label, "price": price / (next(iter(s[base])) * n) * k}
    return {"per": "un", "price": price / n} if n > 1 else None


def words(name: str) -> list[str]:
    s = _MEASURE.sub(" ", re.sub(r"\bp\.\s?a\b\.?", "pa", plain(name)))
    return [w for w in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", s) if w not in STOP]


def models(name: str) -> set[str]:
    """Codes like ET-2042F or DL-1000: letters and digits together."""
    return {w.replace("-", "") for w in words(name) if re.search(r"[a-z]", w) and re.search(r"\d{2}", w)}


def _twin(w: str, others: list[str]) -> bool:
    """The same word, give or take the plural or the gender. "qualitativo" is not "quantitativo"."""
    return any(w == o or len(w) > 3 and len(o) > 3 and w.rstrip("s")[:-1] == o.rstrip("s")[:-1] for o in others)


def same(a: dict, b: dict) -> str:
    """yes, no or doubt. Each: name, and when known ean, brand, model."""
    if a.get("ean") and b.get("ean"):
        return "yes" if a["ean"].lstrip("0") == b["ean"].lstrip("0") else "no"
    x, y = sizes(a["name"]), sizes(b["name"])
    if any(not x[k] & y[k] for k in x.keys() & y.keys()) or count(a["name"]) != count(b["name"]):
        return "no"
    ba, bb = (plain(o.get("brand") or "") for o in (a, b))
    if ba and bb and ba != bb and ba not in plain(b["name"]) and bb not in plain(a["name"]):
        return "no"
    ma, mb = (models(o["name"]) | models(o.get("model") or "") for o in (a, b))
    if ma and mb:
        return "yes" if ma & mb else "no"
    wa, wb = words(a["name"]), words(b["name"])
    one, two = ({w for w in ws if len(w) == 1} for ws in (wa, wb))  # sizes P, M, G; thermocouple K or J
    if one and two and not one & two or ("sem" in wa) != ("sem" in wb):
        return "no"
    if x.keys() == y.keys() and all(_twin(w, wb) for w in wa) and all(_twin(w, wa) for w in wb):
        return "yes"
    return "no" if fuzz.token_set_ratio(" ".join(wa), " ".join(wb)) < 55 else "doubt"

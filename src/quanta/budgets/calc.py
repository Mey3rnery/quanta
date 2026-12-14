"""The numbers of a price survey, as UFES's own form does them (IN SEGES/ME 65/2021, art. 6). No database here."""

from datetime import date, timedelta
from statistics import mean, median, stdev

# how old a price may be, in days, by where it came from (art. 5: I and II official, III published, IV suppliers, V invoices)
VALID = {"official": 365, "site": 183, "supplier": 183, "invoice": 365}
SPREAD = 25.0  # %: up to here the mean represents the prices; above it, the median does
FAR = (0.5, 1.5)  # compared to the median: worth a second look, never thrown out by itself


def money(v: float) -> float:
    return round(v + 1e-9, 2)


def summary(values: list[float], method: str) -> dict:
    """`method`: auto, mean, median or lowest."""
    if not values:
        return {"n": 0, "mean": None, "median": None, "lowest": None, "cv": None, "suggested": "mean", "method": "mean" if method == "auto" else method, "value": None}
    m = mean(values)
    cv = stdev(values) / m * 100 if len(values) > 1 and m else 0.0
    suggested = "mean" if cv <= SPREAD else "median"
    out = {"n": len(values), "mean": money(m), "median": money(median(values)), "lowest": money(min(values)), "cv": round(cv, 1), "suggested": suggested,
           "method": suggested if method == "auto" else method}
    out["value"] = out[out["method"]]
    return out


def best_buy(items: list[dict], cap: int = 12) -> list[tuple[int, str]]:
    """Where to buy each thing so the whole costs the least, freight included: each store charges its own once, however many things come from it.
    `items`: {"id", "offers": {store: total of the item there}, "freight": {store: value}}. Answers (item, store). Up to `cap` stores with freight every
    combination is tried; beyond that, it starts from all of them and drops one at a time while that helps."""
    items = [i for i in items if i["offers"]]
    freight: dict[str, float] = {}
    for i in items:
        for s in i["offers"]:
            freight[s] = max(freight.get(s, 0), i["freight"].get(s) or 0)
    paid = sorted(s for s, f in freight.items() if f > 0)
    free = {s for s, f in freight.items() if f <= 0}

    def plan(stores: set[str]) -> tuple[float, list[tuple[int, str]]] | None:
        out, total = [], 0.0
        for i in items:
            at = [(v, freight[s], s) for s, v in i["offers"].items() if s in stores]
            if not at:
                return None
            v, _, s = min(at)
            out.append((i["id"], s))
            total += v
        return total + sum(freight[s] for s in {s for _, s in out}), out

    if len(paid) <= cap:
        tries = (plan(free | {s for k, s in enumerate(paid) if n >> k & 1}) for n in range(1 << len(paid)))
        return min((x for x in tries if x), key=lambda x: round(x[0], 6))[1] if items else []
    now = set(paid)
    best = plan(free | now)
    while True:
        better = min(((p, s) for s in now if (p := plan(free | now - {s}))), key=lambda x: x[0][0], default=None)
        if better is None or better[0][0] >= best[0]:
            return best[1]
        best, now = better[0], now - {better[1]}


def far(values: list[float]) -> list[str]:
    """For each price, "" or whether it is too "low" or too "high" next to the others."""
    mid = median(values) if len(values) > 2 else 0
    return ["" if not mid else "low" if v < mid * FAR[0] else "high" if v > mid * FAR[1] else "" for v in values]


def old(kind: str, seen: date, today: date) -> bool:
    return today - seen > timedelta(days=VALID[kind])


def cnpj_valid(s: str) -> bool:
    """CNPJ (also the new one, with letters) or CPF."""
    c = [ord(x) - 48 for x in s.upper() if x.isalnum()]
    if len(c) == 11:
        w = [range(10, 1, -1), range(11, 1, -1)]
    elif len(c) == 14:
        w = [[5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]]
    else:
        return False
    if len(set(c)) == 1 or any(not 0 <= x <= 9 for x in c[-2:]):
        return False
    for k in w:
        n = len(list(k))
        r = sum(a * b for a, b in zip(c, k, strict=False)) % 11
        if c[n] != (0 if r < 2 else 11 - r):
            return False
    return True


def read_list(text: str) -> list[dict]:
    """A list typed or pasted from a spreadsheet: `name <tab> quantity <tab> unit`, or `10 un acetona`, `2x béquer`, or just the name."""
    import re

    num = r"\d+(?:[.,]\d+)?"
    out = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.split("\t")]
        if not any(cells):
            continue
        name, q, unit = cells[0], "", ""
        if len(cells) > 1:
            rest = [c for c in cells[1:] if c]
            q = next((c for c in rest if re.fullmatch(num, c)), "")
            unit = next((c for c in rest if c != q and len(c) <= 12), "")
            if re.fullmatch(num, name) and rest:  # the number came first
                q, name = name, max(rest, key=len)
                unit = next((c for c in rest if c != name and len(c) <= 12), "")
            if not q and name.lower() in ("item", "nome", "descrição", "descricao", "material"):
                continue  # the heading
        else:
            name = re.sub(r"^\s*[-•*]\s*", "", name)
            if m := re.match(rf"^({num})\s*(?:x\s+|(un|unid|unidades?|cx|caixas?|pct|pacotes?|frascos?|fr|kg|g|mg|l|ml|m|pç|peças?|par|pares|rolos?|kits?)\b\.?\s+(?:de\s+)?|\s)(.+)$", name, re.I):
                q, unit, name = m.group(1), m.group(2) or "", m.group(3)
        if name:
            out.append({"name": name.strip()[:300], "quantity": float(q.replace(",", ".")) if q else 1.0, "unit": (unit or "un")[:20]})
    return [r for r in out if r["quantity"] > 0]

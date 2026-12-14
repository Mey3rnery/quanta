"""Storage compatibility: which chemicals must not share a cabinet or shelf.

Each item gets storage classes from its GHS label (pictograms and H statements, as on the bottle or from PubChem)
and, for acids/bases/cyanides that GHS doesn't tell apart, from its name and formula. Pairs of classes that react
dangerously are flagged when both are in the same location. This follows the usual segregation tables
(e.g. NIOSH/UC "chemical storage groups"); it is a first warning, not a replacement for the SDS.
"""

import re
from itertools import combinations

from .models import Item

_ACID_NAME = re.compile(r"\bácido\b|\bacido\b|\bacid\b|\bácida\b", re.IGNORECASE)
_ACID_FORMULA = {"HCl", "HNO3", "H2SO4", "H3PO4", "HF", "HClO4", "HBr", "HI", "C2H4O2", "CH3COOH", "CH2O2", "HCOOH"}
_BASE_NAME = re.compile(r"hidr[óo]xido|hydroxide|am[ôo]nia|ammonia|\bamina\b|\bamine\b|hipoclorito|hypochlorite",
                        re.IGNORECASE)
_BASE_FORMULA = {"NaOH", "KOH", "LiOH", "NH3", "NH4OH", "Ca(OH)2", "Ba(OH)2"}
_TOXGAS_NAME = re.compile(r"cianeto|cyanide|sulfeto|sulfide|azida|azide", re.IGNORECASE)


def _h(item: Item) -> set[str]:
    return set(re.findall(r"H\d{3}", item.hazard_statements or "")) | set(re.findall(r"EUH\d{3}", item.hazard_statements or ""))


def classes(item: Item) -> set[str]:
    if item.kind == "waste":  # whatever was poured into it
        return set().union(*(classes(c) for c in item.waste))
    if item.kind not in ("chemical", "material"):
        return set()
    p, h = set(item.hazards or []), _h(item)
    formula = (item.formula or "").replace(" ", "")
    text = f"{item.name} {item.formula}"
    out = set()
    if "GHS01" in p or h & {"H200", "H201", "H202", "H203", "H204", "H205", "H240", "H241"}:
        out.add("explosive")
    if "GHS02" in p or h & {"H220", "H221", "H222", "H223", "H224", "H225", "H226", "H228", "H242", "H250", "H251", "H252"}:
        out.add("flammable")
    if "GHS03" in p or h & {"H270", "H271", "H272"}:
        out.add("oxidizer")
    if h & {"H260", "H261", "EUH014"}:
        out.add("water_reactive")
    if _ACID_NAME.search(text) or formula in _ACID_FORMULA:
        out.add("acid")
    elif _BASE_NAME.search(text) or formula in _BASE_FORMULA:
        out.add("base")
    if _TOXGAS_NAME.search(text):
        out.add("toxic_gas_with_acid")
    return out


# (class a, class b) → reason; the order of the pair doesn't matter
RULES = {
    ("flammable", "oxidizer"): "inflamável junto de oxidante: risco de incêndio",
    ("acid", "base"): "ácido junto de base: reação violenta, com calor",
    ("acid", "toxic_gas_with_acid"): "ácido junto de cianeto/sulfeto/azida: libera gás tóxico",
    ("water_reactive", "acid"): "reage com água, junto de solução aquosa (ácido)",
    ("water_reactive", "base"): "reage com água, junto de solução aquosa (base)",
    ("oxidizer", "toxic_gas_with_acid"): "oxidante junto de cianeto/sulfeto",
}


def conflicts(a: Item, b: Item) -> list[str]:
    ca, cb = classes(a), classes(b)
    out = [why for (x, y), why in RULES.items() if (x in ca and y in cb) or (y in ca and x in cb)]
    if ("explosive" in ca) != ("explosive" in cb):
        out.append("explosivo deve ficar separado de outros produtos perigosos")
    return out


def check(items: list[Item]) -> list[dict]:
    """Conflicts between active items that share a location."""
    by_loc: dict[int, list[Item]] = {}
    for it in items:
        if it.location_id and it.status == "active" and classes(it):
            by_loc.setdefault(it.location_id, []).append(it)
    out = []
    for loc_items in by_loc.values():
        for a, b in combinations(sorted(loc_items, key=lambda i: i.id), 2):
            for why in conflicts(a, b):
                out.append({"location_id": a.location_id, "location": a.location.name if a.location else "",
                            "a": {"id": a.id, "name": a.name, "code": a.code},
                            "b": {"id": b.id, "name": b.name, "code": b.code}, "reason": why})
    return out

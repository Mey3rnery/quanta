"""Crystal structures from CIF / POSCAR / XYZ, in pure Python (lattice in Å, fractional coordinates)."""

import math
import re
from dataclasses import dataclass, field

# standard atomic weights (IUPAC, abridged) — used for ATOMIC_SPECIES masses
MASSES = {
    "H": 1.008, "He": 4.0026, "Li": 6.94, "Be": 9.0122, "B": 10.81, "C": 12.011, "N": 14.007, "O": 15.999, "F": 18.998,
    "Ne": 20.180, "Na": 22.990, "Mg": 24.305, "Al": 26.982, "Si": 28.085, "P": 30.974, "S": 32.06, "Cl": 35.45, "Ar": 39.948,
    "K": 39.098, "Ca": 40.078, "Sc": 44.956, "Ti": 47.867, "V": 50.942, "Cr": 51.996, "Mn": 54.938, "Fe": 55.845,
    "Co": 58.933, "Ni": 58.693, "Cu": 63.546, "Zn": 65.38, "Ga": 69.723, "Ge": 72.630, "As": 74.922, "Se": 78.971,
    "Br": 79.904, "Kr": 83.798, "Rb": 85.468, "Sr": 87.62, "Y": 88.906, "Zr": 91.224, "Nb": 92.906, "Mo": 95.95,
    "Tc": 98.0, "Ru": 101.07, "Rh": 102.91, "Pd": 106.42, "Ag": 107.87, "Cd": 112.41, "In": 114.82, "Sn": 118.71,
    "Sb": 121.76, "Te": 127.60, "I": 126.90, "Xe": 131.29, "Cs": 132.91, "Ba": 137.33, "La": 138.91, "Ce": 140.12,
    "Pr": 140.91, "Nd": 144.24, "Pm": 145.0, "Sm": 150.36, "Eu": 151.96, "Gd": 157.25, "Tb": 158.93, "Dy": 162.50,
    "Ho": 164.93, "Er": 167.26, "Tm": 168.93, "Yb": 173.05, "Lu": 174.97, "Hf": 178.49, "Ta": 180.95, "W": 183.84,
    "Re": 186.21, "Os": 190.23, "Ir": 192.22, "Pt": 195.08, "Au": 196.97, "Hg": 200.59, "Tl": 204.38, "Pb": 207.2,
    "Bi": 208.98, "Th": 232.04, "U": 238.03,
}
# elements whose d/f shell usually gets a Hubbard U
HUBBARD_SHELL = {**{e: "3d" for e in ("Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu")},
                 **{e: "4d" for e in ("Zr", "Nb", "Mo", "Ru", "Rh", "Pd")},
                 **{e: "4f" for e in ("Ce", "Pr", "Nd", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb")},
                 **{e: "5f" for e in ("U", "Th")}}
MAGNETIC = {"Cr", "Mn", "Fe", "Co", "Ni", "Gd", "Tb", "Dy", "Ho", "Er", "Nd", "Sm", "Eu", "V"}


@dataclass
class Structure:
    cell: list[list[float]]  # 3 lattice vectors (rows), Å
    species: list[str]
    frac: list[list[float]]
    name: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def elements(self) -> list[str]:
        return list(dict.fromkeys(self.species))

    @property
    def formula(self) -> str:
        counts = {e: self.species.count(e) for e in self.elements}
        g = 0
        for c in counts.values():
            g = math.gcd(g, c)
        return "".join(f"{e}{c // g if c // g > 1 else ''}" for e, c in counts.items())

    @property
    def volume(self) -> float:
        a, b, c = self.cell
        return abs(dot(a, cross(b, c)))

    def cartesian(self) -> list[list[float]]:
        return [[sum(f[i] * self.cell[i][j] for i in range(3)) for j in range(3)] for f in self.frac]

    def to_dict(self) -> dict:
        a, b, c = (norm(v) for v in self.cell)
        al = math.degrees(math.acos(dot(self.cell[1], self.cell[2]) / (b * c)))
        be = math.degrees(math.acos(dot(self.cell[0], self.cell[2]) / (a * c)))
        ga = math.degrees(math.acos(dot(self.cell[0], self.cell[1]) / (a * b)))
        return {"name": self.name, "formula": self.formula, "natoms": len(self.species), "elements": self.elements,
                "cell": self.cell, "abc": [a, b, c], "angles": [al, be, ga], "volume": self.volume,
                "species": self.species, "frac": self.frac, "notes": self.notes}


def dot(u, v):
    return sum(x * y for x, y in zip(u, v))


def cross(u, v):
    return [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]


def norm(u):
    return math.sqrt(dot(u, u))


def cell_from_params(a, b, c, al, be, ga) -> list[list[float]]:
    al, be, ga = (math.radians(x) for x in (al, be, ga))
    ax = [a, 0.0, 0.0]
    bx = [b * math.cos(ga), b * math.sin(ga), 0.0]
    cx = c * math.cos(be)
    cy = c * (math.cos(al) - math.cos(be) * math.cos(ga)) / math.sin(ga)
    cz = math.sqrt(max(c * c - cx * cx - cy * cy, 0.0))
    clean = lambda v: [0.0 if abs(x) < 1e-10 else x for x in v]  # noqa: E731
    return [clean(ax), clean(bx), clean([cx, cy, cz])]


def reciprocal(cell) -> list[list[float]]:
    """Reciprocal vectors including the 2π factor (Å⁻¹)."""
    a, b, c = cell
    v = dot(a, cross(b, c))
    return [[2 * math.pi * x / v for x in cross(b, c)], [2 * math.pi * x / v for x in cross(c, a)],
            [2 * math.pi * x / v for x in cross(a, b)]]


def kgrid(cell, spacing: float) -> list[int]:
    """Monkhorst-Pack divisions with |b_i|/n_i ≤ spacing (Å⁻¹, 2π included): 0.2 ≈ converged-ish, 0.4 coarse."""
    return [max(1, math.ceil(norm(b) / spacing)) for b in reciprocal(cell)]


def element_of(label: str) -> str:
    m = re.match(r"([A-Z][a-z]?)", label.strip().capitalize() if label[:1].islower() else label.strip())
    if not m or m.group(1) not in MASSES:
        m2 = re.match(r"([A-Z])", label.strip().upper())
        if m2 and m2.group(1) in MASSES:
            return m2.group(1)
        raise ValueError(f"elemento desconhecido: {label}")
    return m.group(1)


# ---------------------------------------------------------------- CIF


def _num(s: str) -> float:
    return float(re.sub(r"\(\d+\)$", "", s.strip()))  # 5.4307(2) → 5.4307


def _symop(op: str):
    """'-x+1/2, y, z+1/4' → function on (x, y, z)."""
    parts = [p.strip().lower().replace(" ", "") for p in op.strip().strip("'\"").split(",")]
    if len(parts) != 3:
        raise ValueError(f"operação de simetria inválida: {op}")

    def comp(expr):
        terms = re.findall(r"([+-]?)(\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)?\*?)?([xyz])?", expr)
        coef = {"x": 0.0, "y": 0.0, "z": 0.0}
        const = 0.0
        for sign, num, var in terms:
            if not num and not var:
                continue
            s = -1.0 if sign == "-" else 1.0
            val = 1.0
            if num:
                num = num.rstrip("*")
                val = float(num.split("/")[0]) / float(num.split("/")[1]) if "/" in num else float(num)
            if var:
                coef[var] += s * val
            else:
                const += s * val
        return coef, const

    comps = [comp(p) for p in parts]
    return lambda x, y, z: [c["x"] * x + c["y"] * y + c["z"] * z + k for c, k in comps]


def _cif_tokens(line: str) -> list[str]:
    return [a or b or c for a, b, c in re.findall(r"'([^']*)'|\"([^\"]*)\"|(\S+)", line)]


def parse_cif(text: str) -> Structure:
    tags: dict[str, str] = {}
    loops: list[tuple[list[str], list[list[str]]]] = []
    lines = [ln for ln in text.splitlines()]
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if ln.lower().startswith("loop_"):
            heads, rows = [], []
            i += 1
            while i < len(lines) and lines[i].strip().startswith("_"):
                heads.append(lines[i].strip().split()[0].lower())
                i += 1
            buf: list[str] = []
            while i < len(lines):
                s = lines[i].strip()
                if not s or s.startswith("#"):
                    i += 1
                    if buf:
                        continue
                    if not s:
                        break
                    continue
                if s.startswith("_") or s.lower().startswith(("loop_", "data_")):
                    break
                buf += _cif_tokens(s)
                while len(buf) >= len(heads):
                    rows.append(buf[: len(heads)])
                    buf = buf[len(heads):]
                i += 1
            loops.append((heads, rows))
            continue
        if ln.startswith("_"):
            parts = _cif_tokens(ln)
            if len(parts) >= 2:
                tags[parts[0].lower()] = parts[1]
            elif i + 1 < len(lines) and not lines[i + 1].strip().startswith(("_", ";")):
                tags[parts[0].lower()] = lines[i + 1].strip()
                i += 1
        elif ln.lower().startswith("data_"):
            tags["data_"] = ln[5:]
        i += 1
    try:
        a, b, c = (_num(tags[f"_cell_length_{k}"]) for k in "abc")
        al, be, ga = (_num(tags[f"_cell_angle_{k}"]) for k in ("alpha", "beta", "gamma"))
    except KeyError:
        raise ValueError("CIF sem parâmetros de rede (_cell_length_a…)") from None
    cell = cell_from_params(a, b, c, al, be, ga)
    ops = [lambda x, y, z: [x, y, z]]
    sites = None
    for heads, rows in loops:
        sym = next((h for h in heads if h in ("_symmetry_equiv_pos_as_xyz", "_space_group_symop_operation_xyz")), None)
        if sym:
            ops = [_symop(r[heads.index(sym)]) for r in rows]
        if "_atom_site_fract_x" in heads:
            sites = (heads, rows)
    if sites is None:
        raise ValueError("CIF sem posições atômicas (_atom_site_fract_x…)")
    heads, rows = sites
    col = {h: heads.index(h) for h in heads}
    species, frac = [], []
    for r in rows:
        sym_el = r[col["_atom_site_type_symbol"]] if "_atom_site_type_symbol" in col else r[col.get("_atom_site_label", 0)]
        el = element_of(re.sub(r"[\d+\-]+$", "", sym_el))
        x, y, z = (_num(r[col[f"_atom_site_fract_{k}"]]) for k in "xyz")
        occ = _num(r[col["_atom_site_occupancy"]]) if "_atom_site_occupancy" in col and r[col["_atom_site_occupancy"]] not in ("?", ".") else 1.0
        for op in ops:
            p = [v % 1.0 for v in op(x, y, z)]
            p = [0.0 if abs(v - 1.0) < 1e-4 or abs(v) < 1e-4 else v for v in p]
            if not any(_same(p, q) for q in frac):
                species.append(el)
                frac.append(p)
        if occ < 0.999:
            note = f"ocupação parcial em {sym_el} ({occ}): o site foi tratado como totalmente ocupado"
            if note not in tags.get("_notes", ""):
                tags["_notes"] = tags.get("_notes", "") + "|" + note
    order = sorted(range(len(species)), key=lambda k: (list(dict.fromkeys(species)).index(species[k]), k))
    s = Structure(cell, [species[k] for k in order], [frac[k] for k in order],
                  name=tags.get("_chemical_formula_sum", tags.get("data_", "")).strip())
    s.notes = [n for n in tags.get("_notes", "").split("|") if n]
    return s


def _same(p, q, tol=1e-3) -> bool:
    return all(min(abs(a - b), 1 - abs(a - b)) < tol for a, b in zip(p, q))


# ---------------------------------------------------------------- POSCAR / XYZ


def parse_poscar(text: str) -> Structure:
    lines = [ln.split("!")[0].split("#")[0].rstrip() for ln in text.strip().splitlines()]
    name = lines[0].strip()
    scale = float(lines[1].split()[0])
    raw = [[float(x) for x in lines[k].split()[:3]] for k in (2, 3, 4)]
    # positive: multiply everything; negative: it is the cell volume in Å³
    f = scale if scale > 0 else (abs(scale) / abs(dot(raw[0], cross(raw[1], raw[2])))) ** (1 / 3)
    cell = [[x * f for x in row] for row in raw]
    k = 5
    tok = lines[k].split()
    if all(t.isdigit() for t in tok):  # VASP 4: no element line → take from the title
        elems = name.split()
        counts = [int(t) for t in tok]
    else:
        elems = tok
        counts = [int(t) for t in lines[k + 1].split()]
        k += 1
    k += 1
    if lines[k].strip()[:1] in "sS":
        k += 1  # selective dynamics
    direct = lines[k].strip()[:1] in "dD"
    k += 1
    species, frac = [], []
    inv = _inverse(cell)
    for el, n in zip(elems, counts):
        for _ in range(n):
            v = [float(x) for x in lines[k].split()[:3]]
            k += 1
            if not direct:
                v = [sum(v[j] * f * inv[j][i] for j in range(3)) for i in range(3)]
            species.append(element_of(el))
            frac.append(v)
    return Structure(cell, species, frac, name=name)


def _inverse(m):
    a, b, c = m
    det = dot(a, cross(b, c))
    cols = [cross(b, c), cross(c, a), cross(a, b)]
    # inverse of the row-vector matrix: columns are the cofactors / det
    return [[cols[j][i] / det for j in range(3)] for i in range(3)]


def parse_xyz(text: str, box: float = 15.0) -> Structure:
    lines = text.strip().splitlines()
    n = int(lines[0].split()[0])
    atoms = [lines[2 + i].split() for i in range(n)]
    pos = [[float(a[1]), float(a[2]), float(a[3])] for a in atoms]
    mins = [min(p[i] for p in pos) for i in range(3)]
    span = [max(p[i] for p in pos) - mins[i] for i in range(3)]
    size = [s + box for s in span]  # molecule in a box with ≥ box Å of vacuum
    cell = [[size[0], 0, 0], [0, size[1], 0], [0, 0, size[2]]]
    frac = [[(p[i] - mins[i] + box / 2) / size[i] for i in range(3)] for p in pos]
    s = Structure(cell, [element_of(a[0]) for a in atoms], frac, name=lines[1].strip())
    s.notes.append(f"molécula colocada numa caixa com {box:g} Å de vácuo")
    return s


def parse_structure(text: str, filename: str = "") -> Structure:
    low = filename.lower()
    t = text.lstrip()
    if low.endswith(".cif") or "_cell_length_a" in text:
        return parse_cif(text)
    if low.endswith(".xyz") or (t.split("\n", 1)[0].strip().isdigit()):
        return parse_xyz(text)
    return parse_poscar(text)


def to_cif(s: Structure) -> str:
    d = s.to_dict()
    a, b, c = d["abc"]
    al, be, ga = d["angles"]
    name = re.sub(r"\W", "_", s.name or s.formula) or "structure"
    out = [f"data_{name}", f"_chemical_formula_sum '{s.formula}'", f"_cell_length_a {a:.6f}", f"_cell_length_b {b:.6f}",
           f"_cell_length_c {c:.6f}", f"_cell_angle_alpha {al:.4f}", f"_cell_angle_beta {be:.4f}", f"_cell_angle_gamma {ga:.4f}",
           "_symmetry_space_group_name_H-M 'P 1'", "loop_", "_symmetry_equiv_pos_as_xyz", "x,y,z", "loop_",
           "_atom_site_label", "_atom_site_type_symbol", "_atom_site_fract_x", "_atom_site_fract_y", "_atom_site_fract_z"]
    count: dict[str, int] = {}
    for sp, p in zip(s.species, s.frac):
        el = element_of(sp)
        count[el] = count.get(el, 0) + 1
        out.append(f"{el}{count[el]} {el} {p[0]:.8f} {p[1]:.8f} {p[2]:.8f}")
    return "\n".join(out) + "\n"


def to_xyz(s: Structure) -> str:
    out = [str(len(s.species)), f'{s.name or s.formula} Lattice="{" ".join(f"{x:.8f}" for v in s.cell for x in v)}"']
    out += [f"{element_of(sp)} {p[0]:.8f} {p[1]:.8f} {p[2]:.8f}" for sp, p in zip(s.species, s.cartesian())]
    return "\n".join(out) + "\n"

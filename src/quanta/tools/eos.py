"""Equation of state: energy × volume points (from pw.x / OUTCAR outputs or a typed table) → Birch–Murnaghan fit.

The third-order Birch–Murnaghan E(V) is a cubic polynomial in x = V^(-2/3), so the fit is a linear least-squares
problem (no starting guess, no iterations). From the polynomial: V₀ (minimum), E₀, B₀ = V d²E/dV² and
B₀' = dB/dP, all at V₀.
"""

import math
import re
from dataclasses import dataclass, field

from .structure import Structure
from .symmetry import kpath

RY_EV = 13.605693122994
BOHR = 0.529177210903  # Å
EV_A3_GPA = 160.21766208


@dataclass
class Point:
    volume: float  # Å³ per cell
    energy: float  # eV per cell
    atoms: int | None = None
    label: str = ""
    structure: Structure | None = field(default=None, repr=False)


def _qe_point(text: str, name: str) -> Point:
    from ..data.electronic import _qe_structure

    final = re.findall(r"!\s+total energy\s+=\s+(-?\d+\.\d+)\s+Ry", text)
    if not final:
        raise ValueError(f"{name}: a saída do pw.x não tem energia total final (o cálculo terminou?)")
    vols = [(m.start(), float(m.group(1)) * BOHR ** 3) for m in re.finditer(r"unit-cell volume\s+=\s+([\d.]+)\s+\(a\.u\.\)\^3", text)]
    vols += [(m.start(), float(m.group(1))) for m in re.finditer(r"new unit-cell volume =\s+[\d.]+ a\.u\.\^3 \(\s*([\d.]+) Ang\^3", text)]
    if not vols:
        raise ValueError(f"{name}: não achei o volume da célula")
    nat = re.search(r"number of atoms/cell\s+=\s+(\d+)", text)
    _, s = _qe_structure(text)
    relaxed = "new unit-cell volume" in text
    return Point(max(vols)[1], float(final[-1]) * RY_EV, int(nat.group(1)) if nat else None, name, None if relaxed else s)


def _outcar_point(text: str, name: str) -> Point:
    vol = re.findall(r"volume of cell :\s+([\d.]+)", text)
    en = re.findall(r"energy\(sigma->0\) =\s+(-?[\d.]+)", text)
    if not vol or not en:
        raise ValueError(f"{name}: o OUTCAR não tem volume ou energia (o cálculo terminou?)")
    nat = re.search(r"NIONS =\s+(\d+)", text)
    return Point(float(vol[-1]), float(en[-1]), int(nat.group(1)) if nat else None, name)


def read_point(text: str, name: str = "") -> Point:
    if "Program PWSCF" in text[:5000]:
        return _qe_point(text, name)
    if "vasp." in text[:200] or "volume of cell" in text:
        return _outcar_point(text, name)
    raise ValueError(f"{name or 'arquivo'}: não é uma saída do pw.x (Quantum ESPRESSO) nem um OUTCAR (VASP)")


def read_table(text: str, volume_unit: str = "A3", energy_unit: str = "eV") -> list[Point]:
    """Two numbers per line (volume, energy); '#' comments, commas or tabs as separators, decimal comma accepted."""
    fv = BOHR ** 3 if volume_unit == "bohr3" else 1.0
    fe = RY_EV if energy_unit == "Ry" else (1 / 1000 if energy_unit == "meV" else 1.0)
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = [p for p in re.split(r"[;\t ]+|,(?=\s)", line) if p]
        if len(parts) == 1 and line.count(",") == 1:
            parts = line.split(",")
        try:
            v, e = (float(p.replace(",", ".")) for p in parts[:2])
        except ValueError:
            if not out:  # header line
                continue
            raise ValueError(f"linha {n}: esperava dois números (volume e energia)") from None
        out.append(Point(v * fv, e * fe, None, f"linha {n}"))
    return out


def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-300:
            raise ValueError("pontos degenerados: use volumes diferentes")
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] for i in range(n)]


def birch_murnaghan(points: list[Point]) -> dict:
    pts = sorted(points, key=lambda p: p.volume)
    if len(pts) < 5:
        raise ValueError("são necessários pelo menos 5 volumes diferentes (de preferência 7 ou mais, ±5% em torno do mínimo)")
    if len({round(p.volume, 6) for p in pts}) < len(pts):
        raise ValueError("há dois pontos com o mesmo volume")
    nats = {p.atoms for p in pts if p.atoms}
    if len(nats) > 1:
        raise ValueError("os cálculos têm números de átomos diferentes: compare células iguais")
    # polynomial in u = (V/Vref)^(-2/3), well conditioned
    vref = sum(p.volume for p in pts) / len(pts)
    us = [(p.volume / vref) ** (-2 / 3) for p in pts]
    es = [p.energy for p in pts]
    eref = min(es)
    a = [[sum(u ** (i + j) for u in us) for j in range(4)] for i in range(4)]
    b = [sum((e - eref) * u ** i for u, e in zip(us, es)) for i in range(4)]
    c = _solve(a, b)
    f = lambda u: c[0] + c[1] * u + c[2] * u * u + c[3] * u ** 3  # noqa: E731
    f1 = lambda u: c[1] + 2 * c[2] * u + 3 * c[3] * u * u  # noqa: E731
    f2 = lambda u: 2 * c[2] + 6 * c[3] * u  # noqa: E731
    f3 = 6 * c[3]
    # stationary points of f(u); the minimum in V is where f'' > 0 (u decreases with V, but d²E/dV² ∝ f'' at f' = 0)
    disc = c[2] ** 2 - 3 * c[1] * c[3]
    roots = []
    if abs(c[3]) < 1e-14:
        if abs(c[2]) > 1e-14:
            roots = [-c[1] / (2 * c[2])]
    elif disc >= 0:
        roots = [(-c[2] + s * math.sqrt(disc)) / (3 * c[3]) for s in (1, -1)]
    roots = [u for u in roots if u > 0 and f2(u) > 0]
    if not roots:
        raise ValueError("as energias não têm um mínimo: o intervalo de volumes precisa ter o mínimo no meio")
    u0 = min(roots, key=lambda u: abs(u - 1))
    v0 = vref * u0 ** (-1.5)
    # derivatives with respect to V (chain rule, f' = 0 at u0)
    du = -(2 / 3) * u0 / v0
    d2u = (10 / 9) * u0 / v0 ** 2
    e2 = f2(u0) * du ** 2
    e3 = f3 * du ** 3 + 3 * f2(u0) * du * d2u
    b0 = v0 * e2
    b0p = -1 - v0 * e3 / e2
    fit = [eref + f((p.volume / vref) ** (-2 / 3)) for p in pts]
    resid = [e - y for e, y in zip(es, fit)]
    rms = math.sqrt(sum(r * r for r in resid) / len(resid))
    nat = nats.pop() if nats else None
    vmin, vmax = pts[0].volume, pts[-1].volume
    curve_v = [vmin + (vmax - vmin) * (i / 120) * 1.1 - (vmax - vmin) * 0.05 for i in range(121)]
    out = {
        "V0_A3": v0, "E0_eV": eref + f(u0), "B0_GPa": b0 * EV_A3_GPA, "B0_prime": b0p,
        "rms_meV": rms * 1000, "atoms": nat, "V0_per_atom_A3": v0 / nat if nat else None,
        "points": [{"label": p.label, "V_A3": p.volume, "E_eV": p.energy, "residual_meV": r * 1000} for p, r in zip(pts, resid)],
        "curve": [[v, eref + f((v / vref) ** (-2 / 3))] for v in curve_v if v > 0],
        "notes": [],
    }
    if not vmin < v0 < vmax:
        out["notes"].append("o mínimo ficou fora dos volumes calculados: estenda o intervalo para esse lado")
    elif min(v0 - vmin, vmax - v0) < 0.15 * (vmax - vmin):
        out["notes"].append("o mínimo está perto da borda: acrescente volumes desse lado para um B₀ mais confiável")
    if (vmax - vmin) / v0 < 0.04:
        out["notes"].append("intervalo de volumes estreito (< 4%): B₀' fica impreciso; use cerca de ±5% em torno de V₀")
    if rms * 1000 > 1 * (nat or 1):
        out["notes"].append("resíduo alto: confira a convergência (ecut, pontos k) e se todos os pontos são do mesmo cálculo")
    if not 1 < b0p < 10:
        out["notes"].append(f"B₀' = {b0p:.2f} é fora do comum (tipicamente 3–6): pontos com ruído ou intervalo inadequado")
    out.update(_lattice(pts, v0))
    return out


def _lattice(pts: list[Point], v0: float) -> dict:
    """Lattice constants at V₀ when every point is the same cell, uniformly scaled (a series of scf runs)."""
    ss = [p.structure for p in pts]
    if any(s is None for s in ss):
        return {}

    def shape(s):
        k = abs(_det(s.cell)) ** (1 / 3)
        return [x / k for row in s.cell for x in row]

    ref = shape(ss[0])
    if any(max(abs(a - b) for a, b in zip(shape(s), ref)) > 1e-4 for s in ss[1:]):
        return {"lattice_note": "as células não são a mesma forma em escala: só V₀ vale"}
    s = ss[0]
    try:
        kp = kpath(s)
    except Exception:
        return {}
    k = (v0 / abs(_det(s.cell))) ** (1 / 3)
    lat = kp.lattice
    lens = [math.sqrt(sum(x * x for x in v)) * k for v in lat.conv]
    return {"lattice": {"system": lat.system, "kind": lat.kind, "variant": lat.variant,
                        "a": lens[0], "b": lens[1], "c": lens[2]}}


def _det(m) -> float:
    return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))

"""Fermi surface from a band grid (XCrySDen .bxsf, written by QE fs.x, by VASP tools, Wannier90…).

Pure Python: marching tetrahedra on the periodic grid, then every triangle is moved into the first Brillouin zone.
"""

import math
import re

from .readers import Column, NotMine, Parsed, decode

# the 6 tetrahedra of a cube (corners as (i, j, k) offsets), all sharing the main diagonal 0–7
CUBE = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (0, 0, 1), (1, 0, 1), (0, 1, 1), (1, 1, 1)]
TETRA = [(0, 1, 3, 7), (0, 1, 5, 7), (0, 2, 3, 7), (0, 2, 6, 7), (0, 4, 5, 7), (0, 4, 6, 7)]


def read_bxsf(text: str) -> dict:
    if "BEGIN_BLOCK_BANDGRID_3D" not in text:
        raise NotMine
    ef = re.search(r"Fermi Energy:\s*(-?[\d.Ee+-]+)", text)
    body = text.split("BANDGRID_3D", 2)[-1]  # after BEGIN_BANDGRID_3D… (name varies)
    head = re.match(r"\w*\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+((?:-?[\d.Ee+-]+\s+){12})", body)
    if not head:
        raise ValueError("cabeçalho do .bxsf não reconhecido")
    nb, nx, ny, nz = (int(head.group(i)) for i in range(1, 5))
    v = [float(x) for x in head.group(5).split()]
    origin, span = v[:3], [v[3:6], v[6:9], v[9:12]]
    bands = []
    for m in re.finditer(r"BAND:\s*(\d+)\s+(.*?)(?=BAND:|END_BANDGRID)", body[head.end():], re.S):
        vals = [float(x) for x in m.group(2).split()]
        if len(vals) != nx * ny * nz:
            raise ValueError(f"banda {m.group(1)} com {len(vals)} valores, esperava {nx * ny * nz}")
        bands.append((int(m.group(1)), vals))
    if not bands:
        raise ValueError(".bxsf sem bandas")
    return {"fermi": float(ef.group(1)) if ef else None, "n": (nx, ny, nz), "origin": origin, "span": span,
            "bands": bands, "declared": nb}


def parsed_bxsf(raw: bytes, name: str) -> Parsed:
    g = read_bxsf(decode(raw))
    ef = g["fermi"]
    cols = [Column("Banda", "", [b for b, _ in g["bands"]]), Column("E mín", "eV", [min(v) for _, v in g["bands"]]),
            Column("E máx", "eV", [max(v) for _, v in g["bands"]])]
    meta = {"fermi_eV": ef, "bands": len(g["bands"]), "grid": "×".join(map(str, g["n"]))}
    notes = []
    if ef is None:
        notes.append("o arquivo não traz a energia de Fermi")
    else:
        cross = [b for b, v in g["bands"] if min(v) < ef < max(v)]
        meta["bands_crossing"] = ", ".join(map(str, cross)) or "nenhuma"
        if not cross:
            notes.append("nenhuma banda cruza E_F: isolante ou semicondutor, não há superfície de Fermi")
    return Parsed("bxsf", "fermi_surface", cols, meta, 0, [1, 2], notes=notes)


def _interp(p, q, a, b, level):
    t = (level - a) / (b - a)
    return [p[i] + t * (q[i] - p[i]) for i in range(3)]


def _tetra(pts, vals, level, out):
    below = [i for i in range(4) if vals[i] < level]
    above = [i for i in range(4) if vals[i] >= level]
    if not below or not above:
        return
    e = lambda i, j: _interp(pts[i], pts[j], vals[i], vals[j], level)  # noqa: E731
    if len(below) == 1 or len(above) == 1:
        lone, rest = (below[0], above) if len(below) == 1 else (above[0], below)
        out.append([e(lone, rest[0]), e(lone, rest[1]), e(lone, rest[2])])
    else:
        a, b = below
        c, d = above
        p1, p2, p3, p4 = e(a, c), e(a, d), e(b, d), e(b, c)
        out.append([p1, p2, p3])
        out.append([p1, p3, p4])


def surface(g: dict, band: int, level: float | None = None, max_n: int = 24, rec=None) -> list:
    """Triangles (Cartesian, units of the grid's span vectors) of E(k) = level for one band of the grid."""
    vals = dict(g["bands"])[band]
    nx, ny, nz = g["n"]
    level = g["fermi"] if level is None else level
    # periodic general grid: the last point repeats the first; keep a stride so the mesh stays light
    step = max(1, math.ceil((max(nx, ny, nz) - 1) / max_n))
    E = lambda i, j, k: vals[(i * ny + j) * nz + k]  # noqa: E731  (z runs fastest)
    sp, o = g["span"], g["origin"]
    cart = lambda f: [o[d] + f[0] * sp[0][d] + f[1] * sp[1][d] + f[2] * sp[2][d] for d in range(3)]  # noqa: E731
    tris: list = []
    for i in range(0, nx - 1, step):
        for j in range(0, ny - 1, step):
            for k in range(0, nz - 1, step):
                corner = [(min(i + a * step, nx - 1), min(j + b * step, ny - 1), min(k + c * step, nz - 1)) for a, b, c in CUBE]
                cv = [E(*c) for c in corner]
                if min(cv) >= level or max(cv) < level:
                    continue
                cp = [cart([c[0] / (nx - 1), c[1] / (ny - 1), c[2] / (nz - 1)]) for c in corner]
                for t in TETRA:
                    _tetra([cp[x] for x in t], [cv[x] for x in t], level, tris)
    return fold(tris, sp if rec is None else rec)


def fold(tris: list, rec) -> list:
    """Move each triangle (by its centroid) into the first Brillouin zone of the lattice spanned by rec."""
    gs = []
    for a in range(-2, 3):
        for b in range(-2, 3):
            for c in range(-2, 3):
                if a or b or c:
                    gs.append([a * rec[0][d] + b * rec[1][d] + c * rec[2][d] for d in range(3)])
    out = []
    for t in tris:
        c = [sum(p[d] for p in t) / 3 for d in range(3)]
        for _ in range(4):  # a few greedy steps reach the zone from anywhere in the parallelepiped
            best = min(gs, key=lambda G: sum((c[d] - G[d]) ** 2 for d in range(3)))
            if sum((c[d] - best[d]) ** 2 for d in range(3)) >= sum(x * x for x in c) - 1e-12:
                break
            c = [c[d] - best[d] for d in range(3)]
            t = [[p[d] - best[d] for d in range(3)] for p in t]
        out.append([[round(x, 4) for x in p] for p in t])
    return out


def zone(rec) -> dict:
    """First Brillouin zone of the grid's reciprocal vectors, with the high-symmetry points of the lattice."""
    from ..tools.structure import Structure, cross, dot
    from ..tools.symmetry import kpath
    from ..tools.view import brillouin_zone

    bz = brillouin_zone(rec)
    # direct lattice (units of a, when rec is in 2π/a): a_i = (b_j × b_k) / (b_i · (b_j × b_k))
    vol = dot(rec[0], cross(rec[1], rec[2]))
    cell = [[x / vol for x in cross(rec[(i + 1) % 3], rec[(i + 2) % 3])] for i in range(3)]
    try:
        kp = kpath(Structure(cell, ["H"], [[0.0, 0.0, 0.0]]))
        # kpath's Cartesian points carry 2π and refer to its standard cell; keep those that fall on the zone
        bz["points"] = {k: [round(x / (2 * math.pi), 5) for x in v] for k, v in kp.cart.items()}
    except Exception:  # noqa: BLE001 — the labels are a bonus
        bz["points"] = {"Γ": [0.0, 0.0, 0.0]}
    return bz

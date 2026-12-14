"""Geometry for the 3D viewer: atoms and bonds of a cell, and the first Brillouin zone with the k path.

Pure Python (no numpy): the zone is the Wigner-Seitz cell of the reciprocal lattice, found by intersecting the
bisecting planes of the nearest reciprocal lattice vectors.
"""

import itertools
import math

from .structure import Structure, cross, dot, norm, reciprocal

# covalent radii (Å, Cordero 2008) for bonds; others default to 1.5
COVALENT = {
    "H": 0.31, "He": 0.28, "Li": 1.28, "Be": 0.96, "B": 0.84, "C": 0.76, "N": 0.71, "O": 0.66, "F": 0.57, "Ne": 0.58,
    "Na": 1.66, "Mg": 1.41, "Al": 1.21, "Si": 1.11, "P": 1.07, "S": 1.05, "Cl": 1.02, "Ar": 1.06, "K": 2.03, "Ca": 1.76,
    "Sc": 1.70, "Ti": 1.60, "V": 1.53, "Cr": 1.39, "Mn": 1.39, "Fe": 1.32, "Co": 1.26, "Ni": 1.24, "Cu": 1.32,
    "Zn": 1.22, "Ga": 1.22, "Ge": 1.20, "As": 1.19, "Se": 1.20, "Br": 1.20, "Kr": 1.16, "Rb": 2.20, "Sr": 1.95,
    "Y": 1.90, "Zr": 1.75, "Nb": 1.64, "Mo": 1.54, "Tc": 1.47, "Ru": 1.46, "Rh": 1.42, "Pd": 1.39, "Ag": 1.45,
    "Cd": 1.44, "In": 1.42, "Sn": 1.39, "Sb": 1.39, "Te": 1.38, "I": 1.39, "Xe": 1.40, "Cs": 2.44, "Ba": 2.15,
    "La": 2.07, "Ce": 2.04, "Pr": 2.03, "Nd": 2.01, "Sm": 1.98, "Eu": 1.98, "Gd": 1.96, "Tb": 1.94, "Dy": 1.92,
    "Ho": 1.92, "Er": 1.89, "Tm": 1.90, "Yb": 1.87, "Lu": 1.87, "Hf": 1.75, "Ta": 1.70, "W": 1.62, "Re": 1.51,
    "Os": 1.44, "Ir": 1.41, "Pt": 1.36, "Au": 1.36, "Hg": 1.32, "Tl": 1.45, "Pb": 1.46, "Bi": 1.48, "U": 1.96,
}
EPS = 1e-6


def _vm(f, cell):
    return [sum(f[i] * cell[i][j] for i in range(3)) for j in range(3)]


def atoms_and_bonds(s: Structure, max_atoms: int = 400) -> dict:
    """Atoms of the cell (plus their copies on the faces, edges and corners) and the bonds between them."""
    shown = []
    for el, f in zip(s.species, s.frac):
        f = [x % 1.0 for x in f]
        f = [0.0 if abs(x - 1) < 1e-4 else x for x in f]
        # copies at 1 for coordinates sitting at 0, so the cell looks complete
        for sh in itertools.product(*[(0, 1) if abs(x) < 1e-4 else (0,) for x in f]):
            shown.append((el, [x + d for x, d in zip(f, sh)]))
        if len(shown) > max_atoms:
            break
    atoms = [{"el": el, "xyz": [round(v, 4) for v in _vm(f, s.cell)]} for el, f in shown[:max_atoms]]
    bonds = []
    for i, j in itertools.combinations(range(len(atoms)), 2):
        a, b = atoms[i], atoms[j]
        d = norm([p - q for p, q in zip(a["xyz"], b["xyz"])])
        if 0.4 < d < 1.15 * (COVALENT.get(a["el"], 1.5) + COVALENT.get(b["el"], 1.5)):
            bonds.append([i, j])
    return {"cell": [[round(v, 5) for v in r] for r in s.cell], "atoms": atoms, "bonds": bonds[:3000]}


def brillouin_zone(rec) -> dict:
    """Wigner-Seitz cell of the reciprocal lattice rec (rows, Å⁻¹ with 2π): vertices and faces (vertex indices)."""
    gs = []
    for n in itertools.product(range(-2, 3), repeat=3):
        if any(n):
            g = _vm(n, rec)
            gs.append((g, dot(g, g) / 2))
    gs.sort(key=lambda t: t[1])
    gs = gs[:40]  # the zone is bounded by the nearest ones; 40 is plenty for any lattice
    verts = []
    for (g1, h1), (g2, h2), (g3, h3) in itertools.combinations(gs, 3):
        d = dot(g1, cross(g2, g3))
        if abs(d) < 1e-9:
            continue
        # Cramer: k = (h1 (g2×g3) + h2 (g3×g1) + h3 (g1×g2)) / (g1·(g2×g3))
        c1, c2, c3 = cross(g2, g3), cross(g3, g1), cross(g1, g2)
        k = [(h1 * c1[i] + h2 * c2[i] + h3 * c3[i]) / d for i in range(3)]
        if all(dot(k, g) <= h + EPS * max(1, h) for g, h in gs) and all(norm([a - b for a, b in zip(k, v)]) > 1e-5 for v in verts):
            verts.append(k)
    faces = []
    for g, h in gs:
        on = [i for i, v in enumerate(verts) if abs(dot(v, g) - h) < 1e-5 * max(1, h)]
        if len(on) < 3:
            continue
        c = [sum(verts[i][j] for i in on) / len(on) for j in range(3)]
        u = [a - b for a, b in zip(verts[on[0]], c)]
        w = cross(g, u)
        on.sort(key=lambda i: math.atan2(dot([a - b for a, b in zip(verts[i], c)], w) / norm(w),
                                         dot([a - b for a, b in zip(verts[i], c)], u) / norm(u)))
        faces.append(on)
    return {"vertices": [[round(x, 5) for x in v] for v in verts], "faces": faces, "rec": [[round(x, 5) for x in r] for r in rec]}


def view(s: Structure, kp=None) -> dict:
    out = {"crystal": atoms_and_bonds(s)}
    if kp is not None:
        rec = reciprocal(kp.lattice.prim)
        bz = brillouin_zone(rec)
        bz["points"] = {k: [round(x, 5) for x in v] for k, v in kp.cart.items()}
        bz["path"] = kp.path
        out["bz"] = bz
    return out

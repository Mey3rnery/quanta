"""Bravais lattice and high-symmetry k-path, in pure Python.

Convention: W. Setyawan & S. Curtarolo, Comput. Mater. Sci. 49, 299 (2010) — the same labels used by
AFLOW, Materials Project and pymatgen's default k-path.

Steps: primitive cell from the atoms (pure translations) → Delaunay (Selling) reduction → lattice automorphisms
(small integer matrices) that keep the metric → keep those that also map the atoms onto themselves (the
crystal's point group) → crystal system from its rotation axes → conventional cell from those axes and the
centring → SC standard primitive cell → labelled points and path.
"""

import itertools
import math
from dataclasses import dataclass, field

from .structure import Structure, cross, dot, norm, reciprocal

SYMPREC = 1e-2  # Å, for positions and the metric


# ---------------------------------------------------------------- tiny linear algebra (rows = vectors)


def det3(m) -> float:
    return dot(m[0], cross(m[1], m[2]))


def inv3(m):
    d = det3(m)
    c = [cross(m[1], m[2]), cross(m[2], m[0]), cross(m[0], m[1])]  # columns of the inverse
    return [[c[j][i] / d for j in range(3)] for i in range(3)]


def vm(v, m):  # row vector × matrix
    return [sum(v[k] * m[k][j] for k in range(3)) for j in range(3)]


def mv(m, v):  # matrix × column vector
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def mm(a, b):
    return [vm(r, b) for r in a]


def add(u, v):
    return [x + y for x, y in zip(u, v)]


def sub(u, v):
    return [x - y for x, y in zip(u, v)]


def scale(u, s):
    return [x * s for x in u]


def angle(u, v) -> float:
    c = dot(u, v) / (norm(u) * norm(v))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _wrap(d):
    return [x - round(x) for x in d]


def _is_lattice(q, eps=1e-6) -> bool:
    return all(abs(x - round(x)) < eps for x in q)


# ---------------------------------------------------------------- atoms


def _maps(cell, species, frac, w, t, tol) -> bool:
    """Does x → W·x + t map every atom onto an atom of the same element?"""
    for sp, f in zip(species, frac):
        g = add(mv(w, f), t)
        for sp2, f2 in zip(species, frac):
            if sp2 == sp and norm(vm(_wrap(sub(g, f2)), cell)) < tol:
                break
        else:
            return False
    return True


def _rare(species):
    counts = {e: species.count(e) for e in dict.fromkeys(species)}
    rare = min(counts, key=counts.get)
    return [i for i, e in enumerate(species) if e == rare]


def _translations(cell, species, frac, w, tol):
    """Translations t such that W·x + t is a symmetry (tried from the rarest element)."""
    idx = _rare(species)
    g0 = mv(w, frac[idx[0]])
    out = []
    for j in idx:
        t = _wrap(sub(frac[j], g0))
        if _maps(cell, species, frac, w, t, tol):
            out.append(t)
    return out


def _pick_basis(vecs, volume):
    """Three lattice vectors (from short candidates, sorted by length) spanning a cell of the given volume."""
    vecs = sorted(vecs, key=norm)
    for trio in itertools.combinations(vecs[:30], 3):
        if abs(abs(det3(trio)) - volume) < 1e-4 * volume:
            return [list(v) for v in trio]
    raise ValueError("não encontrei uma base para a rede")


def primitive(cell, species, frac, tol=SYMPREC):
    eye = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    ts = [t for t in _translations(cell, species, frac, eye, tol) if norm(vm(t, cell)) > tol]
    if not ts:
        return cell, species, [[x % 1.0 for x in f] for f in frac]
    vol = abs(det3(cell)) / (len(ts) + 1)
    cands = []
    for t in ts + [[0.0, 0.0, 0.0]]:
        for n in itertools.product((-1, 0, 1), repeat=3):
            v = vm(add(t, n), cell)
            if norm(v) > tol:
                cands.append(v)
    p = _pick_basis(cands, vol)
    if det3(p) < 0:
        p = [scale(v, -1) for v in p]
    pinv = inv3(p)
    sp2, fr2 = [], []
    for sp, f in zip(species, frac):
        g = [x % 1.0 for x in vm(vm(f, cell), pinv)]
        if not any(s == sp and norm(vm(_wrap(sub(g, h)), p)) < tol for s, h in zip(sp2, fr2)):
            sp2.append(sp)
            fr2.append(g)
    return p, sp2, fr2


def delaunay(cell):
    """Selling reduction; returns the 4 superbase vectors (pairwise non-acute)."""
    b = [list(v) for v in cell] + [scale(add(add(cell[0], cell[1]), cell[2]), -1)]
    eps = 1e-8 * max(dot(v, v) for v in b)
    for _ in range(1000):
        for i, j in itertools.combinations(range(4), 2):
            if dot(b[i], b[j]) > eps:
                for k in range(4):
                    if k not in (i, j):
                        b[k] = add(b[k], b[i])
                b[i] = scale(b[i], -1)
                break
        else:
            return b
    raise ValueError("redução de Delaunay não convergiu")


def reduce_cell(cell):
    b = delaunay(cell)
    vol = abs(det3(cell))
    cands = b + [add(b[0], b[1]), add(b[1], b[2]), add(b[2], b[0])]
    r = _pick_basis(cands, vol)
    return r if det3(r) > 0 else [scale(v, -1) for v in r]


# ---------------------------------------------------------------- point group


def metric(cell):
    return [[dot(u, v) for v in cell] for u in cell]


def lattice_ops(cell, tol=SYMPREC):
    """Integer matrices M (b_i → Σ M_ij b_j), entries in −2…2, that keep the metric of a reduced cell."""
    g = metric(cell)
    lens = [norm(v) for v in cell]
    rows = [r for r in itertools.product(range(-2, 3), repeat=3) if any(r)]
    rg = {r: vm(r, g) for r in rows}
    cand = [[r for r in rows if abs(dot(rg[r], r) - g[i][i]) <= 2 * tol * lens[i] + tol * tol] for i in range(3)]
    ops = []
    for r0 in cand[0]:
        for r1 in cand[1]:
            if abs(dot(rg[r0], r1) - g[0][1]) > 2 * tol * max(lens[0], lens[1]):
                continue
            for r2 in cand[2]:
                if abs(dot(rg[r0], r2) - g[0][2]) > 2 * tol * max(lens[0], lens[2]):
                    continue
                if abs(dot(rg[r1], r2) - g[1][2]) > 2 * tol * max(lens[1], lens[2]):
                    continue
                m = [list(r0), list(r1), list(r2)]
                if abs(round(det3(m))) == 1:
                    ops.append(m)
    return ops


def _t(m):
    return [list(r) for r in zip(*m)]


def _proper(w):
    return w if round(det3(w)) == 1 else [[-x for x in r] for r in w]


def _order(w) -> int:
    return {3: 1, -1: 2, 0: 3, 1: 4, 2: 6}[round(w[0][0] + w[1][1] + w[2][2])]


def _axis(w):
    """Integer direction u with W·u = u (W proper, not the identity)."""
    k = [[w[i][j] - (1 if i == j else 0) for j in range(3)] for i in range(3)]
    for r1, r2 in itertools.combinations(k, 2):
        u = [round(x) for x in cross(r1, r2)]
        if any(u):
            g = math.gcd(math.gcd(abs(u[0]), abs(u[1])), abs(u[2]))
            u = [x // g for x in u]
            first = next(x for x in u if x)
            return [-x for x in u] if first < 0 else u
    raise ValueError("eixo de rotação indefinido")


@dataclass
class Rot:
    w: list  # proper rotation acting on lattice coordinates
    order: int
    axis: list  # integer, in the reduced basis


def rotations(ops) -> list[Rot]:
    seen, out = set(), []
    for m in ops:
        w = _proper(_t(m))
        key = tuple(map(tuple, w))
        if key in seen:
            continue
        seen.add(key)
        o = _order(w)
        if o > 1:
            out.append(Rot(w, o, _axis(w)))
    return out


# ---------------------------------------------------------------- conventional cell


@dataclass
class Lattice:
    system: str  # cubic, hexagonal, trigonal, tetragonal, orthorhombic, monoclinic, triclinic
    kind: str  # SC lattice: CUB FCC BCC TET BCT ORC ORCF ORCI ORCC HEX RHL MCL MCLC TRI
    variant: str  # e.g. BCT1, ORCF2, MCLC3, TRI1a
    conv: list  # conventional vectors (Cartesian, Å)
    prim: list  # SC standard primitive vectors (Cartesian, Å)
    species: list
    frac: list  # atoms in prim
    point_group_order: int
    notes: list = field(default_factory=list)


def _apply(w, c):
    return [round(x) for x in mv(w, c)]


def _cart(c, basis):
    return vm(c, basis)


def _small(basis, n=3):
    for c in itertools.product(range(-n, n + 1), repeat=3):
        if any(c):
            yield list(c), _cart(c, basis)


def _shortest_perp(basis, axis_cart, tol):
    u = scale(axis_cart, 1 / norm(axis_cart))
    best = None
    for c, v in _small(basis):
        if abs(dot(v, u)) < tol and (best is None or norm(v) < norm(best[1]) - 1e-9):
            best = (c, v)
    return best[0]


def _plane_basis(basis, axis_cart, tol):
    """Gauss-reduced 2D basis of the lattice plane perpendicular to the axis."""
    u = scale(axis_cart, 1 / norm(axis_cart))
    vs = sorted([(c, v) for c, v in _small(basis) if abs(dot(v, u)) < tol], key=lambda cv: norm(cv[1]))
    p = vs[0]
    for q in vs[1:]:
        if norm(cross(p[1], q[1])) > 1e-6 * norm(p[1]) * norm(q[1]):
            return p[0], q[0]
    raise ValueError("plano da rede indefinido")


def _right(a, b, c, basis):
    return det3([_cart(a, basis), _cart(b, basis), _cart(c, basis)]) > 0


def _neg(c):
    return [-x for x in c]


def analyze(s: Structure, tol: float = SYMPREC) -> Lattice:
    cell, species, frac = primitive(s.cell, s.species, s.frac, tol)
    red = reduce_cell(cell)
    rinv = inv3(red)
    frac = [[x % 1.0 for x in vm(vm(f, cell), rinv)] for f in frac]
    notes = []
    mops = lattice_ops(red, tol)
    if len(species) <= 400:
        ops = [m for m in mops if _translations(red, species, frac, _t(m), tol)]
    else:
        ops = mops
        notes.append("muitos átomos: usei só a simetria da rede (não a dos átomos)")
    rots = rotations(ops)
    by = {o: [r for r in rots if r.order == o] for o in (2, 3, 4, 6)}
    vol = abs(det3(red))
    C = lambda c: _cart(c, red)  # noqa: E731

    def centring(a, b, c):
        return round(abs(det3([C(a), C(b), C(c)])) / vol)

    def member(*terms):  # Σ coefficient·vector (coordinates in the reduced basis) is a lattice vector?
        q = [0.0, 0.0, 0.0]
        for k, v in terms:
            q = add(q, scale(v, k))
        return _is_lattice(q)

    if len(by[3]) >= 8:  # cubic: 4-fold (or, in T/Th, 2-fold) axes along the cube edges
        axes = [r.axis for r in (by[4] if by[4] else by[2])]
        axes = list({tuple(a): a for a in axes}.values())[:3]
        a, b, c = axes
        if not _right(a, b, c, red):
            c = _neg(c)
        n = centring(a, b, c)
        kind = {1: "CUB", 2: "BCC", 4: "FCC"}[n]
        system = "cubic"
    elif by[6] or by[3]:
        r3 = (by[6] or by[3])[0]
        cax = r3.axis
        w3 = r3.w if r3.order == 3 else mm(r3.w, r3.w)  # 120° rotation
        a = _shortest_perp(red, C(cax), tol)
        b = _apply(w3, a)
        if not _right(a, b, cax, red):
            b = _apply(w3, b)
        c = cax
        if not _right(a, b, c, red):
            c = _neg(c)
        system = "hexagonal" if by[6] else "trigonal"
        if centring(a, b, c) == 1:  # trigonal crystals on a hexagonal lattice use the HEX path
            kind = "HEX"
        else:
            kind = "RHL"
            if not member((2 / 3, a), (1 / 3, b), (1 / 3, c)):  # reverse → obverse setting
                a, b = _neg(a), _neg(b)
            if not member((2 / 3, a), (1 / 3, b), (1 / 3, c)):
                raise ValueError("rede romboédrica inconsistente")
    elif by[4]:
        r4 = by[4][0]
        c = r4.axis
        a = _shortest_perp(red, C(c), tol)
        b = _apply(r4.w, a)
        if not _right(a, b, c, red):
            b = _apply(r4.w, _apply(r4.w, b))
        kind = {1: "TET", 2: "BCT"}[centring(a, b, c)]
        system = "tetragonal"
    elif len(by[2]) >= 3:
        a, b, c = [r.axis for r in by[2][:3]]
        n = centring(a, b, c)
        system = "orthorhombic"
        if n == 1:
            kind = "ORC"
        elif n == 4:
            kind = "ORCF"
        elif member((0.5, a), (0.5, b), (0.5, c)):
            kind = "ORCI"
        else:
            kind = "ORCC"
            if member((0.5, b), (0.5, c)):  # A → C
                a, b, c = b, c, a
            elif member((0.5, a), (0.5, c)):  # B → C
                a, b, c = c, a, b
        L = lambda x: norm(C(x))  # noqa: E731
        if kind == "ORCC":
            if L(a) > L(b):
                a, b = b, a
        else:
            a, b, c = sorted([a, b, c], key=L)
        if not _right(a, b, c, red):
            c = _neg(c)
    elif by[2]:
        system = "monoclinic"
        a = by[2][0].axis  # SC: the unique axis is a; α (between b and c) < 90°
        p, q = _plane_basis(red, C(a), tol)
        if centring(a, p, q) == 1:
            kind = "MCL"
            b, c = sorted([p, q], key=lambda x: norm(C(x)))
        else:
            kind = "MCLC"
            pq = add(p, q)
            b, c = (p, q) if member((0.5, a), (0.5, p)) else (q, p) if member((0.5, a), (0.5, q)) else (pq, p)
            for _ in range(50):  # shortest c + k·b, then shortest b + 2k·c (keeps (a+b)/2 a lattice vector)
                cb, cc = C(b), C(c)
                k = round(dot(cc, cb) / dot(cb, cb))
                c = [x - k * y for x, y in zip(c, b)]
                cc = C(c)
                k2 = round(dot(cb, cc) / (2 * dot(cc, cc)))
                b = [x - 2 * k2 * y for x, y in zip(b, c)]
                if k == 0 and k2 == 0:
                    break
        if dot(C(b), C(c)) < 0:
            c = _neg(c)
        if not _right(a, b, c, red):
            a = _neg(a)
    else:
        system, kind = "triclinic", "TRI"
        a, b, c = [1, 0, 0], [0, 1, 0], [0, 0, 1]

    conv = [C(a), C(b), C(c)]
    if kind in ("CUB", "FCC", "BCC", "TET", "BCT", "ORC", "ORCF", "ORCI", "ORCC"):
        conv = _tidy(conv)
    if kind == "TRI":
        prim, variant = _tri(red)
    else:
        prim = _primitive_sc(kind, conv)
        variant = _variant(kind, conv, prim)
    pinv = inv3(prim)
    pf = [[round(x % 1.0, 10) % 1.0 for x in vm(vm(f, red), pinv)] for f in frac]
    return Lattice(system, kind, variant, conv, prim, species, pf, len(ops), notes)


def _tidy(conv):
    """Among sign changes and swaps of equally long axes (symmetries of a 90° cell), the one closest to x, y, z."""
    best, score = conv, -math.inf
    for perm in itertools.permutations(range(3)):
        if any(abs(norm(conv[perm[i]]) - norm(conv[i])) > 1e-6 for i in range(3)):
            continue
        for signs in itertools.product((1, -1), repeat=3):
            m = [scale(conv[perm[i]], signs[i]) for i in range(3)]
            sc = m[0][0] + m[1][1] + m[2][2]
            if det3(m) > 0 and sc > score + 1e-9:
                best, score = m, sc
    return best


def _primitive_sc(kind, conv):
    a, b, c = conv
    h = lambda *t: scale(add(add(scale(a, t[0]), scale(b, t[1])), scale(c, t[2])), 0.5)  # noqa: E731
    if kind in ("CUB", "TET", "ORC", "HEX", "MCL"):
        return [list(a), list(b), list(c)]
    if kind in ("FCC", "ORCF"):
        return [h(0, 1, 1), h(1, 0, 1), h(1, 1, 0)]
    if kind in ("BCC", "BCT", "ORCI"):
        return [h(-1, 1, 1), h(1, -1, 1), h(1, 1, -1)]
    if kind == "ORCC":
        return [h(1, -1, 0), h(1, 1, 0), list(c)]
    if kind == "MCLC":
        return [h(1, 1, 0), h(-1, 1, 0), list(c)]
    if kind == "RHL":  # hexagonal (obverse) → rhombohedral
        t = lambda x, y, z: scale(add(add(scale(a, x), scale(b, y)), scale(c, z)), 1 / 3)  # noqa: E731
        p = [t(2, 1, 1), t(-1, 1, 1), t(-1, -2, 1)]
        return p if det3(p) > 0 else [p[0], p[2], p[1]]
    raise ValueError(kind)


def _tri(red):
    """Shortest cell, sorted by length; sign flips until the reciprocal angles are all acute or all obtuse
    (the choice made by pymatgen / Materials Project, so the labels agree with theirs)."""
    a, b, c = sorted(red, key=norm)
    if det3([a, b, c]) < 0:
        c = scale(c, -1)
    choice = None
    for sa, sb, sc in ((1, 1, 1), (-1, 1, -1), (-1, -1, 1), (1, -1, -1)):  # the last one that works wins
        m = [scale(a, sa), scale(b, sb), scale(c, sc)]
        r = reciprocal(m)
        ks = [angle(r[1], r[2]), angle(r[0], r[2]), angle(r[0], r[1])]
        if all(k <= 90 for k in ks) or all(k > 90 for k in ks):
            choice = (m, ks)
    if choice is None:
        m = [a, b, c]
        r = reciprocal(m)
        choice = (m, [angle(r[1], r[2]), angle(r[0], r[2]), angle(r[0], r[1])])
    m, (ka, kb, kg) = choice
    two = abs(kg - 90) < 1e-3
    if ka > 90 and kb > 90:
        return m, "TRI2a" if two else "TRI1a"
    return m, "TRI2b" if two else "TRI1b"


def _variant(kind, conv, prim):
    a, b, c = (norm(v) for v in conv)
    if kind == "BCT":
        return "BCT1" if c < a else "BCT2"
    if kind == "ORCF":
        x, y = 1 / a**2, 1 / b**2 + 1 / c**2
        return "ORCF3" if abs(x - y) < 1e-4 * x else "ORCF1" if x > y else "ORCF2"
    if kind == "RHL":
        return "RHL1" if angle(prim[0], prim[1]) < 90 else "RHL2"
    if kind == "MCLC":
        rec = reciprocal(prim)
        kg = angle(rec[0], rec[1])
        if abs(kg - 90) < 1e-3:
            return "MCLC2"
        if kg > 90:
            return "MCLC1"
        al = math.radians(angle(conv[1], conv[2]))
        v = b * math.cos(al) / c + b**2 * math.sin(al) ** 2 / a**2
        return "MCLC4" if abs(v - 1) < 1e-4 else "MCLC3" if v < 1 else "MCLC5"
    return kind


# ---------------------------------------------------------------- Setyawan–Curtarolo points and paths


def sc_points(lat: Lattice) -> tuple[dict, list]:
    a, b, c = (norm(v) for v in lat.conv)
    v = lat.variant
    G = [0.0, 0.0, 0.0]
    h = 0.5
    if v == "CUB":
        return ({"Γ": G, "M": [h, h, 0], "R": [h, h, h], "X": [0, h, 0]},
                [["Γ", "X", "M", "Γ", "R", "X"], ["M", "R"]])
    if v == "FCC":
        return ({"Γ": G, "K": [3 / 8, 3 / 8, 3 / 4], "L": [h, h, h], "U": [5 / 8, 1 / 4, 5 / 8], "W": [h, 1 / 4, 3 / 4],
                 "X": [h, 0, h]}, [["Γ", "X", "W", "K", "Γ", "L", "U", "W", "L", "K"], ["U", "X"]])
    if v == "BCC":
        return ({"Γ": G, "H": [h, -h, h], "P": [1 / 4, 1 / 4, 1 / 4], "N": [0, 0, h]},
                [["Γ", "H", "N", "Γ", "P", "H"], ["P", "N"]])
    if v == "TET":
        return ({"Γ": G, "A": [h, h, h], "M": [h, h, 0], "R": [0, h, h], "X": [0, h, 0], "Z": [0, 0, h]},
                [["Γ", "X", "M", "Γ", "Z", "R", "A", "Z"], ["X", "R"], ["M", "A"]])
    if v == "BCT1":
        e = (1 + c**2 / a**2) / 4
        return ({"Γ": G, "M": [-h, h, h], "N": [0, h, 0], "P": [1 / 4, 1 / 4, 1 / 4], "X": [0, 0, h], "Z": [e, e, -e],
                 "Z1": [-e, 1 - e, e]}, [["Γ", "X", "M", "Γ", "Z", "P", "N", "Z1", "M"], ["X", "P"]])
    if v == "BCT2":
        e = (1 + a**2 / c**2) / 4
        z = a**2 / (2 * c**2)
        return ({"Γ": G, "N": [0, h, 0], "P": [1 / 4, 1 / 4, 1 / 4], "Σ": [-e, e, e], "Σ1": [e, 1 - e, -e], "X": [0, 0, h],
                 "Y": [-z, z, h], "Y1": [h, h, -z], "Z": [h, h, -h]},
                [["Γ", "X", "Y", "Σ", "Γ", "Z", "Σ1", "N", "P", "Y1", "Z"], ["X", "P"]])
    if v == "ORC":
        return ({"Γ": G, "R": [h, h, h], "S": [h, h, 0], "T": [0, h, h], "U": [h, 0, h], "X": [h, 0, 0], "Y": [0, h, 0],
                 "Z": [0, 0, h]}, [["Γ", "X", "S", "Y", "Γ", "Z", "U", "R", "T", "Z"], ["Y", "T"], ["U", "X"], ["S", "R"]])
    if v in ("ORCF1", "ORCF3"):
        z = (1 + a**2 / b**2 - a**2 / c**2) / 4
        e = (1 + a**2 / b**2 + a**2 / c**2) / 4
        pts = {"Γ": G, "A": [h, h + z, z], "A1": [h, h - z, 1 - z], "L": [h, h, h], "T": [1, h, h], "X": [0, e, e],
               "X1": [1, 1 - e, 1 - e], "Y": [h, 0, h], "Z": [h, h, 0]}
        if v == "ORCF1":
            return pts, [["Γ", "Y", "T", "Z", "Γ", "X", "A1", "Y"], ["T", "X1"], ["X", "A", "Z"], ["L", "Γ"]]
        return pts, [["Γ", "Y", "T", "Z", "Γ", "X", "A1", "Y"], ["X", "A", "Z"], ["L", "Γ"]]
    if v == "ORCF2":
        e = (1 + a**2 / b**2 - a**2 / c**2) / 4
        f = (1 + c**2 / b**2 - c**2 / a**2) / 4
        d = (1 + b**2 / a**2 - b**2 / c**2) / 4
        return ({"Γ": G, "C": [h, h - e, 1 - e], "C1": [h, h + e, e], "D": [h - d, h, 1 - d], "D1": [h + d, h, d],
                 "L": [h, h, h], "H": [1 - f, h - f, h], "H1": [f, h + f, h], "X": [0, h, h], "Y": [h, 0, h], "Z": [h, h, 0]},
                [["Γ", "Y", "C", "D", "X", "Γ", "Z", "D1", "H", "C"], ["C1", "Z"], ["X", "H1"], ["H", "Y"], ["L", "Γ"]])
    if v == "ORCI":
        z = (1 + a**2 / c**2) / 4
        e = (1 + b**2 / c**2) / 4
        d = (b**2 - a**2) / (4 * c**2)
        m = (a**2 + b**2) / (4 * c**2)
        return ({"Γ": G, "L": [-m, m, h - d], "L1": [m, -m, h + d], "L2": [h - d, h + d, -m], "R": [0, h, 0],
                 "S": [h, 0, 0], "T": [0, 0, h], "W": [1 / 4, 1 / 4, 1 / 4], "X": [-z, z, z], "X1": [z, 1 - z, -z],
                 "Y": [e, -e, e], "Y1": [1 - e, e, -e], "Z": [h, h, -h]},
                [["Γ", "X", "L", "T", "W", "R", "X1", "Z", "Γ", "Y", "S", "W"], ["L1", "Y"], ["Y1", "Z"]])
    if v == "ORCC":
        z = (1 + a**2 / b**2) / 4
        return ({"Γ": G, "A": [z, z, h], "A1": [-z, 1 - z, h], "R": [0, h, h], "S": [0, h, 0], "T": [-h, h, h],
                 "X": [z, z, 0], "X1": [-z, 1 - z, 0], "Y": [-h, h, 0], "Z": [0, 0, h]},
                [["Γ", "X", "S", "R", "A", "Z", "Γ", "Y", "X1", "A1", "T", "Y"], ["Z", "T"]])
    if v == "HEX":
        return ({"Γ": G, "A": [0, 0, h], "H": [1 / 3, 1 / 3, h], "K": [1 / 3, 1 / 3, 0], "L": [h, 0, h], "M": [h, 0, 0]},
                [["Γ", "M", "K", "Γ", "A", "L", "H", "A"], ["L", "M"], ["K", "H"]])
    if v == "RHL1":
        al = math.radians(angle(lat.prim[0], lat.prim[1]))
        e = (1 + 4 * math.cos(al)) / (2 + 4 * math.cos(al))
        n = 3 / 4 - e / 2
        return ({"Γ": G, "B": [e, h, 1 - e], "B1": [h, 1 - e, e - 1], "F": [h, h, 0], "L": [h, 0, 0], "L1": [0, 0, -h],
                 "P": [e, n, n], "P1": [1 - n, 1 - n, 1 - e], "P2": [n, n, e - 1], "Q": [1 - n, n, 0], "X": [n, 0, -n],
                 "Z": [h, h, h]},
                [["Γ", "L", "B1"], ["B", "Z", "Γ", "X"], ["Q", "F", "P1", "Z"], ["L", "P"]])
    if v == "RHL2":
        al = math.radians(angle(lat.prim[0], lat.prim[1]))
        e = 1 / (2 * math.tan(al / 2) ** 2)
        n = 3 / 4 - e / 2
        return ({"Γ": G, "F": [h, -h, 0], "L": [h, 0, 0], "P": [1 - n, -n, 1 - n], "P1": [n, n - 1, n - 1],
                 "Q": [e, e, e], "Q1": [1 - e, -e, -e], "Z": [h, -h, h]},
                [["Γ", "P", "Z", "Q", "Γ", "F", "P1", "Q1", "L", "Z"]])
    if v == "MCL":
        al = math.radians(angle(lat.conv[1], lat.conv[2]))
        e = (1 - b * math.cos(al) / c) / (2 * math.sin(al) ** 2)
        n = h - e * c * math.cos(al) / b
        return ({"Γ": G, "A": [h, h, 0], "C": [0, h, h], "D": [h, 0, h], "D1": [h, 0, -h], "E": [h, h, h],
                 "H": [0, e, 1 - n], "H1": [0, 1 - e, n], "H2": [0, e, -n], "M": [h, e, 1 - n], "M1": [h, 1 - e, n],
                 "M2": [h, e, -n], "X": [0, h, 0], "Y": [0, 0, h], "Y1": [0, 0, -h], "Z": [h, 0, 0]},
                [["Γ", "Y", "H", "C", "E", "M1", "A", "X", "H1"], ["M", "D", "Z"], ["Y", "D"]])
    if v.startswith("MCLC"):
        al = math.radians(angle(lat.conv[1], lat.conv[2]))
        ca, sa = math.cos(al), math.sin(al)
        if v in ("MCLC1", "MCLC2"):
            z = (2 - b * ca / c) / (4 * sa**2)
            e = h + 2 * z * c * ca / b
            p = 3 / 4 - a**2 / (4 * b**2 * sa**2)
            f = p + (3 / 4 - p) * b * ca / c
            pts = {"Γ": G, "N": [h, 0, 0], "N1": [0, -h, 0], "F": [1 - z, 1 - z, 1 - e], "F1": [z, z, e],
                   "F2": [-z, -z, 1 - e], "I": [f, 1 - f, h], "I1": [1 - f, f - 1, h], "L": [h, h, h], "M": [h, 0, h],
                   "X": [1 - p, p - 1, 0], "X1": [p, 1 - p, 0], "X2": [p - 1, -p, 0], "Y": [h, h, 0], "Y1": [-h, -h, 0],
                   "Z": [0, 0, h]}
            if v == "MCLC1":
                return pts, [["Γ", "Y", "F", "L", "I"], ["I1", "Z", "F1"], ["Y", "X1"], ["X", "Γ", "N"], ["M", "Γ"]]
            return pts, [["Γ", "Y", "F", "L", "I"], ["I1", "Z", "F1"], ["N", "Γ", "M"]]
        if v in ("MCLC3", "MCLC4"):
            m = (1 + b**2 / a**2) / 4
            d = b * c * ca / (2 * a**2)
            z = m - 1 / 4 + (1 - b * ca / c) / (4 * sa**2)
            e = h + 2 * z * c * ca / b
            f = 1 + z - 2 * m
            p = e - 2 * d
            pts = {"Γ": G, "F": [1 - f, 1 - f, 1 - p], "F1": [f, f - 1, p], "F2": [1 - f, -f, 1 - p], "H": [z, z, e],
                   "H1": [1 - z, -z, 1 - e], "H2": [-z, -z, 1 - e], "I": [h, -h, h], "M": [h, 0, h], "N": [h, 0, 0],
                   "N1": [0, -h, 0], "X": [h, -h, 0], "Y": [m, m, d], "Y1": [1 - m, -m, -d], "Y2": [-m, -m, -d],
                   "Y3": [m, m - 1, d], "Z": [0, 0, h]}
            if v == "MCLC3":
                return pts, [["Γ", "Y", "F", "H", "Z", "I", "F1"], ["H1", "Y1", "X", "Γ", "N"], ["M", "Γ"]]
            return pts, [["Γ", "Y", "F", "H", "Z", "I"], ["H1", "Y1", "X", "Γ", "N"], ["M", "Γ"]]
        z = (b**2 / a**2 + (1 - b * ca / c) / sa**2) / 4
        e = h + 2 * z * c * ca / b
        m = e / 2 + b**2 / (4 * a**2) - b * c * ca / (2 * a**2)
        n = 2 * m - z
        w = (4 * n - 1 - b**2 * sa**2 / a**2) * c / (2 * b * ca)
        d = z * c * ca / b + w / 2 - 1 / 4
        r = 1 - z * a**2 / b**2
        return ({"Γ": G, "F": [n, n, w], "F1": [1 - n, 1 - n, 1 - w], "F2": [n, n - 1, w], "H": [z, z, e],
                 "H1": [1 - z, -z, 1 - e], "H2": [-z, -z, 1 - e], "I": [r, 1 - r, h], "I1": [1 - r, r - 1, h],
                 "L": [h, h, h], "M": [h, 0, h], "N": [h, 0, 0], "N1": [0, -h, 0], "X": [h, -h, 0], "Y": [m, m, d],
                 "Y1": [1 - m, -m, -d], "Y2": [-m, -m, -d], "Y3": [m, m - 1, d], "Z": [0, 0, h]},
                [["Γ", "Y", "F", "L", "I"], ["I1", "Z", "H", "F1"], ["H1", "Y1", "X", "Γ", "N"], ["M", "Γ"]])
    if v in ("TRI1a", "TRI2a"):
        return ({"Γ": G, "L": [h, h, 0], "M": [0, h, h], "N": [h, 0, h], "R": [h, h, h], "X": [h, 0, 0], "Y": [0, h, 0],
                 "Z": [0, 0, h]}, [["X", "Γ", "Y"], ["L", "Γ", "Z"], ["N", "Γ", "M"], ["R", "Γ"]])
    if v in ("TRI1b", "TRI2b"):
        return ({"Γ": G, "L": [h, -h, 0], "M": [0, 0, h], "N": [-h, -h, h], "R": [0, -h, h], "X": [0, -h, 0],
                 "Y": [h, 0, 0], "Z": [-h, 0, h]}, [["X", "Γ", "Y"], ["L", "Γ", "Z"], ["N", "Γ", "M"], ["R", "Γ"]])
    raise ValueError(v)


NAMES = {
    "CUB": "cúbica simples", "FCC": "cúbica de faces centradas", "BCC": "cúbica de corpo centrado",
    "TET": "tetragonal", "BCT": "tetragonal de corpo centrado", "ORC": "ortorrômbica",
    "ORCF": "ortorrômbica de faces centradas", "ORCI": "ortorrômbica de corpo centrado",
    "ORCC": "ortorrômbica de base centrada", "HEX": "hexagonal", "RHL": "romboédrica", "MCL": "monoclínica",
    "MCLC": "monoclínica de base centrada", "TRI": "triclínica",
}


@dataclass
class KPath:
    lattice: Lattice
    points: dict  # label → fractional coordinates in the SC primitive reciprocal basis
    path: list  # segments of labels
    cart: dict  # label → Cartesian (Å⁻¹, 2π included)

    def to_dict(self, user_cell=None) -> dict:
        lat = self.lattice
        out = {"system": lat.system, "lattice": lat.kind, "variant": lat.variant, "name": NAMES[lat.kind],
               "point_group_order": lat.point_group_order, "notes": lat.notes,
               "conventional": {"abc": [norm(v) for v in lat.conv],
                                "angles": [angle(lat.conv[1], lat.conv[2]), angle(lat.conv[0], lat.conv[2]),
                                           angle(lat.conv[0], lat.conv[1])]},
               "primitive": {"cell": lat.prim, "natoms": len(lat.species), "volume": abs(det3(lat.prim))},
               "points": {k: [round(x, 6) for x in v] for k, v in self.points.items()},
               "path": self.path, "path_text": " | ".join("–".join(seg) for seg in self.path)}
        if user_cell is not None:
            out["points_user_cell"] = {k: [round(x, 6) for x in self.in_cell(k, user_cell)] for k in self.points}
        return out

    def in_cell(self, label, cell):
        """Coordinates of a point in the reciprocal basis of another real-space cell (k·a_j / 2π)."""
        return [dot(self.cart[label], a) / (2 * math.pi) for a in cell]

    def length(self, a, b) -> float:
        return norm(sub(self.cart[a], self.cart[b]))

    def sample(self, total: int = 100, cell=None) -> list[tuple[list, str, int]]:
        """Points for a QE crystal_b list: (coords, label, number of points to the next one; 1 = jump)."""
        cell = cell or self.lattice.prim
        L = sum(self.length(s[i], s[i + 1]) for s in self.path for i in range(len(s) - 1)) or 1.0
        out = []
        for si, seg in enumerate(self.path):
            for i, lab in enumerate(seg):
                if i + 1 < len(seg):
                    n = max(2, round(total * self.length(lab, seg[i + 1]) / L))
                else:
                    n = 1
                out.append((self.in_cell(lab, cell), lab, n))
        return out


def kpath(s: Structure, tol: float = SYMPREC) -> KPath:
    lat = analyze(s, tol)
    pts, path = sc_points(lat)
    rec = reciprocal(lat.prim)
    cart = {k: vm(v, rec) for k, v in pts.items()}
    return KPath(lat, {k: [float(x) for x in v] for k, v in pts.items()}, path, cart)


def standard_structure(kp: KPath, name: str = "") -> Structure:
    lat = kp.lattice
    return Structure([list(v) for v in lat.prim], list(lat.species), [list(f) for f in lat.frac], name,
                     [f"célula primitiva padrão ({NAMES[lat.kind]}, {len(lat.species)} átomos)"])

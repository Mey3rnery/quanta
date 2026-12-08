"""Volumetric data from DFT codes: Gaussian/QE .cube (pp.x, cubegen…) and VASP CHGCAR/PARCHG/AECCAR/ELFCAR/LOCPOT.

The 3D view (isosurfaces) is drawn in the browser by 3Dmol.js. The server reads the file here and sends it back as
one normalised .cube (`to_cube`, grid reduced for the browser), so the browser reads a single format and the values
are the same ones shown on the page. The dataset itself is the planar average along the third axis, the curve
people plot for slabs and interfaces (charge transfer, work function from LOCPOT).
"""

from dataclasses import dataclass, field

import numpy as np

from .readers import Column, NotMine, Parsed

BOHR = 0.529177210903
VASP_NAMES = ("chgcar", "parchg", "aeccar0", "aeccar1", "aeccar2", "elfcar", "locpot", "chg")
SYMBOLS = ("X H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y "
           "Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os "
           "Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr").split()


@dataclass
class Volume:
    data: np.ndarray  # (nx, ny, nz), z fastest
    cell: list  # three lattice vectors of the whole box, Å
    atoms: list  # (Z, [x, y, z] Å)
    origin: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    unit: str = ""
    label: str = ""
    potential: bool = False
    notes: list = field(default_factory=list)


def _cube(text: str) -> Volume:
    lines = text.splitlines()
    head = lines[2].split()
    n = int(head[0])
    grid, axes = [], []
    for i in range(3):
        p = lines[3 + i].split()
        grid.append(abs(int(p[0])))
        axes.append([float(x) for x in p[1:4]])
    f = BOHR if int(lines[3].split()[0]) > 0 else 1.0  # negative count = Å
    atoms = []
    for i in range(abs(n)):
        p = lines[6 + i].split()
        atoms.append((int(float(p[0])), [float(x) * f for x in p[2:5]]))
    start = 6 + abs(n) + (1 if n < 0 else 0)  # orbital cubes: one line with the orbital indices
    nx, ny, nz = grid
    need = nx * ny * nz
    vals = np.array(" ".join(lines[start:]).split(), float)
    if vals.size < need:
        raise ValueError(f"{vals.size} valores para uma grade {nx}×{ny}×{nz}")
    notes = []
    if vals.size > need and vals.size % need == 0:  # several orbitals interleaved: the first one
        vals = vals.reshape(need, -1)[:, 0]
        notes.append("o arquivo tem vários orbitais: mostrando o primeiro")
    cell = [[c * g * f for c in ax] for ax, g in zip(axes, grid)]
    return Volume(vals[:need].reshape(nx, ny, nz), cell, atoms, [float(x) * f for x in head[1:4]],
                  "e/bohr³" if f == BOHR else "", "Gaussian cube", notes=notes)


def _vasp(text: str, kind: str) -> Volume:
    lines = text.splitlines()
    scale = float(lines[1].split()[0])
    cell = np.array([[float(x) for x in lines[2 + i].split()[:3]] for i in range(3)])
    cell = cell * scale if scale > 0 else cell * (abs(scale) / abs(np.linalg.det(cell))) ** (1 / 3)
    p5 = lines[5].split()
    if p5 and not p5[0].lstrip("-").isdigit():
        symbols, counts, k = p5, [int(x) for x in lines[6].split()], 7
    else:
        symbols, counts, k = [], [int(x) for x in p5], 6
    if lines[k].strip()[:1] in "sS":
        k += 1
    cart = lines[k].strip()[:1] in "cCkK"
    k += 1
    total = sum(counts)
    pos = np.array([[float(x) for x in lines[k + i].split()[:3]] for i in range(total)])
    pos = pos * (scale if scale > 0 else 1) if cart else pos @ cell
    k += total
    while not lines[k].strip():
        k += 1
    nx, ny, nz = (int(x) for x in lines[k].split()[:3])
    need = nx * ny * nz
    vals, i = [], k + 1
    while len(vals) < need and i < len(lines):
        vals.extend(lines[i].split())
        i += 1
    if len(vals) < need:
        raise ValueError("arquivo incompleto")
    data = np.array(vals[:need], float).reshape(nz, ny, nx).transpose(2, 1, 0)  # VASP: x fastest
    els = [s.split("/")[0].split("_")[0] for s, c in zip(symbols, counts) for _ in range(c)] or ["X"] * total
    atoms = [(SYMBOLS.index(e) if e in SYMBOLS else 0, [float(x) for x in p]) for e, p in zip(els, pos)]
    v = Volume(data, cell.tolist(), atoms, label="VASP " + kind.upper())
    if kind == "locpot":
        v.unit, v.potential = "eV", True
    elif kind != "elfcar":
        v.data = data / abs(float(np.linalg.det(cell)))  # VASP stores ρ·V
        v.unit = "e/Å³"
        v.notes.append("densidade dividida pelo volume da célula (o VASP guarda ρ·V)")
    if not symbols:
        v.notes.append("arquivo sem a linha dos elementos (VASP 4): átomos sem nome")
    return v


def _vasp_kind(low: str) -> str | None:
    base = low.split(".")[0]
    return next((n for n in VASP_NAMES if base.startswith(n)), None)


def _wrap(v: Volume) -> Volume:
    """Atoms brought inside the box (pp.x writes periodic images outside it)."""
    a = np.array(v.cell)
    if v.atoms and abs(np.linalg.det(a)) > 1e-9:
        frac = (np.array([p for _, p in v.atoms]) - np.array(v.origin)) @ np.linalg.inv(a)
        frac -= np.floor(frac + 1e-6)
        xyz = frac @ a + np.array(v.origin)
        v.atoms = [(z, [float(x) for x in p]) for (z, _), p in zip(v.atoms, xyz)]
    return v


def load(raw: bytes, name: str) -> Volume:
    low = name.lower().rsplit("/", 1)[-1]
    text = raw.decode("latin-1", "replace")
    if low.endswith((".cube", ".cub")):
        try:
            return _wrap(_cube(text))
        except (IndexError, ValueError) as e:
            raise ValueError(f"não consegui ler o .cube ({e})") from None
    kind = _vasp_kind(low)
    if kind:
        try:
            return _wrap(_vasp(text, kind))
        except (IndexError, ValueError) as e:
            raise ValueError(f"não consegui ler o arquivo volumétrico do VASP ({e})") from None
    raise NotMine


def read_density(raw: bytes, name: str) -> Parsed:
    v = load(raw, name)
    nx, ny, nz = v.data.shape
    c = float(np.linalg.norm(v.cell[2]))
    meta = {"format": v.label, "grid": f"{nx}×{ny}×{nz}", "atoms": len(v.atoms), "min": float(v.data.min()),
            "max": float(v.data.max()), "c_A": round(c, 4), "unit_rho": v.unit, "potential": v.potential,
            "cell": [[round(float(x), 5) for x in a] for a in v.cell], "origin": [round(float(x), 5) for x in v.origin]}
    if not v.potential and v.unit:
        dv = abs(float(np.linalg.det(np.array(v.cell)))) / v.data.size / (BOHR ** 3 if v.unit == "e/bohr³" else 1)
        meta["integral"] = round(float(v.data.sum() * dv), 4)  # number of electrons in the box
    z = np.arange(nz) * c / nz
    planar = v.data.mean(axis=(0, 1))
    cols = [Column("z", "Å", [round(float(x), 5) for x in z]),
            Column("Potencial médio planar" if v.potential else "Média planar", v.unit, [float(f"{x:.7g}") for x in planar])]
    return Parsed("density", "density", cols, meta, 0, [1], notes=list(v.notes))


def _with_images(v: Volume) -> list:
    """For the picture: atoms sitting on a face, edge or corner of the box repeated on the opposite ones."""
    a = np.array(v.cell)
    o = np.array(v.origin)
    out = []
    for z_, p in v.atoms:
        f = (np.array(p) - o) @ np.linalg.inv(a)
        shifts = [[0.0, 1.0] if abs(x) < 1e-3 else [0.0] for x in f]
        for s0 in shifts[0]:
            for s1 in shifts[1]:
                for s2 in shifts[2]:
                    out.append((z_, list((f + [s0, s1, s2]) @ a + o)))
    return out


def to_cube(v: Volume, max_n: int = 80) -> str:
    """The volume as a .cube in bohr, every axis reduced to at most max_n points (the browser draws it)."""
    step = [max(1, -(-s // max_n)) for s in v.data.shape]
    d = v.data[:: step[0], :: step[1], :: step[2]]
    out = ["Quanta", f"{v.label} {v.unit}".strip()]
    out.append(f"{len(_with_images(v)):5d} " + " ".join(f"{o / BOHR:12.6f}" for o in v.origin))
    for i in range(3):
        a = np.array(v.cell[i]) / BOHR / v.data.shape[i] * step[i]
        out.append(f"{d.shape[i]:5d} " + " ".join(f"{x:12.6f}" for x in a))
    for z_, p in _with_images(v):
        out.append(f"{z_:5d} {float(z_):12.6f} " + " ".join(f"{x / BOHR:12.6f}" for x in p))
    flat = d.reshape(-1)
    for i in range(0, flat.size, 6):
        out.append(" ".join(f"{x:13.5e}" for x in flat[i:i + 6]))
    return "\n".join(out) + "\n"

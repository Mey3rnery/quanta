"""Band structures and densities of states from Quantum ESPRESSO and VASP outputs.

Bands become one column per band against the distance along the k-path (Å⁻¹). The high-symmetry points are
labelled by matching each k-point against the Setyawan–Curtarolo path of the structure found in the same file,
so a path made by Quanta's DFT assistant (or AFLOW / Materials Project / pymatgen) gets its Γ, X, L… back.
"""

import io
import math
import re
import xml.etree.ElementTree as ET

from ..tools.structure import Structure, reciprocal
from ..tools.symmetry import inv3, kpath, norm, sub, vm
from .readers import Column, NotMine, Parsed, decode

BOHR = 0.529177210903  # Å
NUM = re.compile(r"-?\d+\.\d+(?:[EeDd][-+]?\d+)?")


def _labels(ks: list, cell, s: Structure | None):
    """Label k-points (Cartesian, Å⁻¹) that sit on a high-symmetry point (modulo a reciprocal lattice vector)."""
    if s is None:
        return {}
    try:
        kp = kpath(s)
    except Exception:  # odd structure: no labels, the bands are still plotted
        return {}
    rec = reciprocal(cell)
    rinv = inv3(rec)
    out = {}
    for i, k in enumerate(ks):
        for lab, c in kp.cart.items():
            d = vm(sub(k, c), rinv)  # in units of the reciprocal vectors
            g = [round(x) for x in d]
            if norm(vm([x - y for x, y in zip(d, g)], rec)) < 2e-3:
                out[i] = lab
                break
    return out


def bands_parsed(reader: str, ks: list, energies: list, cell, s: Structure | None, meta: dict, nelec: float | None = None):
    """ks: Cartesian k-points (Å⁻¹); energies[spin][k][band] in eV."""
    labels = _labels(ks, cell, s)
    x, ticks = [0.0], []
    for i in range(1, len(ks)):
        step = norm(sub(ks[i], ks[i - 1]))
        jump = i in labels and i - 1 in labels and step > 1e-6 and labels[i] != labels[i - 1]
        x.append(x[-1] + (0.0 if jump else step))
    for i, lab in sorted(labels.items()):
        if ticks and abs(ticks[-1][0] - x[i]) < 1e-9:
            if ticks[-1][1] != lab:
                ticks[-1][1] = f"{ticks[-1][1]}|{lab}"
        else:
            ticks.append([x[i], lab])
    nspin = len(energies)
    nb = min(len(e) for sp in energies for e in sp)
    cols = [Column("k", "Å⁻¹", [round(v, 6) for v in x])]
    for si, sp in enumerate(energies):
        tag = ("↑" if si == 0 else "↓") if nspin == 2 else ""
        for b in range(nb):
            cols.append(Column(f"Banda {tag}{b + 1}", "eV", [e[b] for e in sp]))
    meta = dict(meta)
    meta.update({"bands": nb, "spins": nspin, "k_points": len(ks), "kpath_labels": ticks})
    notes = []
    ref = meta.get("fermi_eV")
    if nelec and nspin == 1 and abs(nelec / 2 - round(nelec / 2)) < 1e-6:
        nocc = round(nelec / 2)
        if 0 < nocc < nb:
            vbm = max(e[nocc - 1] for e in energies[0])
            cbm = min(e[nocc] for e in energies[0])
            if cbm > vbm + 1e-3:
                meta["vbm_eV"], meta["cbm_eV"] = round(vbm, 4), round(cbm, 4)
                meta["gap_eV"] = round(cbm - vbm, 4)
                ik_v = max(range(len(ks)), key=lambda i: energies[0][i][nocc - 1])
                ik_c = min(range(len(ks)), key=lambda i: energies[0][i][nocc])
                meta["gap_type"] = "direto" if norm(sub(ks[ik_v], ks[ik_c])) < 1e-6 else "indireto"
                if ik_v in labels and ik_c in labels:
                    meta["gap_type"] += f" ({labels[ik_v]} → {labels[ik_c]})"
                ref = vbm
    if ref is not None:
        meta["e_ref_eV"] = ref
    else:
        notes.append("informe a energia de Fermi para centrar o gráfico em E_F, ou envie as bandas junto com a saída do scf")
    if len(ticks) < 2:
        notes.append("os pontos k não seguem um caminho de alta simetria conhecido (malha?)")
    return Parsed(reader, "bands", cols, meta, 0, list(range(1, len(cols))), notes=notes)


# ---------------------------------------------------------------- Quantum ESPRESSO


def _qe_structure(text: str):
    alat = re.search(r"lattice parameter \(alat\)\s+=\s+([\d.]+)\s+a\.u\.", text)
    axes = re.findall(r"a\((\d)\) = \(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\)", text)
    if not alat or len(axes) < 3:
        return None, None
    a = float(alat.group(1)) * BOHR
    cell = [[float(v) * a for v in ax[1:]] for ax in axes[:3]]
    block = text.split("positions (alat units)", 1)
    species, frac = [], []
    if len(block) == 2:
        inv = inv3(cell)
        table = re.split(r"\n\s*\n", block[1].lstrip("\n"), maxsplit=1)[0]
        for m in re.finditer(r"^\s*\d+\s+([A-Z][a-z]?)\S*\s+tau\(\s*\d+\)\s*=\s*\(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)",
                             table, re.M):
            species.append(m.group(1))
            frac.append(vm([float(m.group(i)) * a for i in (2, 3, 4)], inv))
    s = Structure(cell, species, frac) if species else None
    return a, s


def read_qe_bands(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    if "Program PWSCF" not in text[:3000] or "End of band structure calculation" not in text:
        raise NotMine
    alat, s = _qe_structure(text)
    if alat is None:
        raise NotMine
    body = text.split("End of band structure calculation", 1)[1]
    body = re.split(r"\n\s*(?:Writing|highest occupied|the Fermi energy|the spin up/dw Fermi)", body, maxsplit=1)[0]
    parts = re.split(r"-+\s*SPIN DOWN\s*-+", body) if "SPIN DOWN" in body else [body]
    energies, ks = [], []
    for p in parts:
        blocks = re.split(r"^\s*k\s*=", p, flags=re.M)[1:]
        sp = []
        kk = []
        for b in blocks:
            head, _, rest = b.partition("\n")
            kk.append([float(v) * 2 * math.pi / alat for v in NUM.findall(head.split("(")[0])[:3]])
            vals = NUM.findall(rest.split("occupation numbers")[0])
            sp.append([float(v) for v in vals])
        if sp:
            energies.append(sp)
            ks = kk
    if not energies or not ks:
        raise NotMine
    nelec = re.search(r"number of electrons\s+=\s+([\d.]+)", text)
    meta = {"code": "Quantum ESPRESSO"}
    ef = re.findall(r"the Fermi energy is\s+(-?[\d.]+)\s+ev", text)
    if ef:
        meta["fermi_eV"] = float(ef[-1])
    v = re.search(r"Program PWSCF (v\.\S+)", text)
    if v:
        meta["version"] = v.group(1)
    if s:
        meta["formula"] = s.formula
    return bands_parsed("qe_bands", ks, energies, s.cell if s else None, s, meta, float(nelec.group(1)) if nelec else None)


def _dos_parsed(reader, e, cols, fermi, meta):
    meta = dict(meta)
    out = [Column("E", "eV", e)]
    if fermi is not None:
        meta["fermi_eV"] = fermi
        out.insert(0, Column("E − E_F", "eV", [round(x - fermi, 6) for x in e]))
    out += cols
    first = 1 if fermi is not None else 0
    ys = [i for i, c in enumerate(out) if i > first and not c.name.lower().startswith("int")]
    return Parsed(reader, "dos", out, meta, 0, ys or [first + 1])


def read_qe_dos(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    first = text.split("\n", 1)[0]
    if not re.match(r"#\s*E\s*\(eV\)", first):
        raise NotMine
    names = re.findall(r"Int dos\(E\)|[A-Za-z_0-9]+\(E\)", first)
    rows = [[float(v) for v in ln.split()] for ln in text.splitlines()[1:] if ln.strip() and not ln.lstrip().startswith("#")]
    if len(rows) < 3:
        raise NotMine
    n = len(rows[0])
    if len(names) != n - 1:
        names = [f"col{i}" for i in range(1, n)]
    pretty = {"dos(E)": "DOS", "dosup(E)": "DOS ↑", "dosdw(E)": "DOS ↓", "Int dos(E)": "Integrada", "ldos(E)": "LDOS",
              "pdos(E)": "PDOS", "ldosup(E)": "LDOS ↑", "ldosdw(E)": "LDOS ↓", "pdosup(E)": "PDOS ↑", "pdosdw(E)": "PDOS ↓"}
    cols = [Column(pretty.get(nm, nm), "estados/eV" if not nm.startswith("Int") else "estados", [r[i + 1] for r in rows])
            for i, nm in enumerate(names)]
    ef = re.search(r"EFermi\s*=\s*(-?[\d.]+)", first)
    return _dos_parsed("qe_dos", [r[0] for r in rows], cols, float(ef.group(1)) if ef else None, {"code": "Quantum ESPRESSO"})


# ---------------------------------------------------------------- VASP


def read_doscar(raw: bytes, name: str) -> Parsed:
    if "doscar" not in name.lower().rsplit("/", 1)[-1]:
        raise NotMine
    lines = decode(raw).splitlines()
    head = lines[5].split()
    emax, emin, nedos, ef = float(head[0]), float(head[1]), int(head[2]), float(head[3])
    rows = [[float(v) for v in ln.split()] for ln in lines[6:6 + nedos]]
    if len(rows) != nedos or emax <= emin:
        raise NotMine
    if len(rows[0]) == 5:
        cols = [Column("DOS ↑", "estados/eV", [r[1] for r in rows]), Column("DOS ↓", "estados/eV", [-r[2] for r in rows]),
                Column("Integrada ↑", "estados", [r[3] for r in rows]), Column("Integrada ↓", "estados", [r[4] for r in rows])]
    else:
        cols = [Column("DOS", "estados/eV", [r[1] for r in rows]), Column("Integrada", "estados", [r[2] for r in rows])]
    p = _dos_parsed("vasp_doscar", [r[0] for r in rows], cols, ef, {"code": "VASP"})
    if len(rows[0]) == 5:
        p.notes.append("DOS ↓ desenhada com sinal negativo, como de costume")
    return p


def _floats(text: str | None) -> list[float]:
    return [float(v) for v in (text or "").split()]


def read_vasprun(raw: bytes, name: str) -> Parsed:
    if b"<modeling>" not in raw[:2000]:
        raise NotMine
    atoms, basis, pos, kpts, eig, dos, efermi, nelect, linemode = [], None, None, [], [], [], None, None, False
    path: list[str] = []
    for ev, el in ET.iterparse(io.BytesIO(raw), events=("start", "end")):
        if ev == "start":
            path.append(el.tag)
            continue
        path.pop()
        tag = el.tag
        if tag in ("projected", "partial"):
            el.clear()
        elif tag == "generation" and el.get("param") == "listgenerated":
            linemode = True
        elif tag == "varray" and el.get("name") == "kpointlist" and "kpoints" in path:
            kpts = [_floats(v.text) for v in el.findall("v")]
        elif tag == "array" and el.get("name") == "atoms":
            atoms = [rc.findall("c")[0].text.strip() for rc in el.iter("rc")]
        elif tag == "structure" and el.get("name") == "finalpos":
            basis = [_floats(v.text) for v in el.find("crystal/varray[@name='basis']").findall("v")]
            pos = [_floats(v.text) for v in el.find("varray[@name='positions']").findall("v")]
        elif tag == "eigenvalues" and "projected" not in path:
            for spin in el.find("array/set").findall("set"):
                eig.append([[_floats(r.text)[0] for r in kset.findall("r")] for kset in spin.findall("set")])
        elif tag == "i" and el.get("name") == "efermi":
            efermi = float(el.text)
        elif tag == "i" and el.get("name") == "NELECT":
            nelect = float(el.text)
        elif tag == "total" and "dos" in path:
            for spin in el.find("array/set").findall("set"):
                dos.append([_floats(r.text) for r in spin.findall("r")])
    if basis is None:
        raise NotMine
    s = Structure(basis, [a.title() for a in atoms], pos) if atoms and pos else None
    meta = {"code": "VASP"}
    if s:
        meta["formula"] = s.formula
    if linemode and eig and kpts:
        rec = reciprocal(basis)
        ks = [vm(k, rec) for k in kpts]
        if efermi is not None:
            meta["fermi_eV"] = efermi
        p = bands_parsed("vasp_vasprun", ks, eig, basis, s, meta, nelect)
        if efermi is not None:
            p.notes.append("E_F do vasprun de bandas vem do cálculo não autoconsistente; prefira o do scf")
        return p
    if dos:
        e = [r[0] for r in dos[0]]
        if len(dos) == 2:
            cols = [Column("DOS ↑", "estados/eV", [r[1] for r in dos[0]]), Column("DOS ↓", "estados/eV", [-r[1] for r in dos[1]])]
        else:
            cols = [Column("DOS", "estados/eV", [r[1] for r in dos[0]]), Column("Integrada", "estados", [r[2] for r in dos[0]])]
        return _dos_parsed("vasp_vasprun", e, cols, efermi, meta)
    raise NotMine


# ---------------------------------------------------------------- projwfc.x: PDOS from many files

PDOS_NAME = re.compile(r"^(?P<prefix>.*)\.pdos_(?:tot|atm#(?P<atom>\d+)\((?P<species>[^)]+)\)_wfc#(?P<wfc>\d+)\((?P<orb>[^)]+)\))$")


def pdos_prefix(name: str) -> str | None:
    """'si.pdos_atm#1(Si)_wfc#2(p)' → 'si'; None when the name is not a projwfc.x output."""
    m = PDOS_NAME.match(name.replace("\\", "/").rsplit("/", 1)[-1])
    return m.group("prefix") if m else None


def _pdos_table(raw: bytes, name: str):
    text = decode(raw)
    head = text.split("\n", 1)[0]
    if not re.match(r"#\s*E\s*\(eV\)", head):
        raise ValueError(f"{name}: não parece um arquivo do projwfc.x")
    names = re.findall(r"[A-Za-z]+\(E\)", head)
    rows = [[float(v) for v in ln.split()] for ln in text.splitlines()[1:] if ln.strip() and not ln.lstrip().startswith("#")]
    if not rows or not names:
        raise ValueError(f"{name}: arquivo vazio")
    return names, rows


def merge_pdos(files: list[tuple[str, bytes]], fermi: float | None = None) -> Parsed:
    """All projwfc.x files of one calculation (prefix.pdos_tot + prefix.pdos_atm#N(X)_wfc#M(l)) → one DOS dataset
    with the total, the sum per species and the sum per species and orbital (s, p, d, f)."""
    tot, atoms = None, []
    for name, raw in files:
        m = PDOS_NAME.match(name.replace("\\", "/").rsplit("/", 1)[-1])
        if not m:
            continue
        names, rows = _pdos_table(raw, name)
        if m.group("atom") is None:
            tot = (names, rows)
        else:
            atoms.append((int(m.group("atom")), m.group("species"), m.group("orb")[0].lower(), names, rows))
    if not atoms and tot is None:
        raise ValueError("nenhum arquivo .pdos_* do projwfc.x")
    ref_rows = (tot or atoms[0][3:])[1]
    e = [r[0] for r in ref_rows]
    spin = "ldosup(E)" in (atoms[0][3] if atoms else []) or (tot is not None and "dosup(E)" in tot[0])
    nsp = 2 if spin else 1
    sums: dict[str, list[list[float]]] = {}  # label → per spin channel

    def add(label, rows):
        acc = sums.setdefault(label, [[0.0] * len(e) for _ in range(nsp)])
        for s in range(nsp):
            for i, r in enumerate(rows):
                acc[s][i] += r[1 + s]

    species, orbitals = [], []
    for _, sp, orb, names, rows in sorted(atoms):
        if len(rows) != len(e) or abs(rows[0][0] - e[0]) > 1e-6:
            raise ValueError("os arquivos .pdos_* têm malhas de energia diferentes: use os de um mesmo cálculo")
        add(f"Total {sp}", rows)
        add(f"{sp} {orb}", rows)
        if sp not in species:
            species.append(sp)
        if f"{sp} {orb}" not in orbitals:
            orbitals.append(f"{sp} {orb}")
    if tot is not None:
        total = [[r[1 + s] for r in tot[1]] for s in range(nsp)]
    else:
        total = [[sum(sums[f"Total {sp}"][s][i] for sp in species) for i in range(len(e))] for s in range(nsp)]
    order = ["Total"] + species + sorted(orbitals, key=lambda o: (species.index(o.rsplit(" ", 1)[0]), "spdf".find(o[-1])))
    series = {"Total": total, **{sp: sums[f"Total {sp}"] for sp in species}, **{o: sums[o] for o in orbitals}}
    cols = []
    for label in order:
        for s, vals in enumerate(series[label]):
            tag = ("" if nsp == 1 else (" ↑" if s == 0 else " ↓"))
            cols.append(Column(f"{label}{tag}", "estados/eV", [round(v if s == 0 else -v, 6) for v in vals]))
    meta = {"code": "Quantum ESPRESSO", "program": "projwfc.x", "species": ", ".join(species), "atoms": len({a[0] for a in atoms}),
            "projections": len(atoms), "spins": nsp}
    p = _dos_parsed("qe_projwfc", e, cols, fermi, meta)
    first = 2 if fermi is not None else 1
    # what to show first: the total plus the species (several species) or the orbitals (one species)
    want = ["Total"] + (species if len(species) > 1 else orbitals)
    names = [c.name for c in p.columns]
    p.y = [i for i, n in enumerate(names) if i >= first and n.rstrip(" ↑↓") in want][:8]
    if nsp == 2:
        p.notes.append("spin ↓ desenhado com sinal negativo, como de costume")
    if fermi is None:
        p.notes.append("envie junto a saída do scf/nscf (pw.x) para o gráfico já sair centrado em E_F")
    if tot is None:
        p.notes.append("sem o arquivo .pdos_tot: o total é a soma das projeções (um pouco menor que a DOS real)")
    return p


# ---------------------------------------------------------------- effective masses

HBAR2_2M = 3.80998212  # ħ²/2mₑ in eV·Å²


def _lstsq(rows: list[list[float]], ys: list[float]) -> list[float]:
    n = len(rows[0])
    a = [[sum(r[i] * r[j] for r in rows) for j in range(n)] for i in range(n)]
    b = [sum(r[i] * y for r, y in zip(rows, ys)) for i in range(n)]
    for c in range(n):  # Gauss-Jordan, tiny systems
        p = max(range(c, n), key=lambda r: abs(a[r][c]))
        a[c], a[p], b[c], b[p] = a[p], a[c], b[p], b[c]
        if abs(a[c][c]) < 1e-300:
            raise ZeroDivisionError
        for r in range(n):
            if r != c:
                f = a[r][c] / a[c][c]
                a[r] = [x - f * y for x, y in zip(a[r], a[c])]
                b[r] -= f * b[c]
    return [b[i] / a[i][i] for i in range(n)]


def effective_masses(x: list[float], bands: list[list[float]], ticks: list, vbm: float, cbm: float,
                     kmax: float = 0.25) -> dict:
    """Parabolic fits E = E₀ + ħ²Δk²/2m* at the valence top (holes) and conduction bottom (electrons), along each
    direction of the path that leaves the extremum. x: distance along the path (Å⁻¹), bands[b][i] in eV (spin 1).

    Degenerate bands at the extremum (heavy and light holes) are all reported."""
    n = len(x)
    tick_x = [t[0] for t in ticks]

    def segment(i: int, step: int) -> list[int]:
        """Indices from i going one way, until a jump (H|P) or the end of the path, at most kmax away."""
        out = [i]
        j = i
        while 0 <= j + step < n:
            dx = abs(x[j + step] - x[j])
            if dx < 1e-9:  # discontinuity of the path
                break
            j += step
            if abs(x[j] - x[i]) > kmax and len(out) >= 3:  # coarse paths: still the two nearest neighbours
                break
            out.append(j)
            if len(out) >= 6:
                break
        return out

    def where(i: int, step: int) -> str:
        at = [t for t in ticks if abs(t[0] - x[i]) < 1e-6]
        ahead = [t for t in ticks if (t[0] - x[i]) * step > 1e-6]
        nxt = (min(ahead, key=lambda t: abs(t[0] - x[i]))[1] if ahead else "?").split("|")[0 if step > 0 else -1]
        if at:
            here = at[0][1].split("|")[-1 if step > 0 else 0]
            return f"{here}→{nxt}"
        behind = [t for t in ticks if (x[i] - t[0]) * step > 1e-6]
        prev = (min(behind, key=lambda t: abs(t[0] - x[i]))[1] if behind else "?")
        return f"{prev}→{nxt}"

    def label(i: int) -> str:
        at = [t[1] for t in ticks if abs(t[0] - x[i]) < 1e-6]
        if at:
            return at[0]
        left = max((t for t in ticks if t[0] < x[i]), key=lambda t: t[0], default=None)
        right = min((t for t in ticks if t[0] > x[i]), key=lambda t: t[0], default=None)
        if left and right:
            f = (x[i] - left[0]) / (right[0] - left[0])
            return f"{left[1].split('|')[-1]}–{right[1].split('|')[0]} ({f:.0%})"
        return f"k = {x[i]:.3f}"

    def fits(bi: int, e0: float, sign: int):
        """sign = -1 for a maximum (holes), +1 for a minimum (electrons)."""
        e = bands[bi]
        out = []
        # the extremum itself (and its symmetric copies on the path), not its flat neighbours
        cand = [i for i in range(n) if abs(e[i] - e0) < 2e-3
                and all((e[j] - e[i]) * sign >= -1e-9 for j in (i - 1, i + 1) if 0 <= j < n)]
        cand = [i for k, i in enumerate(cand) if not (k and i == cand[k - 1] + 1)]
        for i in cand:
            interior = all(abs(x[i] - tx) > 1e-6 for tx in tick_x) and 0 < i < n - 1
            if interior:
                idx = sorted(set(segment(i, -1) + segment(i, 1)))
                if len(idx) < 4:
                    continue
                dk = [x[j] - x[i] for j in idx]
                a, b, c = _lstsq([[1, d, d * d] for d in dk], [e[j] for j in idx])
                left = max((t for t in ticks if t[0] < x[i]), key=lambda t: t[0])[1].split("|")[-1]
                right = min((t for t in ticks if t[0] > x[i]), key=lambda t: t[0])[1].split("|")[0]
                out.append((label(i), f"{left}–{right}", c, idx, max(abs(d) for d in dk)))
                continue
            for step in (-1, 1):
                idx = segment(i, step)
                if len(idx) < 3:
                    continue
                dk = [x[j] - x[i] for j in idx]
                ee = [e[j] for j in idx]
                if len(idx) >= 4:  # quartic term absorbs non-parabolicity
                    a, c, _ = _lstsq([[1, d * d, d ** 4] for d in dk], ee)
                else:
                    a, c = _lstsq([[1, d * d] for d in dk], ee)
                out.append((label(i), where(i, step), c, idx, max(abs(d) for d in dk)))
        res, seen = [], set()
        for k, direction, c, idx, span in out:
            if (direction, k) in seen or c * sign <= 0:
                continue
            seen.add((direction, k))
            res.append({"band": bi + 1, "k": k, "direction": direction, "mass": round(HBAR2_2M / abs(c), 4),
                        "points": len(idx), "dk_max": round(span, 4)})
        return res

    nb = len(bands)
    top = [b for b in range(nb) if abs(max(bands[b]) - vbm) < 5e-3]
    bottom = [b for b in range(nb) if abs(min(bands[b]) - cbm) < 5e-3]
    def merge(rows):
        """Degenerate bands with the same mass along the same direction: one row, 'bands 3, 4'."""
        out = []
        for r in rows:
            twin = next((o for o in out if o["k"] == r["k"] and o["direction"] == r["direction"]
                         and abs(o["mass"] - r["mass"]) < 0.01 * o["mass"]), None)
            if twin:
                twin["bands"].append(r["band"])
            else:
                out.append({**r, "bands": [r["band"]]})
        for o in out:
            del o["band"]
        return out

    holes = merge([r for b in top for r in fits(b, vbm, -1)])
    electrons = merge([r for b in bottom for r in fits(b, cbm, 1)])
    steps = [abs(x[i + 1] - x[i]) for i in range(n - 1) if abs(x[i + 1] - x[i]) > 1e-9]
    spacing = sorted(steps)[len(steps) // 2] if steps else 0
    notes = []
    if spacing > 0.03:
        want = math.ceil((x[-1] - x[0]) / 0.02 / 50) * 50
        notes.append(f"pontos k espaçados ({spacing:.3f} Å⁻¹): valores aproximados (±20–50%). Para massas precisas, "
                     f"refaça as bandas com uns {want} pontos no caminho (no assistente DFT: 'Pontos no caminho')")
    if len(top) > 1:
        notes.append("bandas de valência degeneradas no topo: buracos pesados e leves aparecem separados")
    if any("(" in r["k"] for r in electrons + holes):
        notes.append("extremo fora de ponto de alta simetria: a massa é só a longitudinal (ao longo do caminho)")
    return {"holes": holes, "electrons": electrons, "spacing": spacing, "notes": notes}


# ---------------------------------------------------------------- pw.x relax / vc-relax

def _qe_block_positions(block: str, unit: str, cell, alat: float):
    from ..tools.symmetry import inv3 as _inv

    species, frac = [], []
    inv = _inv(cell)
    for m in re.finditer(r"^\s*([A-Z][a-z]?\w*)\s+(-?[\d.]+(?:[eE][-+]?\d+)?)\s+(-?[\d.]+(?:[eE][-+]?\d+)?)\s+(-?[\d.]+(?:[eE][-+]?\d+)?)",
                         block, re.M):
        v = [float(m.group(i)) for i in (2, 3, 4)]
        if unit == "crystal":
            f = v
        else:
            k = {"angstrom": 1.0, "bohr": BOHR, "alat": alat}.get(unit, alat)
            f = vm([x * k for x in v], inv)
        species.append(m.group(1))
        frac.append(f)
    return species, frac


def qe_relaxed_structure(text: str) -> tuple[Structure | None, bool]:
    """Last geometry of a relax / vc-relax run (the final one when BFGS converged)."""
    alat, s0 = _qe_structure(text)
    if alat is None:
        return None, False
    done = "Begin final coordinates" in text
    part = text.split("Begin final coordinates", 1)[1].split("End final coordinates", 1)[0] if done else text
    cell = s0.cell if s0 else None
    cells = list(re.finditer(r"CELL_PARAMETERS\s*\((alat=\s*([\d.]+)|angstrom|bohr)\)\s*\n((?:\s*-?[\d.]+\s+-?[\d.]+\s+-?[\d.]+\s*\n){3})", part))
    if cells:
        m = cells[-1]
        k = float(m.group(2)) * BOHR if m.group(2) else (1.0 if m.group(1) == "angstrom" else BOHR)
        cell = [[float(v) * k for v in ln.split()] for ln in m.group(3).strip().splitlines()]
    pos = list(re.finditer(r"ATOMIC_POSITIONS\s*\(?\s*(crystal|angstrom|bohr|alat)\s*\)?\s*\n((?:\s*[A-Z][a-z]?\w*\s+.*\n)+)", part))
    if not pos or cell is None:
        return None, done
    m = pos[-1]
    species, frac = _qe_block_positions(m.group(2), m.group(1), cell, alat)
    if not species:
        return None, done
    from ..tools.structure import element_of

    s = Structure(cell, species, [[v - math.floor(v + 1e-9) for v in f] for f in frac])
    s.name = s.formula if all(element_of(x) == x for x in species) else ""
    return s, done


def read_qe_relax(text: str) -> Parsed | None:
    """pw.x relax / vc-relax: one row per ionic step (energy, forces, pressure, volume) + the final structure."""
    final = [float(v) for v in re.findall(r"!\s+total energy\s+=\s+(-?\d+\.\d+)\s+Ry", text)]
    if len(final) < 2 or not re.search(r"bfgs|BFGS|Begin final coordinates|damped dynamics", text):
        return None
    ry = 13.605693122994
    # split by ionic step: each one ends at the next "!" energy; forces / stress / volume follow it
    chunks = re.split(r"^!\s+total energy.*$", text, flags=re.M)[1:]
    forces, press, vols = [], [], []
    v0 = re.search(r"unit-cell volume\s+=\s+([\d.]+)\s+\(a\.u\.\)\^3", text)
    vol = float(v0.group(1)) * BOHR ** 3 if v0 else None
    for ch in chunks:
        f = re.search(r"Total force =\s+([\d.]+)", ch)
        p = re.search(r"P=\s*(-?[\d.]+)", ch)
        forces.append(float(f.group(1)) * ry / BOHR if f else None)
        press.append(float(p.group(1)) if p else None)
        vols.append(vol)
        nv = re.search(r"new unit-cell volume =\s+[\d.]+ a\.u\.\^3 \(\s*([\d.]+) Ang\^3", ch)
        if nv:
            vol = float(nv.group(1))
    n = len(final)
    ef = final[-1]
    cols = [Column("Passo", "", list(range(1, n + 1))), Column("E − E_final", "meV", [round((e - ef) * ry * 1000, 4) for e in final])]
    y = [1]
    if any(f is not None for f in forces[:n]):
        cols.append(Column("Força total", "eV/Å", forces[:n]))
    if any(p is not None for p in press[:n]):
        cols.append(Column("Pressão", "kbar", press[:n]))
    if "vc-relax" in text or len({v for v in vols[:n] if v}) > 1:
        cols.append(Column("Volume", "Å³", [round(v, 4) if v else None for v in vols[:n]]))
    s, done = qe_relaxed_structure(text)
    nat = re.search(r"number of atoms/cell\s+=\s+(\d+)", text)
    meta = {"code": "Quantum ESPRESSO", "calculation": "vc-relax" if "new unit-cell volume" in text else "relax",
            "ionic_steps": n, "converged": done, "final_energy_eV": round(ef * ry, 6)}
    if nat:
        meta["atoms"] = int(nat.group(1))
    if forces and forces[n - 1] is not None:
        meta["final_force_eV_A"] = round(forces[n - 1], 5)
    if press and press[n - 1] is not None:
        meta["final_pressure_kbar"] = press[n - 1]
    if vols and vols[0] and vols[n - 1]:
        meta["volume_change_pct"] = round((vols[n - 1] / vols[0] - 1) * 100, 3)
    v = re.search(r"Program PWSCF (v\.\S+)", text)
    if v:
        meta["version"] = v.group(1)
    notes = []
    if s:
        meta["final_structure"] = {"cell": s.cell, "species": s.species, "frac": s.frac}
        meta["formula"] = s.formula
    if not done:
        notes.append("a relaxação não chegou ao fim (sem 'Begin final coordinates'): a estrutura salva é a do último passo")
    if meta["calculation"] == "vc-relax" and done:
        notes.append("vc-relax: rode um scf na estrutura final (a base de ondas planas mudou junto com a célula)")
    return Parsed("qe_relax", "relax", cols, meta, 0, [1], notes=notes)

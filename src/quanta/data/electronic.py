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

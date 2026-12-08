"""Input files for Quantum ESPRESSO (pw.x) and VASP from a structure and a few physical choices."""

import itertools
from dataclasses import dataclass, field
from typing import Literal

from .structure import HUBBARD_SHELL, MAGNETIC, MASSES, Structure, kgrid
from .symmetry import KPath

Calc = Literal["scf", "relax", "vc-relax", "nscf", "bands"]


@dataclass
class Options:
    calculation: Calc = "scf"
    functional: Literal["PBE", "PBEsol", "LDA"] = "PBE"
    ecutwfc: float = 50.0  # Ry
    ecutrho: float | None = None  # Ry; default 8× ecutwfc (PAW/US)
    k_spacing: float = 0.25  # Å⁻¹ (2π included)
    metal: bool = False
    smearing_ry: float = 0.01
    spin: bool = False
    magmom: dict[str, float] = field(default_factory=dict)  # starting magnetization (QE −1…1) / VASP μB
    hubbard_u: dict[str, float] = field(default_factory=dict)  # eV
    conv_thr: float = 1e-8
    prefix: str = "calc"
    pseudo_dir: str = "./pseudo"
    pseudo: dict[str, str] = field(default_factory=dict)  # element → UPF file
    vdw: Literal["none", "d3"] = "none"
    soc: bool = False
    nbnd: int | None = None
    path_points: int = 100  # total points along the band path


def default_pseudo(el: str, functional: str) -> str:
    fn = {"PBE": "pbe", "PBEsol": "pbesol", "LDA": "pz"}[functional]
    return f"{el}.{fn}-n-kjpaw_psl.1.0.0.UPF"


def _f(x: float) -> str:
    return f"{x:.10f}".rstrip("0").rstrip(".") if x != int(x) else f"{x:.1f}"


def _ascii(label: str) -> str:
    return label.replace("Γ", "G").replace("Σ", "S")


def qe_input(s: Structure, o: Options, kp: KPath | None = None) -> str:
    els = s.elements
    k = kgrid(s.cell, o.k_spacing)
    ecutrho = o.ecutrho or 8 * o.ecutwfc
    spin = o.spin or bool(o.magmom)
    lines = ["&CONTROL", f"  calculation = '{o.calculation}'", f"  prefix = '{o.prefix}'", "  outdir = './tmp'",
             f"  pseudo_dir = '{o.pseudo_dir}'", "  tprnfor = .true.", "  tstress = .true."]
    if o.calculation in ("relax", "vc-relax"):
        lines += ["  forc_conv_thr = 1.0d-4", "  etot_conv_thr = 1.0d-5"]
    if o.calculation in ("bands", "nscf"):
        lines.append("  verbosity = 'high'")  # otherwise pw.x hides the eigenvalues when there are ≥ 100 k-points
    lines += ["/", "&SYSTEM", "  ibrav = 0", f"  nat = {len(s.species)}", f"  ntyp = {len(els)}",
              f"  ecutwfc = {_f(o.ecutwfc)}", f"  ecutrho = {_f(ecutrho)}"]
    if o.nbnd:
        lines.append(f"  nbnd = {o.nbnd}")
    if o.functional != "PBE":
        lines.append("  input_dft = '" + {"PBEsol": "pbesol", "LDA": "pz"}[o.functional] + "'")
    if o.calculation == "nscf":  # DOS: tetrahedra on a denser grid
        lines.append("  occupations = 'tetrahedra_opt'")
    elif o.metal or spin:
        lines += ["  occupations = 'smearing'", "  smearing = 'mv'", f"  degauss = {_f(o.smearing_ry)}"]
    if spin and not o.soc:
        lines.append("  nspin = 2")
        for i, el in enumerate(els, 1):
            m = o.magmom.get(el, 0.5 if el in MAGNETIC else 0.0)
            if m:
                lines.append(f"  starting_magnetization({i}) = {_f(max(-1.0, min(1.0, m)))}")
    if o.soc:
        lines += ["  noncolin = .true.", "  lspinorb = .true."]
    if o.vdw == "d3":
        lines.append("  vdw_corr = 'grimme-d3'")
    lines += ["/", "&ELECTRONS", f"  conv_thr = {o.conv_thr:.1e}".replace("e", "d"), "  mixing_beta = 0.3", "/"]
    if o.calculation in ("relax", "vc-relax"):
        lines += ["&IONS", "  ion_dynamics = 'bfgs'", "/"]
    if o.calculation == "vc-relax":
        lines += ["&CELL", "  cell_dynamics = 'bfgs'", "  press_conv_thr = 0.5", "/"]
    lines += ["", "ATOMIC_SPECIES"]
    for el in els:
        lines.append(f"  {el:<3} {MASSES[el]:>9.4f}  {o.pseudo.get(el) or default_pseudo(el, o.functional)}")
    lines += ["", "CELL_PARAMETERS angstrom"]
    lines += [f"  {v[0]:14.9f} {v[1]:14.9f} {v[2]:14.9f}" for v in s.cell]
    lines += ["", "ATOMIC_POSITIONS crystal"]
    lines += [f"  {el:<3} {p[0]:14.9f} {p[1]:14.9f} {p[2]:14.9f}" for el, p in zip(s.species, s.frac)]
    if o.calculation == "bands" and kp is not None:
        pts = kp.sample(o.path_points, s.cell)
        lines += ["", "K_POINTS crystal_b", f"  {len(pts)}"]
        lines += [f"  {c[0]:12.8f} {c[1]:12.8f} {c[2]:12.8f} {n:4d}  !{_ascii(lab)}" for c, lab, n in pts]
    else:
        if o.calculation == "nscf":
            k = [2 * x for x in k]
        lines += ["", "K_POINTS automatic", f"  {k[0]} {k[1]} {k[2]} 0 0 0"]
    us = {el: u for el, u in o.hubbard_u.items() if u and el in els}
    if us:  # QE ≥ 7.1 syntax
        lines += ["", "HUBBARD {ortho-atomic}"]
        lines += [f"  U {el}-{HUBBARD_SHELL.get(el, '3d')} {_f(u)}" for el, u in us.items()]
    return "\n".join(lines) + "\n"


def poscar(s: Structure) -> str:
    els = s.elements
    out = [s.name or s.formula, "1.0"]
    out += [f"  {v[0]:16.10f} {v[1]:16.10f} {v[2]:16.10f}" for v in s.cell]
    out += ["  " + "  ".join(els), "  " + "  ".join(str(s.species.count(e)) for e in els), "Direct"]
    for e in els:
        out += [f"  {p[0]:16.10f} {p[1]:16.10f} {p[2]:16.10f}  {e}" for sp, p in zip(s.species, s.frac) if sp == e]
    return "\n".join(out) + "\n"


def incar(s: Structure, o: Options) -> str:
    ev = o.ecutwfc * 13.605693 * 0.5  # Ry → eV, VASP ENCUT is lower than a QE PAW cutoff; ½ is a sane start
    encut = max(400, round(ev / 10) * 10)
    lines = [f"SYSTEM = {s.formula}", f"PREC = Accurate", f"ENCUT = {encut}", "EDIFF = 1E-6", "LREAL = Auto", "LASPH = .TRUE."]
    if o.functional == "PBEsol":
        lines.append("GGA = PS")
    elif o.functional == "LDA":
        lines.append("# LDA: use the LDA POTCARs")
    lines += ["ISMEAR = 1" if o.metal else "ISMEAR = 0", f"SIGMA = {0.1 if o.metal else 0.05}"]
    if o.calculation == "relax":
        lines += ["IBRION = 2", "ISIF = 2", "NSW = 100", "EDIFFG = -0.01"]
    elif o.calculation == "vc-relax":
        lines += ["IBRION = 2", "ISIF = 3", "NSW = 100", "EDIFFG = -0.01"]
    elif o.calculation in ("nscf", "bands"):
        lines += ["ICHARG = 11", "LORBIT = 11"]
    spin = o.spin or bool(o.magmom)
    if spin:
        mags = []
        for e in s.elements:
            m = o.magmom.get(e, 0.5 if e in MAGNETIC else 0.0)
            mags.append(f"{s.species.count(e)}*{_f(m * 5) if abs(m) <= 1 else _f(m)}")
        lines += ["ISPIN = 2", "MAGMOM = " + " ".join(mags)]
    us = {e: o.hubbard_u.get(e, 0.0) for e in s.elements}
    if any(us.values()):
        lval = {"3d": 2, "4d": 2, "4f": 3, "5f": 3}
        lines += ["LDAU = .TRUE.", "LDAUTYPE = 2",
                  "LDAUL = " + " ".join(str(lval[HUBBARD_SHELL[e]]) if us[e] and e in HUBBARD_SHELL else "-1" for e in s.elements),
                  "LDAUU = " + " ".join(_f(us[e]) for e in s.elements), "LDAUJ = " + " ".join("0" for _ in s.elements),
                  "LMAXMIX = " + ("6" if any(HUBBARD_SHELL.get(e, "").endswith("f") and us[e] for e in s.elements) else "4")]
    if o.soc:
        lines += ["LSORBIT = .TRUE.", "# SOC: run with vasp_ncl"]
    if o.vdw == "d3":
        lines.append("IVDW = 11")
    return "\n".join(lines) + "\n"


def dos_input(o: Options) -> str:
    return (f"&DOS\n  prefix = '{o.prefix}'\n  outdir = './tmp'\n  fildos = '{o.prefix}.dos'\n"
            "  DeltaE = 0.01\n/\n")


def kpoints(s: Structure, o: Options, kp: KPath | None = None) -> str:
    if o.calculation == "bands" and kp is not None:
        per = max(5, round(o.path_points / max(1, sum(len(seg) - 1 for seg in kp.path))))
        out = [f"k-path {kp.lattice.variant} (Setyawan-Curtarolo)", str(per), "Line-mode", "Reciprocal"]
        for seg in kp.path:
            for a, b in itertools.pairwise(seg):
                for lab in (a, b):
                    c = kp.in_cell(lab, s.cell)
                    out.append(f"  {c[0]:12.8f} {c[1]:12.8f} {c[2]:12.8f}  ! {_ascii(lab)}")
                out.append("")
        return "\n".join(out)
    k = kgrid(s.cell, o.k_spacing)
    if o.calculation == "nscf":
        k = [2 * x for x in k]
    return f"Automatic mesh (spacing {o.k_spacing} 1/Å)\n0\nGamma\n  {k[0]} {k[1]} {k[2]}\n  0 0 0\n"


def potcar_hint(s: Structure) -> str:
    recommended = {"Fe": "Fe_pv", "Co": "Co", "Ni": "Ni_pv", "Mn": "Mn_pv", "Ti": "Ti_sv", "V": "V_sv", "Cr": "Cr_pv",
                   "Ca": "Ca_sv", "Sr": "Sr_sv", "Ba": "Ba_sv", "K": "K_sv", "Na": "Na_pv", "Li": "Li_sv",
                   "Gd": "Gd_3", "Nd": "Nd_3", "Sm": "Sm_3", "Eu": "Eu_2", "Zr": "Zr_sv", "Nb": "Nb_pv", "Y": "Y_sv"}
    names = [recommended.get(e, e) for e in s.elements]
    return ("# POTCAR (licença VASP: não distribuímos os arquivos). Concatene, nesta ordem:\n"
            "cat " + " ".join(f"$VASP_PP/potpaw_PBE/{n}/POTCAR" for n in names) + " > POTCAR\n")

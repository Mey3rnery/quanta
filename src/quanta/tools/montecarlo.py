"""Monte Carlo with specialised programs, in the same pattern as DFT: generate the input, run (here or on the cluster),
read the output.

- RASPA3 (MIT, `raspalib` on PyPI, wheels for Linux/Windows/macOS): adsorption isotherms of gases in porous solids
  (zeolites, MOFs). Runs inside this server through raspalib, or on any machine with `pip install raspalib`.
- VAMPIRE (GPL-2, compiled program): atomistic spin models, Curie temperature. Inputs and a Slurm script are
  generated here; the program runs on this server only if its executable is found.

Force-field data: the gas models and the framework Lennard-Jones table come from RASPA3 / RASPA2 (MIT): DREIDING for
light elements, UFF for metals, TraPPE / Garcia-Sanchez / Martin-Calvo models for the gases (sources in GASES).
"""

import io
import json
import math
import re
import zipfile

import numpy as np

from .structure import MASSES, parse_structure

# ---------------------------------------------------------------- RASPA3: data

# element → (ε/k_B [K], σ [Å]); RASPA2 share/raspa/forcefield/ExampleMOFsForceField (DREIDING + UFF)
FRAMEWORK_LJ = {
    "O": (48.1581, 3.03315), "N": (38.9492, 3.26256), "C": (47.8562, 3.47299), "F": (36.4834, 3.0932),
    "B": (47.8058, 3.58141), "P": (161.03, 3.69723), "S": (173.107, 3.59032), "Cl": (142.562, 3.51932),
    "Br": (186.191, 3.51905), "H": (7.64893, 2.84642), "Al": (155.998, 3.91105), "Si": (155.998, 3.80414),
    "Zn": (62.3992, 2.46155), "Cr": (7.54829, 2.69319), "Fe": (6.54185, 2.5943), "Mn": (6.54185, 2.63795),
    "Cu": (2.5161, 3.11369), "Co": (7.04507, 2.55866), "Ti": (8.55473, 2.8286), "V": (8.05151, 2.80099),
    "Ni": (7.54829, 2.52481), "Zr": (34.7221, 2.78317), "Mg": (55.8574, 2.69141), "Ne": (21.1352, 2.88918),
    "Ag": (18.1159, 2.80455), "In": (301.428, 3.97608), "Cd": (114.734, 2.53728), "Sb": (225.946, 3.93777),
    "Te": (200.281, 3.98232),
}

# zeolites (only Si, Al, O): TraPPE-zeo Lennard-Jones and the framework charges distributed with RASPA3's examples
ZEOLITE = {"O": (53.0, 3.30, -1.025), "Si": (22.0, 2.30, 2.05), "Al": (22.0, 2.30, 1.75)}
ZEOLITE_SRC = "TraPPE-zeo: P. Bai, M. Tsapatsis, J. I. Siepmann, J. Phys. Chem. C 2013, 117, 24375"

# gas → molecule definition + its pseudo atoms (name, mass, charge, ε, σ, source)
GASES = {
    "methane": {"label": "CH₄ (metano)", "tc": 190.564, "pc": 4599200.0, "w": 0.01142,
                "atoms": [["CH4", [0.0, 0.0, 0.0]]], "bonds": [],
                "pseudo": [("CH4", 16.04246, 0.0, 158.5, 3.72, "M. G. Martin et al., J. Chem. Phys. 2001, 114, 7174")]},
    "CO2": {"label": "CO₂", "tc": 304.1282, "pc": 7377300.0, "w": 0.22394,
            "atoms": [["O_co2", [0.0, 0.0, 1.149]], ["C_co2", [0.0, 0.0, 0.0]], ["O_co2", [0.0, 0.0, -1.149]]], "bonds": [[0, 1], [1, 2]],
            "pseudo": [("C_co2", 12.0, 0.6512, 29.933, 2.745, "A. Garcia-Sanchez et al., J. Phys. Chem. C 2009, 113, 8814"),
                       ("O_co2", 15.9994, -0.3256, 85.671, 3.017, "idem")]},
    "N2": {"label": "N₂", "tc": 126.192, "pc": 3395800.0, "w": 0.0372,
           "atoms": [["N_n2", [0.0, 0.0, 0.55]], ["N_com", [0.0, 0.0, 0.0]], ["N_n2", [0.0, 0.0, -0.55]]], "bonds": [[0, 1], [1, 2]],
           "pseudo": [("N_n2", 14.00674, -0.405, 38.298, 3.306, "A. Martin-Calvo et al., PCCP 2011, 13, 11165"),
                      ("N_com", 0.0, 0.81, 0.0, 1.0, "idem")]},
    "O2": {"label": "O₂", "tc": 154.581, "pc": 5043000.0, "w": 0.0222,
           "atoms": [["O_o2", [0.0, 0.0, 0.605]], ["O_com", [0.0, 0.0, 0.0]], ["O_o2", [0.0, 0.0, -0.605]]], "bonds": [[0, 1], [1, 2]],
           "pseudo": [("O_o2", 15.9994, -0.091, 33.36, 3.024, "A. Martin-Calvo et al., PCCP 2015, 17, 24048"),
                      ("O_com", 0.0, 0.182, 0.0, 1.0, "idem")]},
    "H2": {"label": "H₂", "tc": 33.19, "pc": 1315000.0, "w": -0.214,
           "atoms": [["H_h2", [0.0, 0.0, 0.371]], ["H_com", [0.0, 0.0, 0.0]], ["H_h2", [0.0, 0.0, -0.371]]], "bonds": [[0, 1], [1, 2]],
           "pseudo": [("H_h2", 1.00794, 0.468, 0.0, 1.0, "F. Darkrim and D. Levesque, J. Chem. Phys. 1998, 109, 4981"),
                      ("H_com", 0.0, -0.936, 36.7, 2.958, "idem")]},
    "argon": {"label": "Ar (argônio)", "tc": 150.86, "pc": 4898000.0, "w": -0.00219,
              "atoms": [["Ar", [0.0, 0.0, 0.0]]], "bonds": [],
              "pseudo": [("Ar", 39.948, 0.0, 124.07, 3.38, "A. Martin-Calvo et al., PCCP 2011, 13, 11165")]},
    "helium": {"label": "He (hélio)", "tc": 5.1953, "pc": 227600.0, "w": -0.3836,
               "atoms": [["He", [0.0, 0.0, 0.0]]], "bonds": [],
               "pseudo": [("He", 4.002602, 0.0, 10.9, 2.64, "J.O. Hirschfelder et al., Molecular Theory of Gases and Liquids, 1954")]},
}

CUTOFF = 12.0  # Å
CYCLES = {"quick": (2000, 1000), "normal": (10000, 5000), "precise": (50000, 20000)}  # (production, initialisation)


def _cif_has_charges(text: str) -> bool:
    lines = text.splitlines()
    heads, i = [], 0
    while i < len(lines):
        if lines[i].strip().lower() == "loop_":
            heads, i = [], i + 1
            while i < len(lines) and lines[i].strip().startswith("_"):
                heads.append(lines[i].strip().split()[0].lower())
                i += 1
            if "_atom_site_charge" in heads:
                k = heads.index("_atom_site_charge")
                while i < len(lines) and lines[i].strip() and not lines[i].strip().startswith(("_", "loop_")):
                    parts = lines[i].split()
                    if len(parts) > k:
                        try:
                            if abs(float(re.sub(r"\(.*\)", "", parts[k]))) > 1e-6:
                                return True
                        except ValueError:
                            pass
                    i += 1
            continue
        i += 1
    return False


def unit_cells(cell: list[list[float]], cutoff: float = CUTOFF) -> list[int]:
    """Smallest replication whose perpendicular widths are at least twice the cut-off (minimum-image convention)."""
    a = np.array(cell)
    vol = abs(np.linalg.det(a))
    out = []
    for i in range(3):
        cross = np.cross(a[(i + 1) % 3], a[(i + 2) % 3])
        width = vol / np.linalg.norm(cross)
        out.append(max(1, math.ceil(2 * cutoff / width - 1e-9)))
    return out


def raspa_plan(cif: str, filename: str, gas: str, temperature: float, pressures_bar: list[float], quality: str) -> dict:
    """Check the structure and gather everything the input files need."""
    if gas not in GASES:
        raise ValueError(f"gás desconhecido: {gas}")
    try:
        st = parse_structure(cif, filename or "framework.cif")
    except ValueError as e:
        raise ValueError(f"não consegui ler a estrutura: {e}") from None
    zeolite = set(st.elements) <= set(ZEOLITE)
    missing = [] if zeolite else [e for e in st.elements if e not in FRAMEWORK_LJ]
    if missing:
        raise ValueError("sem parâmetros de Lennard-Jones para: " + ", ".join(missing)
                         + " (a tabela tem DREIDING/UFF para os elementos comuns em zeólitas e MOFs)")
    if not pressures_bar or any(p <= 0 for p in pressures_bar):
        raise ValueError("informe pressões positivas")
    if not 1 <= temperature <= 2000:
        raise ValueError("temperatura fora da faixa (1 a 2000 K)")
    charged = any(abs(p[2]) > 0 for p in GASES[gas]["pseudo"])
    notes = []
    charges = "none"
    if zeolite:
        charges = "pseudo" if charged else "none"
        if "Al" in st.elements:
            notes.append("zeólita com Al: os cátions que compensam a carga não entram no modelo")
    elif charged:
        if _cif_has_charges(cif):
            charges = "cif"
        else:
            charges = "qeq"
            notes.append("o CIF não traz cargas: elas serão estimadas por equilíbrio de cargas (QEq), o que pode "
                         "superestimar a adsorção de gases polares como CO₂; prefira um CIF com cargas (DDEC, REPEAT)")
    cells = unit_cells(st.cell)
    return {"elements": st.elements, "formula": st.formula, "zeolite": zeolite, "cells": cells, "charges": charges, "gas": gas,
            "temperature": temperature, "pressures": sorted(pressures_bar), "quality": quality, "notes": notes,
            "atoms": len(st.species) * cells[0] * cells[1] * cells[2]}


def _force_field(plan: dict) -> dict:
    g = GASES[plan["gas"]]
    zeo = plan.get("zeolite")
    pseudo = [{"name": e, "framework": True, "print_to_output": True, "element": e, "print_as": e, "mass": MASSES.get(e, 1.0),
               "charge": ZEOLITE[e][2] if zeo else 0.0, "source": ZEOLITE_SRC if zeo else "DREIDING (leves) / UFF (metais)"}
              for e in plan["elements"]]
    self_ = [{"name": e, "type": "lennard-jones", "parameters": list(ZEOLITE[e][:2] if zeo else FRAMEWORK_LJ[e])} for e in plan["elements"]]
    for name, mass, q, eps, sig, src in g["pseudo"]:
        pseudo.append({"name": name, "framework": False, "print_to_output": mass > 0, "element": re.sub(r"_.*|\d", "", name)[:2].capitalize(),
                       "print_as": name.split("_")[0][:2], "mass": mass, "charge": q, "source": src})
        self_.append({"name": name, "type": "lennard-jones", "parameters": [eps, sig]})
    return {"MixingRule": "Lorentz-Berthelot", "TruncationMethod": "shifted", "TailCorrections": True, "CutOffVDW": CUTOFF,
            "CutOffCoulomb": CUTOFF, "PseudoAtoms": pseudo, "SelfInteractions": self_}


RUN_PY = '''"""Adsorption isotherm with RASPA3 (generated by Quanta).

    pip install raspalib
    python run.py

One simulation per pressure; the results go to output/output_<T>_<P>.s0.json. Send the whole output folder (or a
.zip of it) to Quanta and the isotherm comes out ready.
"""

import json

import raspalib

plan = json.load(open("quanta_raspa.json"))
charges = {"cif": raspalib.Framework.UseChargesFrom.CIF_FILE, "qeq": raspalib.Framework.UseChargesFrom.CHARGE_EQUILIBRATION,
           "pseudo": raspalib.Framework.UseChargesFrom.PSEUDO_ATOMS,
           "none": raspalib.Framework.UseChargesFrom.PSEUDO_ATOMS}[plan["charges"]]
for i, p in enumerate(plan["pressures_pa"]):
    print(f"[{i + 1}/{len(plan['pressures_pa'])}] {p:g} Pa", flush=True)
    ff = raspalib.ForceField.from_file("force_field.json")
    ff.use_charge = plan["charges"] != "none"
    gas = raspalib.Component.from_file(
        ff, plan["gas"] + ".json",
        particle_probabilities=raspalib.MCMoveProbabilities(
            translation_probability=0.5, rotation_probability=0.5 if plan["rotates"] else 0.0,
            reinsertion_cbmc_probability=0.5, swap_cbmc_probability=1.0, widom_probability=1.0),
        fugacity_coefficient=None if plan["peng_robinson"] else 1.0)
    fw = raspalib.Framework.from_cif(ff, "framework.cif", number_of_unit_cells=plan["cells"], use_charges_from=charges)
    system = raspalib.System(force_field=ff, framework_components=fw, external_temperature=plan["temperature"],
                             external_pressure=p, components=[gas], initial_number_of_molecules=[0])
    raspalib.MonteCarlo(number_of_production_cycles=plan["production"], number_of_initialization_cycles=plan["initialization"],
                        print_every=max(1, plan["production"] // 10), systems=[system], output_to_files=True).run()
'''

JOB_SH = """#!/bin/bash
#SBATCH --job-name=quanta-raspa
#SBATCH --ntasks=1
#SBATCH --time=48:00:00
# pip install raspalib  (once, in the Python of the cluster)
python run.py
"""


def raspa_files(plan: dict, cif: str) -> dict[str, str]:
    g = GASES[plan["gas"]]
    prod, init = CYCLES.get(plan["quality"], CYCLES["normal"])
    files = {
        "framework.cif": cif,
        "force_field.json": json.dumps(_force_field(plan), indent=2),
        plan["gas"] + ".json": json.dumps({"CriticalTemperature": g["tc"], "CriticalPressure": g["pc"], "AcentricFactor": g["w"],
                                           "pseudoAtoms": g["atoms"], "Bonds": g["bonds"]}, indent=2),
        "quanta_raspa.json": json.dumps({"gas": plan["gas"], "temperature": plan["temperature"], "cells": plan["cells"],
                                         "charges": plan["charges"], "pressures_pa": [p * 1e5 for p in plan["pressures"]],
                                         "production": prod, "initialization": init, "rotates": len(g["atoms"]) > 1,
                                         "peng_robinson": True}, indent=2),
        "run.py": RUN_PY,
        "job.sh": JOB_SH,
    }
    return files


# ---------------------------------------------------------------- RASPA3: results

def is_raspa_output(raw: bytes, name: str) -> bool:
    return name.lower().endswith(".json") and b'"averageLoadings"' in raw[-400000:] and b'"raspa_version"' in raw[:20000]


def raspa_key(raw: bytes) -> str:
    """Outputs of the same isotherm: same temperature and same component(s)."""
    try:
        d = json.loads(raw)
        t = d["initialization"]["initialConditions"]["temperature"]
        comps = "-".join(sorted(d["properties"]["averageLoadings"]))
        return f"{comps}_{t:g}K"
    except (ValueError, KeyError, TypeError):
        return "raspa"


def raspa_zip_outputs(raw: bytes, limit: int) -> list[tuple[str, bytes]] | None:
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        return None
    infos = [i for i in z.infolist() if not i.is_dir() and re.search(r"output_[^/]*\.json$", i.filename) and i.file_size < limit]
    outs = [(i.filename.rsplit("/", 1)[-1], z.read(i)) for i in infos]
    outs = [(n, r) for n, r in outs if is_raspa_output(r, n)]
    return outs or None


def raspa_isotherm(members: list[tuple[str, bytes]]):
    """RASPA3 output_*.json (one per pressure) → adsorption isotherm: loading against pressure."""
    from ..data.readers import Column, Parsed

    rows, comps, temp = [], None, None
    for name, raw in members:
        try:
            d = json.loads(raw)
            ic = d["initialization"]["initialConditions"]
            loads = d["properties"]["averageLoadings"]
        except (ValueError, KeyError) as e:
            raise ValueError(f"{name}: saída do RASPA3 incompleta ({e})") from None
        comps = comps or list(loads)
        temp = ic["temperature"]
        c = comps[0]
        L = loads[c]
        enth = (d["properties"].get("averageEnthalpy") or {}).get(c) or {}
        rows.append((ic["pressure"] / 1e5, L["mean"]["[mol/kg-framework]"], L["confidence"]["[mol/kg-framework]"],
                     L.get("excess", {}).get("mean", {}).get("[mol/kg-framework]", float("nan")), L["mean"]["[molecules/uc]"],
                     (enth.get("mean") or {}).get("[kJ/mol]", float("nan"))))
    rows.sort()
    r = lambda v: float(f"{v:.6g}") if v == v else None  # noqa: E731 — NaN → empty cell
    cols = [Column("Pressão", "bar", [r(x[0]) for x in rows]),
            Column("Carga absoluta", "mol/kg", [r(x[1]) for x in rows]),
            Column("Incerteza", "mol/kg", [r(x[2]) for x in rows]),
            Column("Carga em excesso", "mol/kg", [r(x[3]) for x in rows]),
            Column("Moléculas por célula", "", [r(x[4]) for x in rows]),
            Column("Calor isostérico (−ΔH)", "kJ/mol", [r(-x[5]) if x[5] == x[5] else None for x in rows])]
    comp = ", ".join(GASES[c]["label"] if c in GASES else c for c in comps or [])
    meta = {"program": "RASPA3", "component": comp, "temperature_K": temp, "points": len(rows),
            "title": f"Isoterma de {comp} a {temp:g} K"}
    notes = [] if len(rows) > 1 else ["só uma pressão: envie as saídas de todas as pressões juntas para ter a isoterma"]
    return Parsed("raspa3", "isotherm", cols, meta, 0, [1], log_y=False, notes=notes)


# ---------------------------------------------------------------- VAMPIRE

CRYSTALS = ("sc", "bcc", "fcc", "hcp")
J_PER_MEV = 1.602176634e-22


def vampire_files(o: dict) -> dict[str, str]:
    """o: name, crystal, a (Å), size (nm), J (meV per bond), moment (μB), Ku (meV per atom), tmin, tmax, tstep,
    equilibration, loops."""
    if o["crystal"] not in CRYSTALS:
        raise ValueError("estrutura cristalina: sc, bcc, fcc ou hcp")
    if o["tmax"] <= o["tmin"] or o["tstep"] <= 0:
        raise ValueError("faixa de temperatura inválida")
    name = re.sub(r"[^A-Za-z0-9_-]", "", o.get("name") or "material") or "material"
    mat = "\n".join([
        "material:num-materials = 1",
        f"material[1]:material-name = {name}",
        "material[1]:damping-constant = 1.0",
        f"material[1]:exchange-matrix[1] = {o['J'] * J_PER_MEV:.6e} !J  # {o['J']} meV por ligação (primeiros vizinhos)",
        f"material[1]:atomic-spin-moment = {o['moment']} !muB",
        f"material[1]:second-order-uniaxial-anisotropy-constant = {o.get('Ku', 0.0) * J_PER_MEV:.6e} !J",
        "material[1]:initial-spin-direction = random",
        "",
    ])
    inp = "\n".join([
        "# VAMPIRE input generated by Quanta: Curie temperature by Monte Carlo",
        f"create:crystal-structure = {o['crystal']}",
        "create:periodic-boundaries-x", "create:periodic-boundaries-y", "create:periodic-boundaries-z",
        f"dimensions:unit-cell-size = {o['a']} !A",
        *(f"dimensions:system-size-{ax} = {o['size']} !nm" for ax in "xyz"),
        f"material:file = {name}.mat",
        "sim:integrator = monte-carlo",
        "sim:program = curie-temperature",
        f"sim:minimum-temperature = {o['tmin']}",
        f"sim:maximum-temperature = {o['tmax']}",
        f"sim:temperature-increment = {o['tstep']}",
        f"sim:equilibration-time-steps = {int(o['equilibration'])}",
        f"sim:loop-time-steps = {int(o['loops'])}",
        "sim:time-steps-increment = 1",
        "output:column-headers",
        "output:temperature",
        "output:mean-magnetisation-length",
        "output:mean-susceptibility",
        "output:mean-specific-heat",
        "screen:temperature",
        "screen:mean-magnetisation-length",
        "",
    ])
    job = ("#!/bin/bash\n#SBATCH --job-name=quanta-vampire\n#SBATCH --ntasks=1\n#SBATCH --time=24:00:00\n"
           "# VAMPIRE: https://vampire.york.ac.uk (compile with `make serial`)\nvampire-serial\n")
    return {"input": inp, f"{name}.mat": mat, "job.sh": job}


NAMES = {"temperature": ("Temperatura", "K"), "m_norm_mean_l": ("m", ""), "mean_m_l": ("m", ""), "sus_m": ("χ", ""),
         "spec_heat": ("C", "k_B"), "sus_x": ("χx", ""), "sus_y": ("χy", ""), "sus_z": ("χz", "")}


def _col_name(h: str) -> tuple[str, str]:
    key = re.sub(r"^s\d+_?|^m\d+_?", "", h.strip()).lower().replace("mean_", "mean_")
    for k, v in NAMES.items():
        if key.endswith(k) or key == k:
            return v
    return h.strip(), ""


def curie_fit(T: np.ndarray, m: np.ndarray) -> tuple[float, float] | None:
    """m(T) = (1 − T/Tc)^β fitted to the points with m > 0.1 (the form used in the VAMPIRE tutorials)."""
    ok = (m > 0.1) & (T > 0)
    T, m = T[ok], m[ok]
    if len(T) < 4:
        return None
    best = None
    for tc in np.linspace(T.max() * 1.001, T.max() * 1.6, 600):
        x = np.log(1 - T / tc)
        beta = float((x @ np.log(m)) / (x @ x))
        res = float(np.sum((np.log(m) - beta * x) ** 2))
        if best is None or res < best[0]:
            best = (res, tc, beta)
    return float(best[1]), best[2]


def read_vampire(raw: bytes, name: str):
    from ..data.readers import Column, NotMine, Parsed

    text = raw[:4000].decode("latin-1")
    if "Output file for vampire" not in text and "vampire simulation" not in text.lower():
        raise NotMine
    lines = raw.decode("latin-1").splitlines()
    head, data = None, []
    for ln in lines:
        if not ln.strip() or ln.startswith("#"):
            continue
        parts = ln.split()
        try:
            data.append([float(x) for x in parts])
        except ValueError:
            head = [h for h in re.split(r"\t+", ln.strip()) if h.strip()] if head is None else head
    if not data:
        raise ValueError("saída do VAMPIRE sem dados")
    n = min(len(r) for r in data)
    arr = np.array([r[:n] for r in data])
    if head and len(head) >= n:
        names = [_col_name(h) for h in head[:n]]
    else:
        names = [(f"coluna {i + 1}", "") for i in range(n)]
    cols = [Column(nm, u, [float(f"{v:.6g}") for v in arr[:, i]]) for i, (nm, u) in enumerate(names)]
    meta = {"program": "VAMPIRE", "title": "VAMPIRE: magnetização × temperatura"}
    notes = []
    labels = [c.name for c in cols]
    y = [labels.index("m")] if "m" in labels else [1 if n > 1 else 0]
    if labels[0] == "Temperatura" and "m" in labels:
        T, m = arr[:, 0], arr[:, labels.index("m")]
        fit = curie_fit(T, m)
        if fit:
            meta["tc_fit_K"], meta["beta"] = round(fit[0], 1), round(fit[1], 3)
        if "χ" in labels:
            meta["tc_chi_K"] = float(T[int(np.argmax(arr[:, labels.index("χ")]))])
        if fit:
            notes.append(f"T_c ≈ {fit[0]:.0f} K pelo ajuste m = (1 − T/T_c)^β (β = {fit[1]:.2f})"
                         + (f"; pico de χ em {meta['tc_chi_K']:.0f} K" if "tc_chi_K" in meta else ""))
    elif not head:
        notes.append("sem cabeçalho nas colunas: use output:column-headers na entrada (o gerador do Quanta já põe)")
    return Parsed("vampire", "montecarlo", cols, meta, 0, y, notes=notes)

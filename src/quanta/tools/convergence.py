"""Convergence tests: several scf outputs that differ in the cutoff or in the k mesh → how the energy (per atom),
the pressure and the forces change, and the smallest value that is already converged.

Quantum ESPRESSO does not print the Monkhorst-Pack mesh; it is recovered from the irreducible k-points (each
fractional coordinate is a multiple of 1/N, or of 1/2N for a shifted mesh).
"""

import math
import re
from collections import Counter

RY_EV = 13.605693122994


def _mesh_from_k(text: str):
    from ..data.electronic import _qe_structure

    alat, s = _qe_structure(text)
    if s is None:
        return None
    ks = re.findall(r"^\s+k\(\s*\d+\) = \(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\), wk", text, re.M)
    if not ks:
        return None
    # cart. coord. in units 2π/alat → fractional (reduced) coordinates: f_i = k · a_i / alat
    fr = [[sum(float(k[j]) * s.cell[i][j] for j in range(3)) / alat for i in range(3)] for k in ks]
    mesh, shifted = [], False
    for i in range(3):
        for n in range(1, 41):
            if all(abs(f[i] * n - round(f[i] * n)) < 2e-3 for f in fr):
                mesh.append(n)
                break
            if all(abs(f[i] * n - 0.5 - round(f[i] * n - 0.5)) < 2e-3 for f in fr):
                mesh.append(n)
                shifted = True
                break
        else:
            return None
    # the irreducible points can hide an axis (2×2×2 looks like 1×2×2): equivalent axes (same |bᵢ|) share the mesh
    from .structure import norm, reciprocal

    rec = [norm(b) for b in reciprocal(s.cell)]
    for i in range(3):
        same = [mesh[j] for j in range(3) if abs(rec[j] - rec[i]) < 1e-4 * rec[i]]
        mesh[i] = max(same)
    return mesh, shifted


def read_run(text: str, name: str = "") -> dict:
    if "Program PWSCF" in text[:5000]:
        e = re.findall(r"!\s+total energy\s+=\s+(-?\d+\.\d+)\s+Ry", text)
        if not e:
            raise ValueError(f"{name}: sem energia total final (o cálculo terminou?)")
        nat = int(re.search(r"number of atoms/cell\s+=\s+(\d+)", text).group(1))
        ecut = float(re.search(r"kinetic-energy cutoff\s+=\s+([\d.]+)\s+Ry", text).group(1))
        rho = re.search(r"charge density cutoff\s+=\s+([\d.]+)\s+Ry", text)
        nk = int(re.search(r"number of k points=\s+(\d+)", text).group(1))
        p = re.findall(r"P=\s*(-?[\d.]+)", text)
        f = re.findall(r"Total force =\s+([\d.]+)", text)
        m = _mesh_from_k(text)
        kmesh = None
        if m:
            kmesh = "×".join(map(str, m[0])) + (" (desl.)" if m[1] else "")
        return {"name": name, "code": "qe", "energy_eV": float(e[-1]) * RY_EV, "atoms": nat, "ecut": ecut,
                "ecut_unit": "Ry", "ecutrho": float(rho.group(1)) if rho else None, "k_points": nk,
                "kmesh": kmesh, "kdensity": math.prod(m[0]) if m else nk,
                "pressure_kbar": float(p[-1]) if p else None, "force": float(f[-1]) * RY_EV / 0.529177210903 if f else None}
    if "vasp." in text[:200] or "ENCUT" in text:
        e = re.findall(r"energy\(sigma->0\) =\s+(-?[\d.]+)", text)
        if not e:
            raise ValueError(f"{name}: o OUTCAR não tem energia final (o cálculo terminou?)")
        nat = int(re.search(r"NIONS =\s+(\d+)", text).group(1))
        ecut = float(re.search(r"ENCUT\s+=\s+([\d.]+)", text).group(1))
        nk = int(re.search(r"NKPTS =\s+(\d+)", text).group(1))
        g = re.search(r"generate k-points for:\s+(\d+)\s+(\d+)\s+(\d+)", text)
        p = re.findall(r"external pressure =\s+(-?[\d.]+) kB", text)
        mesh = [int(v) for v in g.groups()] if g else None
        return {"name": name, "code": "vasp", "energy_eV": float(e[-1]), "atoms": nat, "ecut": ecut, "ecut_unit": "eV",
                "ecutrho": None, "k_points": nk, "kmesh": "×".join(map(str, mesh)) if mesh else None,
                "kdensity": math.prod(mesh) if mesh else nk, "pressure_kbar": float(p[-1]) if p else None, "force": None}
    raise ValueError(f"{name or 'arquivo'}: não é uma saída do pw.x (Quantum ESPRESSO) nem um OUTCAR (VASP)")


def _series(runs: list[dict], key: str, tol_meV: float, tol_kbar: float) -> dict | None:
    if len({r[key] for r in runs}) < 2:
        return None
    runs = sorted(runs, key=lambda r: (r[key], r["k_points"]))
    ref = runs[-1]
    rows = []
    for r in runs:
        de = (r["energy_eV"] - ref["energy_eV"]) / r["atoms"] * 1000
        dp = r["pressure_kbar"] - ref["pressure_kbar"] if r["pressure_kbar"] is not None and ref["pressure_kbar"] is not None else None
        rows.append({**r, "dE_meV_atom": de, "dP_kbar": dp})

    def first_ok(field, tol):
        vals = [r[field] for r in rows]
        if any(v is None for v in vals):
            return None
        for i in range(len(rows)):
            if all(abs(v) < tol for v in vals[i:]):
                return rows[i]
        return None

    ok_e = first_ok("dE_meV_atom", tol_meV)
    ok_p = first_ok("dP_kbar", tol_kbar)
    notes = []
    last_two = abs(rows[-2]["dE_meV_atom"])
    if last_two >= tol_meV:
        notes.append(f"os dois maiores valores ainda diferem {last_two:.2f} meV/átomo: teste valores maiores")
    # the most precise run is the reference: it can only be called converged if the one before it already agrees
    if ok_e is rows[-1]:
        ok_e = None
    if ok_p is rows[-1]:
        ok_p = None
    choose = max((x for x in (ok_e, ok_p) if x), key=lambda r: r[key], default=None)
    if ok_e is None or (ok_p is None and rows[-1]["pressure_kbar"] is not None and len(rows) > 1 and rows[-2]["dP_kbar"] is not None
                        and abs(rows[-2]["dP_kbar"]) >= tol_kbar):
        choose = None
    return {"rows": rows, "recommended": choose, "by_energy": ok_e, "by_pressure": ok_p, "notes": notes}


def analyze(runs: list[dict], tol_meV: float = 1.0, tol_kbar: float = 1.0) -> dict:
    seen, uniq = set(), []
    for r in runs:  # the same run sent twice (or the shared point of both series under two names)
        key = (r["ecut"], r["kdensity"], round(r["energy_eV"], 6))
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    runs = uniq
    if len(runs) < 2:
        raise ValueError("envie pelo menos 2 cálculos (o ideal são 5 ou mais por parâmetro)")
    if len({r["code"] for r in runs}) > 1:
        raise ValueError("misture apenas saídas do mesmo programa")
    if len({r["atoms"] for r in runs}) > 1:
        raise ValueError("os cálculos têm números de átomos diferentes: compare o mesmo sistema")
    out = {"ecut_unit": runs[0]["ecut_unit"], "tol_meV": tol_meV, "tol_kbar": tol_kbar, "notes": []}
    # cutoff series: runs on the most common k mesh; k series: runs at the most common cutoff
    k_common = Counter(r["kdensity"] for r in runs).most_common(1)[0][0]
    e_common = Counter(r["ecut"] for r in runs).most_common(1)[0][0]
    out["ecut"] = _series([r for r in runs if r["kdensity"] == k_common], "ecut", tol_meV, tol_kbar)
    out["k"] = _series([r for r in runs if r["ecut"] == e_common], "kdensity", tol_meV, tol_kbar)
    if not out["ecut"] and not out["k"]:
        raise ValueError("os cálculos não variam nem o corte nem a malha k")
    used = {id(r) for s in (out["ecut"], out["k"]) if s for r in runs if any(x["name"] == r["name"] for x in s["rows"])}
    left = [r["name"] for r in runs if id(r) not in used]
    if left:
        out["notes"].append("fora das séries (mudam corte e malha ao mesmo tempo): " + ", ".join(left))
    return out

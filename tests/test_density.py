"""Charge densities and potentials: real QE pp.x cube (Si, 8 valence electrons) and a small VASP CHGCAR."""

from pathlib import Path

import numpy as np

from quanta.data import density
from quanta.data.readers import parse_all

DATA = Path(__file__).parent / "data"


def test_qe_cube_counts_eight_electrons():
    (p,) = parse_all((DATA / "si.rho.cube").read_bytes(), "si.rho.cube")
    assert p.kind == "density" and p.meta["grid"] == "24×24×24" and p.meta["atoms"] == 2
    assert abs(p.meta["integral"] - 8.0) < 0.01  # Si: 2 atoms × 4 valence electrons
    assert p.columns[1].unit == "e/bohr³" and len(p.columns[0].values) == 24


def _chgcar(n=4):
    head = ("Si\n1.0\n 0 2.7 2.7\n 2.7 0 2.7\n 2.7 2.7 0\n Si\n 2\nDirect\n 0 0 0\n 0.25 0.25 0.25\n\n"
            f" {n} {n} {n}\n")
    vol = abs(np.linalg.det(np.array([[0, 2.7, 2.7], [2.7, 0, 2.7], [2.7, 2.7, 0]])))
    vals = np.full(n ** 3, 8.0)  # ρ·V with ρ = 8/V everywhere: 8 electrons
    vals[0] = 16.0
    body = "\n".join(" ".join(f"{x:.11E}" for x in vals[i:i + 5]) for i in range(0, vals.size, 5))
    return (head + body + "\n").encode(), vol


def test_vasp_chgcar_divided_by_volume_and_atoms_placed():
    raw, vol = _chgcar()
    (p,) = parse_all(raw, "CHGCAR")
    assert p.meta["format"] == "VASP CHGCAR" and p.columns[1].unit == "e/Å³"
    assert abs(p.meta["integral"] - (8 + 8 / 64)) < 1e-6
    v = density.load(raw, "CHGCAR")
    assert v.atoms[1][0] == 14 and np.allclose(v.atoms[1][1], [1.35, 1.35, 1.35])
    assert abs(v.data[0, 0, 0] - 16 / vol) < 1e-9


def test_volume_cube_for_browser_round_trips():
    raw, _ = _chgcar(8)
    v = density.load(raw, "CHGCAR")
    back = density._cube(density.to_cube(v, max_n=4))  # reduced 8 → 4 per axis
    assert back.data.shape == (4, 4, 4) and abs(back.data[0, 0, 0] - v.data[0, 0, 0]) < 1e-4
    assert np.allclose(back.cell, v.cell, atol=1e-4) and len(back.atoms) == 9  # corner atom on all 8 corners


def test_volume_endpoint(app, admin):
    raw = (DATA / "si.rho.cube").read_bytes()
    (d,) = admin.post("/api/data", files=[("files", ("si.rho.cube", raw))]).json()
    assert d["kind"] == "density"
    r = admin.get(f"/api/data/{d['id']}/volume")
    assert r.status_code == 200 and r.text.splitlines()[3].split()[0] == "24"


def test_atoms_brought_inside_the_box():
    v = density.load((DATA / "si.rho.cube").read_bytes(), "si.rho.cube")
    frac = np.array([p for _, p in v.atoms]) @ np.linalg.inv(np.array(v.cell))
    assert (frac > -1e-6).all() and (frac < 1).all()

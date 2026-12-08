"""Band structures and DOS: real Quantum ESPRESSO 7.2 outputs (Si, PBE) plus small VASP files."""

import math
from pathlib import Path

from quanta.data.readers import parse

DATA = Path(__file__).parent / "data"


def test_qe_bands_labels_and_gap():
    p = parse((DATA / "si.bands.out").read_bytes(), "si.bands.out")
    assert p.reader == "qe_bands" and p.kind == "bands"
    assert p.meta["bands"] == 8 and p.meta["k_points"] == 62 and len(p.columns) == 9
    labels = [lab for _, lab in p.meta["kpath_labels"]]
    assert labels == ["Γ", "X", "W", "K", "Γ", "L", "U", "W", "L", "K|U", "X"]
    gx = p.meta["kpath_labels"][1][0]
    assert abs(gx - 2 * math.pi / 5.431) < 1e-3  # |ΓX| = 2π/a
    assert abs(p.meta["gap_eV"] - 0.569) < 0.01 and p.meta["gap_type"].startswith("indireto")
    assert p.meta["e_ref_eV"] == p.meta["vbm_eV"] == 6.2314
    # the jump K|U adds no distance
    xs = p.columns[0].values
    assert xs == sorted(xs)


def test_qe_bands_spin_polarized():
    text = (DATA / "si.bands.out").read_text()
    head, tail = text.split("End of band structure calculation", 1)
    blocks, rest = tail.split("Writing all to output", 1) if "Writing all" in tail else (tail, "")
    spin = (head + "End of band structure calculation\n\n ------ SPIN UP ------------\n\n" + blocks +
            "\n ------ SPIN DOWN ----------\n\n" + blocks + "\n     Writing all to output" + rest)
    p = parse(spin.encode(), "si.bands.out")
    assert p.meta["spins"] == 2 and len(p.columns) == 17
    assert p.columns[1].name == "Banda ↑1" and p.columns[9].name == "Banda ↓1"


def test_qe_dos():
    p = parse((DATA / "si.dos").read_bytes(), "si.dos")
    assert p.reader == "qe_dos" and p.kind == "dos" and p.meta["fermi_eV"] == 6.676
    assert [c.name for c in p.columns] == ["E − E_F", "E", "DOS", "Integrada"] and p.y == [2]
    assert abs(p.columns[0].values[0] - (-5.735 - 6.676)) < 1e-9


def _vasprun(lines_mode=True):
    a = 5.43
    basis = [[0, a / 2, a / 2], [a / 2, 0, a / 2], [a / 2, a / 2, 0]]
    ks = [[0.5 * i / 4, 0, 0.5 * i / 4] for i in range(5)] + [[0.5, 0.125 * i, 0.5 + 0.125 * i] for i in range(3)]  # Γ→X→W
    v = lambda r: "".join(f"<v>{' '.join(map(str, x))}</v>" for x in r)  # noqa: E731
    gen = '<generation param="listgenerated"><i name="divisions">5</i></generation>' if lines_mode else \
        '<generation param="Gamma"><v type="int" name="divisions">4 4 4</v></generation>'
    eig = "".join(f'<set comment="kpoint {i + 1}"><r>{-5 + i * 0.1} 1.0</r><r>{6 - i * 0.2} 1.0</r><r>{7 + i * 0.1} 0.0</r></set>'
                  for i in range(len(ks)))
    dos = "".join(f"<r>{-5 + 0.5 * i} {abs(math.sin(i))} {i * 0.1}</r>" for i in range(30))
    return f"""<?xml version="1.0" encoding="ISO-8859-1"?>
<modeling>
 <kpoints>{gen}<varray name="kpointlist">{v(ks)}</varray></kpoints>
 <parameters><separator name="electronic"><i name="NELECT">4.0</i></separator></parameters>
 <atominfo><array name="atoms"><set><rc><c>Si</c><c>1</c></rc><rc><c>Si</c><c>1</c></rc></set></array></atominfo>
 <structure name="finalpos"><crystal><varray name="basis">{v(basis)}</varray></crystal>
  <varray name="positions"><v>0 0 0</v><v>0.25 0.25 0.25</v></varray></structure>
 <calculation>
  <eigenvalues><array><set><set comment="spin 1">{eig}</set></set></array></eigenvalues>
  <dos><i name="efermi">5.5</i><total><array><set><set comment="spin 1">{dos}</set></set></array></total></dos>
 </calculation>
</modeling>""".encode()


def test_vasprun_bands_and_dos_and_doscar():
    p = parse(_vasprun(), "vasprun.xml")
    assert p.reader == "vasp_vasprun" and p.kind == "bands" and p.meta["bands"] == 3
    assert [lab for _, lab in p.meta["kpath_labels"]] == ["Γ", "X", "W"]
    assert p.meta["gap_eV"] > 0 and p.meta["e_ref_eV"] == p.meta["vbm_eV"]
    d = parse(_vasprun(False), "vasprun.xml")
    assert d.kind == "dos" and d.meta["fermi_eV"] == 5.5 and d.columns[0].values[0] == -10.5
    doscar = "\n".join(["  2 2 1 0", " 0.1E+02", "  1E-10", "  CAR", " Si", " 10.0 -5.0 4 5.0 1.0"] +
                       [f" {e} {d} {d / 2} {e + 5} {e + 5}" for e, d in [(-5, 0.0), (0, 1.0), (5, 2.0), (10, 0.5)]])
    q = parse(doscar.encode(), "DOSCAR")
    assert q.reader == "vasp_doscar" and q.columns[3].name == "DOS ↓" and q.columns[3].values[2] == -1.0


def test_upload_bands_and_save_energy_zero(app, admin):
    r = admin.post("/api/data", files=[("files", ("si.bands.out", (DATA / "si.bands.out").read_bytes()))])
    assert r.status_code in (200, 201)
    did = (r.json()[0] if isinstance(r.json(), list) else r.json())["id"]
    d = admin.get(f"/api/data/{did}").json()
    assert d["kind"] == "bands" and len(d["plot"]["y"]) == 8 and d["meta"]["e_ref_eV"] == 6.2314
    d = admin.patch(f"/api/data/{did}", json={"e_ref_eV": 6.5}).json()
    assert d["meta"]["e_ref_eV"] == 6.5 and d["meta"]["gap_eV"] == 0.5694
    d = admin.patch(f"/api/data/{did}", json={"e_ref_eV": None}).json()
    assert "e_ref_eV" not in d["meta"]

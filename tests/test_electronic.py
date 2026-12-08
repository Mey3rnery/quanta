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


# ---------------------------------------------------------------- projwfc.x PDOS (real QE 7.2 outputs)


def _files(folder):
    return [(p.name, p.read_bytes()) for p in sorted((DATA / folder).iterdir()) if ".pdos_" in p.name]


def test_pdos_sums_species_and_orbitals():
    from quanta.data.electronic import merge_pdos, pdos_prefix

    assert pdos_prefix("si.pdos_atm#2(Si)_wfc#1(s)") == "si" and pdos_prefix("a/b/x.pdos_tot") == "x"
    assert pdos_prefix("si.dos") is None
    p = merge_pdos(_files("pdos_si"), 6.2456)
    names = [c.name for c in p.columns]
    assert names == ["E − E_F", "E", "Total", "Si", "Si s", "Si p"] and p.kind == "dos"
    assert [names[i] for i in p.y] == ["Total", "Si s", "Si p"]  # one species: show its orbitals
    col = {c.name: c.values for c in p.columns}
    # species = s + p, summed over both atoms
    assert all(abs(a - b - c) < 1e-5 for a, b, c in zip(col["Si"], col["Si s"], col["Si p"]))
    de = col["E"][1] - col["E"][0]
    assert abs(sum(col["Total"]) * de - 16) < 0.2  # 8 bands × 2 spin states
    assert p.meta["atoms"] == 2 and p.meta["fermi_eV"] == 6.2456


def test_pdos_spin_polarized_fe():
    from quanta.data.electronic import merge_pdos

    p = merge_pdos(_files("pdos_fe"))
    names = [c.name for c in p.columns]
    assert names[:4] == ["E", "Total ↑", "Total ↓", "Fe ↑"] and "Fe d ↓" in names
    col = {c.name: c.values for c in p.columns}
    # spin down drawn negative (Marzari-Vanderbilt broadening leaves tiny lobes of the other sign: real data)
    assert min(col["Fe d ↓"]) < -1 < 1 < max(col["Fe d ↑"]) and max(col["Fe d ↓"]) < 0.05
    assert any("E_F" in n for n in p.notes)
    de = col["E"][1] - col["E"][0]
    # bcc Fe is magnetic: more occupied d states for spin up below E_F (13.63 eV)
    occ = lambda c: sum(abs(v) for e, v in zip(col["E"], col[c]) if e < 13.6279) * de  # noqa: E731
    assert occ("Fe d ↑") - occ("Fe d ↓") > 1.5


def test_upload_projwfc_files_become_one_dataset(app, admin):
    import io
    import zipfile

    files = [("files", (n, r)) for n, r in _files("pdos_si")]
    files.append(("files", ("si.scf.out", b"     Program PWSCF v.7.2 starts on\n     End of self-consistent calculation\n  highest occupied level (ev):     6.2456\n")))
    out = admin.post("/api/data", files=files).json()
    pd = [d for d in out if d["reader"] == "qe_projwfc"]
    assert len(pd) == 1 and pd[0]["filename"] == "si.pdos.zip" and len(out) == 2
    d = admin.get(f"/api/data/{pd[0]['id']}").json()
    assert d["meta"]["fermi_eV"] == 6.2456 and d["columns"][0]["name"] == "E − E_F"
    z = zipfile.ZipFile(io.BytesIO(admin.get(f"/api/data/{pd[0]['id']}/file").content))
    assert len(z.namelist()) == 5
    # the same files inside a .zip
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zz:
        for n, r in _files("pdos_fe"):
            zz.writestr(f"out/{n}", r)
    out = admin.post("/api/data", files=[("files", ("fe.zip", buf.getvalue()))]).json()
    assert len(out) == 1 and out[0]["reader"] == "qe_projwfc"
    assert any("negativo" in n for n in admin.get(f"/api/data/{out[0]['id']}").json()["meta"]["read_notes"])


# ---------------------------------------------------------------- equation of state


def test_birch_murnaghan_matches_qe_ev_x():
    from quanta.tools.eos import birch_murnaghan, read_point

    pts = [read_point(p.read_text(), p.name) for p in sorted((DATA / "eos_si").iterdir())]
    r = birch_murnaghan(pts)
    # QE ev.x (birch 1st order) on the same 7 runs: a0 = 5.47123 Å, k0 = 88.4 GPa, dk0 = 4.29, V0 = 40.94 Å³
    assert abs(r["V0_A3"] - 40.944) < 0.005 and abs(r["B0_GPa"] - 88.4) < 0.1 and abs(r["B0_prime"] - 4.29) < 0.01
    assert r["lattice"]["kind"] == "FCC" and abs(r["lattice"]["a"] - 5.47123) < 1e-4
    assert r["rms_meV"] < 0.1 and not r["notes"] and r["atoms"] == 2


def test_eos_endpoint_table_and_errors(app, admin):
    # synthetic BM curve: V0 = 20 Å³, B0 = 1 eV/Å³ (160.2 GPa), B0' = 4
    def bm(v, v0=20.0, b0=1.0, bp=4.0):
        x = (v0 / v) ** (2 / 3) - 1
        return -5 + 9 * v0 * b0 / 16 * (x ** 3 * bp + x ** 2 * (6 - 4 * (v0 / v) ** (2 / 3)))
    table = "V(A3)  E(eV)\n" + "\n".join(f"{v:.4f}\t{bm(v):.8f}".replace(".", ",") for v in [18, 18.8, 19.5, 20.2, 21, 21.8, 22.5])
    r = admin.post("/api/tools/eos", json={"table": table}).json()
    assert abs(r["V0_A3"] - 20) < 1e-3 and abs(r["B0_GPa"] - 160.2) < 0.2 and abs(r["B0_prime"] - 4) < 0.01
    ry = admin.post("/api/tools/eos", json={"table": "\n".join(f"{v / 0.529177210903 ** 3} {bm(v) / 13.605693122994}" for v in [18, 19, 20, 21, 22]),
                                             "volume_unit": "bohr3", "energy_unit": "Ry"}).json()
    assert abs(ry["V0_A3"] - 20) < 1e-3
    bad = admin.post("/api/tools/eos", json={"table": "1 2\n2 3\n3 4"})
    assert bad.status_code == 422 and "5 volumes" in bad.json()["detail"]
    mono = admin.post("/api/tools/eos", json={"table": "\n".join(f"{v} {-v * 0.1 + 0.001 * v * v}" for v in [10, 11, 12, 13, 14])})
    assert mono.status_code == 422 and "mínimo" in mono.json()["detail"]
    wrong = admin.post("/api/tools/eos", json={"files": [{"filename": "x.txt", "text": "hello"}]})
    assert wrong.status_code == 422 and "pw.x" in wrong.json()["detail"]


def test_metal_bands_take_fermi_from_scf_sent_along(app, admin):
    """Real Fe bcc (spin) run made from Quanta's own DFT input: the bands output has no E_F, the scf has."""
    bands = (DATA / "pdos_fe" / "fe.bands.out").read_bytes()
    alone = admin.post("/api/data", files=[("files", ("fe.bands.out", bands))]).json()[0]
    d = admin.get(f"/api/data/{alone['id']}").json()
    assert "e_ref_eV" not in d["meta"] and any("Fermi" in n for n in d["meta"]["read_notes"])
    assert [lab for _, lab in d["meta"]["kpath_labels"]] == ["Γ", "H", "N", "Γ", "P", "H|P", "N"]
    out = admin.post("/api/data", files=[("files", ("fe.bands.out", bands)),
                                         ("files", ("fe.scf.out", (DATA / "pdos_fe" / "fe.bands_scf.out").read_bytes()))]).json()
    b = admin.get(f"/api/data/{[x for x in out if x['kind'] == 'bands'][0]['id']}").json()
    assert b["meta"]["e_ref_eV"] == 13.5888 and b["meta"]["spins"] == 2
    assert not any("informe" in n for n in b["meta"]["read_notes"])

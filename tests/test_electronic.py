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


# ---------------------------------------------------------------- effective masses


def test_effective_mass_exact_on_a_parabola():
    from quanta.data.electronic import HBAR2_2M, effective_masses

    xs = [i * 0.01 for i in range(101)]  # Γ at 0, X at 1 Å⁻¹
    vb = [-HBAR2_2M / 0.5 * k * k for k in xs]  # hole mass 0.5
    cb = [1 + HBAR2_2M / 0.2 * (k - 0.5) ** 2 for k in xs]  # electron mass 0.2 at mid-path
    r = effective_masses(xs, [vb, cb], [[0, "Γ"], [1, "X"]], 0.0, 1.0)
    assert abs(r["holes"][0]["mass"] - 0.5) < 1e-3 and r["holes"][0]["direction"] == "Γ→X"
    assert abs(r["electrons"][0]["mass"] - 0.2) < 1e-3 and r["electrons"][0]["k"] == "Γ–X (50%)"
    assert not any("espaçados" in n for n in r["notes"])


def test_effective_mass_silicon_fine_path(app, admin):
    """Real QE 7.2 L–Γ–X path with 200 points: light/heavy holes at Γ and the longitudinal electron mass."""
    did = admin.post("/api/data", files=[("files", ("si_fine.bands.out", (DATA / "si_fine.bands.out").read_bytes()))]).json()[0]["id"]
    r = admin.get(f"/api/data/{did}/effective-mass").json()
    h = {(x["direction"], tuple(x["bands"])): x["mass"] for x in r["holes"]}
    assert abs(h[("Γ→X", (3, 4))] - 0.263) < 0.01 and abs(h[("Γ→L", (3, 4))] - 0.669) < 0.02  # heavy holes
    assert abs(h[("Γ→X", (2,))] - 0.166) < 0.01  # light hole
    e = r["electrons"][0]
    assert e["direction"] == "Γ–X" and 0.9 < e["mass"] < 1.0 and "84%" in e["k"]  # Si: m_l ≈ 0.92 (exp.)
    coarse = admin.post("/api/data", files=[("files", ("si.bands.out", (DATA / "si.bands.out").read_bytes()))]).json()[0]["id"]
    assert any("Pontos no caminho" in n for n in admin.get(f"/api/data/{coarse}/effective-mass").json()["notes"])
    metal = admin.post("/api/data", files=[("files", ("fe.bands.out", (DATA / "pdos_fe" / "fe.bands.out").read_bytes()))]).json()[0]["id"]
    assert admin.get(f"/api/data/{metal}/effective-mass").status_code == 422


# ---------------------------------------------------------------- convergence and relaxation (real QE 7.2, Si)


def test_convergence_series_and_k_mesh(app, admin):
    files = [{"filename": p.name, "text": p.read_text()} for p in sorted((DATA / "conv_si").iterdir())]
    r = admin.post("/api/tools/convergence", json={"files": files, "tol_meV": 2}).json()
    assert [x["kmesh"] for x in r["k"]["rows"]] == ["2×2×2", "3×3×3", "4×4×4", "6×6×6", "8×8×8", "10×10×10"]
    assert [x["ecut"] for x in r["ecut"]["rows"]] == [12, 16, 20, 24, 28, 32, 40]  # the shared 24 Ry / 6×6×6 run once
    assert r["ecut"]["by_energy"]["ecut"] == 32 and r["k"]["by_energy"]["kmesh"] == "8×8×8"
    assert r["ecut"]["by_pressure"]["ecut"] == 24 and r["ecut"]["rows"][-1]["dE_meV_atom"] == 0
    strict = admin.post("/api/tools/convergence", json={"files": files, "tol_meV": 1}).json()
    assert any("valores maiores" in n for n in strict["ecut"]["notes"]) and strict["ecut"]["recommended"] is None
    assert r["ecut"]["recommended"]["ecut"] == 32 and r["k"]["recommended"]["kmesh"] == "8×8×8"
    bad = admin.post("/api/tools/convergence", json={"files": files[:1]})
    assert bad.status_code == 422


def test_relax_and_vc_relax_steps_and_final_structure(app, admin):
    p = parse((DATA / "relax_si" / "vcrelax.out").read_bytes(), "vcrelax.out")
    names = [c.name for c in p.columns]
    assert p.kind == "relax" and names == ["Passo", "E − E_final", "Força total", "Pressão", "Volume"]
    assert p.meta["converged"] and p.meta["calculation"] == "vc-relax" and abs(p.meta["final_pressure_kbar"]) < 1
    vol = p.columns[4].values
    assert vol[0] < 36 and abs(vol[-1] - 41.109) < 0.01
    r = parse((DATA / "relax_si" / "relax.out").read_bytes(), "relax.out")
    assert r.meta["calculation"] == "relax" and "Volume" not in [c.name for c in r.columns] and r.meta["ionic_steps"] == 4
    did = admin.post("/api/data", files=[("files", ("vcrelax.out", (DATA / "relax_si" / "vcrelax.out").read_bytes()))]).json()[0]["id"]
    pos = admin.get(f"/api/data/{did}/structure?fmt=poscar").text
    from quanta.tools.structure import parse_structure

    s = parse_structure(pos, "POSCAR")
    assert abs(s.volume - 41.10918) < 1e-3 and s.species == ["Si", "Si"]
    cif = parse_structure(admin.get(f"/api/data/{did}/structure?fmt=cif").text, "x.cif")
    assert abs(cif.volume - 41.10918) < 1e-2 and len(cif.species) == 2
    assert admin.get(f"/api/data/{did}/structure?fmt=xyz").text.startswith("2\n")


# ---------------------------------------------------------------- magnetic moments per site


def test_qe_site_moments_antiferromagnet():
    """Real QE 7.2 run: bcc Fe as two sites (Fe1, Fe2) started with opposite spins."""
    p = parse((DATA / "fe_afm.scf.out").read_bytes(), "fe_afm.scf.out")
    names = [c.name for c in p.columns]
    assert "Magnetização total" in names and "Magnetização absoluta" in names
    sites = p.meta["site_moments"]
    assert [s["label"] for s in sites] == ["Fe1", "Fe2"]
    assert sites[0]["moment"] > 1.4 and sites[1]["moment"] < -1.4
    tot = p.columns[names.index("Magnetização total")].values
    assert abs(tot[-1]) < 0.05  # moments cancel


OUTCAR = """ vasp.6.3.2 18Jan22 (build Mar 13 2022) complex
 POTCAR:    PAW_PBE Fe 06Sep2000
 POTCAR:    PAW_PBE O 08Apr2002
   ions per type =               2   2
  FREE ENERGIE OF THE ION-ELECTRON SYSTEM (eV)
  ---------------------------------------------------
  free  energy   TOTEN  =       -38.10000000 eV

  energy  without entropy=      -38.09000000  energy(sigma->0) =      -38.09500000
 E-fermi :   5.1234     XC(G=0):  -9.0000     alpha+bet : -5.0000
 number of electron      32.0000000 magnetization       0.0000100
 magnetization (x)

# of ion       s       p       d       tot
------------------------------------------
    1        0.021   0.015   3.512   3.548
    2       -0.021  -0.015  -3.512  -3.548
    3        0.000   0.001   0.000   0.001
    4        0.000  -0.001   0.000  -0.001
--------------------------------------------------
tot          0.000   0.000   0.000   0.000
"""


def test_outcar_moments_by_ion():
    p = parse(OUTCAR.encode(), "OUTCAR")
    assert p.reader == "vasp_outcar" and p.meta["final_E0_eV"] == -38.095 and p.meta["fermi_eV"] == 5.1234
    s = p.meta["site_moments"]
    assert [x["label"] for x in s] == ["Fe", "Fe", "O", "O"] and s[1]["moment"] == -3.548 and s[0]["orbitals"]["d"] == 3.512


# ---------------------------------------------------------------- fat bands


def test_fat_bands_qe_projwfc_sent_with_bands(app, admin):
    """Real QE 7.2: L–Γ–X bands + projwfc.x run on them. At Γ the lowest band is s, the valence top is p."""
    files = [("files", ("si.bands.out", (DATA / "si_fine.bands.out").read_bytes())),
             ("files", ("si.projwfc.out", (DATA / "si_fine.projwfc.out").read_bytes()))]
    out = admin.post("/api/data", files=files).json()
    assert len(out) == 1 and out[0]["kind"] == "bands" and out[0]["filename"] == "si.bands.fatbands.zip"
    d = admin.get(f"/api/data/{out[0]['id']}").json()
    assert d["meta"]["proj_groups"] == ["Si", "Si s", "Si p"]
    col = {c["name"]: v for c, v in zip(d["columns"], d["data"])}
    g = 100  # Γ
    assert col["peso Si s · Banda 1"][g] > 0.95 and all(col[f"peso Si p · Banda {b}"][g] > 0.9 for b in (2, 3, 4))
    assert d["meta"]["gap_eV"] > 0.5  # the band analysis is untouched
    # the projections of another calculation are refused, the bands are not lost
    wrong = admin.post("/api/data", files=[("files", ("si.bands.out", (DATA / "si.bands.out").read_bytes())),
                                           ("files", ("si.projwfc.out", (DATA / "si_fine.projwfc.out").read_bytes()))]).json()
    assert "mesmo cálculo" in wrong[0]["error"]
    alone = admin.post("/api/data", files=[("files", ("si.projwfc.out", (DATA / "si_fine.projwfc.out").read_bytes()))]).json()
    assert "envie junto" in alone[0]["error"]


def test_fat_bands_vasp_procar(app, admin):
    nk, nb = 8, 3
    lines = ["PROCAR lm decomposed", f"# of k-points:  {nk}         # of bands:   {nb}         # of ions:   2", ""]
    for k in range(nk):
        lines += [f" k-point {k + 1:5d} :    0.0 0.0 0.0     weight = 0.125", ""]
        for b in range(nb):
            s = 0.8 if b == 0 else 0.1  # first band mostly s, the others p
            lines += [f"band {b + 1:5d} # energy   -1.0 # occ.  1.0", "",
                      "ion      s     py     pz     px    dxy    dyz    dz2    dxz  x2-y2    tot"]
            for ion in (1, 2):
                p = (1 - s) / 3 / 2
                lines.append(f"    {ion}  {s / 2:.3f}  {p:.3f}  {p:.3f}  {p:.3f}  0.000  0.000  0.000  0.000  0.000  0.500")
            lines += ["tot    0.8  0.1  0.1  0.1  0  0  0  0  0  1.0", ""]
    files = [("files", ("vasprun.xml", _vasprun())), ("files", ("PROCAR", "\n".join(lines).encode()))]
    out = admin.post("/api/data", files=files).json()
    assert len(out) == 1 and not out[0]["error"]
    d = admin.get(f"/api/data/{out[0]['id']}").json()
    col = {c["name"]: v for c, v in zip(d["columns"], d["data"])}
    assert d["meta"]["proj_groups"] == ["Si", "Si s", "Si p"]
    assert abs(col["peso Si s · Banda 1"][0] - 0.8) < 1e-6 and abs(col["peso Si p · Banda 2"][3] - 0.9) < 1e-3


# ---------------------------------------------------------------- phonons


def test_phonons_matdyn_with_structure(app, admin):
    """Real QE 7.2: Si, ph.x on a 3×3×3 q grid, q2r.x, matdyn.x along Γ–X–W–Γ–L (path written by hand)."""
    ph = DATA / "phonon_si"
    out = admin.post("/api/data", files=[("files", ("si.freq", (ph / "si.freq").read_bytes())),
                                         ("files", ("ph.out", (ph / "ph.out").read_bytes())),
                                         ("files", ("si.phdos", (ph / "si.phdos").read_bytes()))]).json()
    kinds = {o["filename"]: o["kind"] for o in out}
    assert kinds["si.freq"] == "phonons" and kinds["si.phdos"] == "phonon_dos"
    d = admin.get(f"/api/data/{next(o['id'] for o in out if o['filename'] == 'si.freq')}").json()
    m = d["meta"]
    assert [lab for _, lab in m["kpath_labels"]] == ["Γ", "X", "W", "Γ", "L"]
    assert m["modes"] == 6 and 505 < m["max_freq_cm"] < 525  # optical mode of Si at Γ (exp. 520 cm⁻¹)
    assert "min_freq_cm" not in m
    # alone: only Γ can be named, and the user is told what to send
    alone = parse((ph / "si.freq").read_bytes(), "si.freq")
    assert any("envie junto" in n for n in alone.notes)


BAND_YAML = """nqpoint: 3
npath: 1
reciprocal_lattice:
- [ -0.18416, 0.18416, 0.18416 ] # a*
- [ 0.18416, -0.18416, 0.18416 ] # b*
- [ 0.18416, 0.18416, -0.18416 ] # c*
natom: 2
lattice:
- [ 0.0000, 2.7150, 2.7150 ] # a
- [ 2.7150, 0.0000, 2.7150 ] # b
- [ 2.7150, 2.7150, 0.0000 ] # c
points:
- symbol: Si # 1
  coordinates: [ 0.00, 0.00, 0.00 ]
  mass: 28.085500
- symbol: Si # 2
  coordinates: [ 0.25, 0.25, 0.25 ]
  mass: 28.085500

phonon:
- q-position: [ 0.0000000, 0.0000000, 0.0000000 ]
  distance: 0.0000000
  label: '$\\Gamma$'
  band:
  - # 1
    frequency: -0.0100000
  - # 2
    frequency: 15.5000000
- q-position: [ 0.2500000, 0.0000000, 0.2500000 ]
  distance: 0.05
  band:
  - # 1
    frequency: -1.2000000
  - # 2
    frequency: 15.0000000
- q-position: [ 0.5000000, 0.0000000, 0.5000000 ]
  distance: 0.1
  label: 'X'
  band:
  - # 1
    frequency: 4.2000000
  - # 2
    frequency: 13.9000000
"""


def test_phonopy_band_yaml_and_imaginary_modes():
    p = parse(BAND_YAML.encode(), "band.yaml")
    assert p.reader == "phonopy_band" and p.kind == "phonons"
    assert [lab for _, lab in p.meta["kpath_labels"]] == ["Γ", "X"]
    assert abs(p.meta["max_freq_cm"] - 15.5 * 33.3564) < 0.1  # THz → cm⁻¹
    assert p.meta["min_freq_cm"] < -39 and any("imaginárias" in n for n in p.notes)


# ---------------------------------------------------------------- optics


def test_optics_epsilon_x_grouped(app, admin):
    """Real QE 7.2: Si, nscf 10×10×10 + epsilon.x. The three files become one optics dataset."""
    o = DATA / "optics_si"
    out = admin.post("/api/data", files=[("files", (n, (o / n).read_bytes())) for n in ("epsr_si.dat", "epsi_si.dat", "eels_si.dat")]).json()
    assert len(out) == 1 and out[0]["kind"] == "optics" and out[0]["filename"] == "si.optics.zip"
    d = admin.get(f"/api/data/{out[0]['id']}").json()
    names = [c["name"] for c in d["columns"]]
    assert names[:7] == ["E", "ε₁", "ε₂", "n", "κ", "Absorção α", "Refletividade R"]
    m = d["meta"]
    assert 3.3 < m["eps2_peak_eV"] < 4.3 and 3.3 < m["n_static"] < 4.2  # Si: E₁/E₂ peaks, n ≈ 3.4–4
    col = dict(zip(names, d["data"]))
    assert all(0 <= r < 1 for r in col["Refletividade R"]) and min(col["Absorção α"]) >= 0
    alone = admin.post("/api/data", files=[("files", ("epsr_si.dat", (o / "epsr_si.dat").read_bytes()))]).json()
    assert "epsi" in alone[0]["error"]


def test_optics_vasprun():
    xml = _vasprun(False).replace(b"</calculation>", b"""<dielectricfunction><imag><array><set>
<r>0.0 0 0 0 0 0 0</r><r>1.0 0.5 0.5 0.5 0 0 0</r><r>2.0 4.0 4.0 4.0 0 0 0</r><r>3.0 1.0 1.0 1.0 0 0 0</r></set></array></imag>
<real><array><set><r>0.0 12 12 12 0 0 0</r><r>1.0 13 13 13 0 0 0</r><r>2.0 8 8 8 0 0 0</r><r>3.0 -2 -2 -2 0 0 0</r></set></array></real>
</dielectricfunction></calculation>""")
    p = parse(xml, "vasprun.xml")
    assert p.kind == "optics" and p.meta["eps2_peak_eV"] == 2.0 and abs(p.meta["eps_static"] - 13) < 1e-9
    n = p.columns[3].values
    assert abs(n[0] - (((13 ** 2 + 0.25) ** 0.5 + 13) / 2) ** 0.5) < 1e-4


# ---------------------------------------------------------------- Fermi surface


def test_fermi_surface_pb(app, admin):
    """Real QE 7.2: fcc Pb, nscf 16×16×16 + fs.x. Two bands cross E_F; the surfaces sit inside the first zone."""
    out = admin.post("/api/data", files=[("files", ("pb_fs.bxsf", (DATA / "pb_fs.bxsf").read_bytes()))]).json()
    assert out[0]["kind"] == "fermi_surface"
    d = admin.get(f"/api/data/{out[0]['id']}").json()
    assert d["meta"]["fermi_eV"] == 11.4411 and d["meta"]["bands_crossing"] == "7, 8"
    fs = admin.get(f"/api/data/{out[0]['id']}/fermi-surface").json()
    assert set(fs["surfaces"]) == {"7", "8"} and len(fs["bz"]["vertices"]) == 24
    assert fs["bz"]["points"]["X"] == [0.0, 1.0, 0.0] or sorted(map(abs, fs["bz"]["points"]["X"])) == [0.0, 0.0, 1.0]
    for tris in fs["surfaces"].values():
        assert len(tris) > 1000
        # every triangle centroid inside the truncated octahedron (|kx|+|ky|+|kz| ≤ 1.5, |ki| ≤ 1, in 2π/a)
        for t in tris[::50]:
            c = [sum(p[i] for p in t) / 3 for i in range(3)]
            assert sum(map(abs, c)) <= 1.5 + 0.05 and max(map(abs, c)) <= 1.05
    # the closed sheet of band 7 is around Γ, well inside the zone
    assert max(max(sum(x * x for x in p) ** 0.5 for p in t) for t in fs["surfaces"]["7"]) < 0.8
    none = admin.get(f"/api/data/{out[0]['id']}/fermi-surface", params={"level": 100}).json()
    assert none["surfaces"] == {}

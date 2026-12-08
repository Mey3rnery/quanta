import math

from quanta.tools.dft import Options, incar, kpoints, poscar, qe_input
from quanta.tools.structure import kgrid, parse_structure

OPS = [f"x{cx},y{cy},z{cz}" for cx, cy, cz in [("", "", ""), ("", "+1/2", "+1/2"), ("+1/2", "", "+1/2"), ("+1/2", "+1/2", "")]]
OPS += [f"x+1/4{cx},y+1/4{cy},z+1/4{cz}" for cx, cy, cz in [("", "", ""), ("", "+1/2", "+1/2"), ("+1/2", "", "+1/2"), ("+1/2", "+1/2", "")]]
SI_CIF = ("data_Si\n_chemical_formula_sum 'Si'\n_cell_length_a 5.4307(2)\n_cell_length_b 5.4307(2)\n_cell_length_c 5.4307(2)\n"
          "_cell_angle_alpha 90\n_cell_angle_beta 90\n_cell_angle_gamma 90\nloop_\n_space_group_symop_operation_xyz\n"
          + "\n".join(f"'{o}'" for o in OPS) +
          "\nloop_\n_atom_site_label\n_atom_site_type_symbol\n_atom_site_fract_x\n_atom_site_fract_y\n_atom_site_fract_z\nSi1 Si 0 0 0\n")


def test_cif_symmetry_expansion_and_kgrid():
    s = parse_structure(SI_CIF, "Si.cif")
    assert len(s.species) == 8 and s.formula == "Si" and abs(s.volume - 5.4307 ** 3) < 1e-6
    assert [0.25, 0.25, 0.25] in [[round(v, 6) for v in p] for p in s.frac]
    # |b| = 2π/a = 1.157 Å⁻¹ → spacing 0.2 gives ceil(5.78) = 6
    assert kgrid(s.cell, 0.2) == [6, 6, 6]


def test_hexagonal_cell_and_poscar_variants():
    hcp = parse_structure("data_Co\n_cell_length_a 2.507\n_cell_length_b 2.507\n_cell_length_c 4.069\n_cell_angle_alpha 90\n"
                          "_cell_angle_beta 90\n_cell_angle_gamma 120\nloop_\n_symmetry_equiv_pos_as_xyz\nx,y,z\n-x,-y,z+1/2\n"
                          "loop_\n_atom_site_label\n_atom_site_fract_x\n_atom_site_fract_y\n_atom_site_fract_z\nCo1 0.3333 0.6667 0.25\n", "co.cif")
    assert len(hcp.species) == 2 and abs(hcp.to_dict()["angles"][2] - 120) < 1e-9
    assert abs(hcp.volume - 2.507 ** 2 * math.sqrt(3) / 2 * 4.069) < 1e-6
    cart = parse_structure("Fe bcc\n2.87\n1 0 0\n0 1 0\n0 0 1\nFe\n2\nCartesian\n0 0 0\n0.5 0.5 0.5\n", "POSCAR")
    assert cart.frac[1] == [0.5, 0.5, 0.5] and cart.cell[0][0] == 2.87
    vol = parse_structure("NaCl\n-179.406\n1 0 0\n0 1 0\n0 0 1\nNa Cl\n1 1\nDirect\n0 0 0\n0.5 0.5 0.5\n", "POSCAR")
    assert abs(vol.volume - 179.406) < 1e-6 and vol.species == ["Na", "Cl"]
    mol = parse_structure("3\nwater\nO 0 0 0\nH 0.757 0.586 0\nH -0.757 0.586 0\n", "h2o.xyz")
    assert mol.formula == "OH2" and "vácuo" in mol.notes[0]


def test_qe_input_cards():
    s = parse_structure("Fe bcc\n2.87\n1 0 0\n0 1 0\n0 0 1\nFe\n2\nDirect\n0 0 0\n0.5 0.5 0.5\n", "POSCAR")
    txt = qe_input(s, Options(calculation="vc-relax", metal=True, spin=True, hubbard_u={"Fe": 4}, functional="PBEsol"))
    for part in ("calculation = 'vc-relax'", "nat = 2", "ntyp = 1", "ecutrho = 400.0", "input_dft = 'pbesol'",
                 "nspin = 2", "starting_magnetization(1) = 0.5", "&IONS", "&CELL", "CELL_PARAMETERS angstrom",
                 "ATOMIC_POSITIONS crystal", "K_POINTS automatic", "HUBBARD {ortho-atomic}", "U Fe-3d 4.0", "Fe    55.8450"):
        assert part in txt, part
    assert txt.count("\n  Fe ") == 2 + 1  # two positions + species line


def test_vasp_files():
    s = parse_structure(SI_CIF, "Si.cif")
    p = poscar(s)
    assert p.splitlines()[5].split() == ["Si"] and p.splitlines()[6].split() == ["8"] and "Direct" in p
    assert parse_structure(p, "POSCAR").frac == s.frac  # round-trip
    gd = parse_structure("GdN\n4.99\n1 0 0\n0 1 0\n0 0 1\nGd N\n1 1\nDirect\n0 0 0\n0.5 0.5 0.5\n", "POSCAR")
    i = incar(gd, Options(spin=True, hubbard_u={"Gd": 6.7}, calculation="relax"))
    assert "ISIF = 2" in i and "LDAUL = 3 -1" in i and "LDAUU = 6.7 0" in i and "LMAXMIX = 6" in i and "MAGMOM = 1*2.5 1*0" in i
    assert kpoints(gd, Options(k_spacing=0.3)).splitlines()[3].split() == ["5", "5", "5"]


def test_api(admin):
    r = admin.post("/api/tools/structure", json={"text": SI_CIF, "filename": "Si.cif"}).json()
    assert r["natoms"] == 8 and r["suggest"]["kgrid"]["0.2"] == [6, 6, 6]
    g = admin.post("/api/tools/generate", json={"text": SI_CIF, "filename": "Si.cif", "code": "qe", "prefix": "si"}).json()
    assert list(g["files"]) == ["si.scf.in"] and "pw.x" in g["run"]
    v = admin.post("/api/tools/generate", json={"text": SI_CIF, "filename": "Si.cif", "code": "vasp"}).json()
    assert set(v["files"]) == {"POSCAR", "INCAR", "KPOINTS"} and any("POTCAR" in n for n in v["notes"])
    assert admin.post("/api/tools/structure", json={"text": "isto não é uma estrutura"}).status_code == 422


# ---------------------------------------------------------------- Bravais lattice and k-path

from quanta.tools.structure import Structure, cell_from_params  # noqa: E402
from quanta.tools.symmetry import kpath  # noqa: E402  (after the original tests)

FCC = [[0, 0, 0], [0, 0.5, 0.5], [0.5, 0, 0.5], [0.5, 0.5, 0]]
BODY = [[0, 0, 0], [0.5, 0.5, 0.5]]


def _lat(params, centring=([0, 0, 0],), atoms=(("Si", (0, 0, 0)),)):
    sp, fr = [], []
    for el, p in atoms:
        for t in centring:
            sp.append(el)
            fr.append([(p[i] + t[i]) % 1 for i in range(3)])
    return Structure(cell_from_params(*params), sp, fr)


def test_bravais_lattices_and_variants():
    cases = [
        ((4, 4, 4, 90, 90, 90), [[0, 0, 0]], "CUB"), ((4, 4, 4, 90, 90, 90), FCC, "FCC"), ((3, 3, 3, 90, 90, 90), BODY, "BCC"),
        ((3, 3, 5, 90, 90, 90), [[0, 0, 0]], "TET"), ((4, 4, 3, 90, 90, 90), BODY, "BCT1"), ((3, 3, 5, 90, 90, 90), BODY, "BCT2"),
        ((5, 3, 4, 90, 90, 90), [[0, 0, 0]], "ORC"), ((6, 3, 5, 90, 90, 90), FCC, "ORCF1"), ((4, 6, 5, 90, 90, 90), FCC, "ORCF2"),
        ((4, 5, 3, 90, 90, 90), BODY, "ORCI"), ((5, 4, 3, 90, 90, 90), [[0, 0, 0], [0, 0.5, 0.5]], "ORCC"),
        ((3, 3, 5, 90, 90, 120), [[0, 0, 0]], "HEX"), ((4, 4, 4, 70, 70, 70), [[0, 0, 0]], "RHL1"),
        ((4, 4, 4, 110, 110, 110), [[0, 0, 0]], "RHL2"), ((4, 4, 11, 90, 90, 120), [[0, 0, 0], [2 / 3, 1 / 3, 1 / 3], [1 / 3, 2 / 3, 2 / 3]], "RHL1"),
        ((4, 4, 25, 90, 90, 120), [[0, 0, 0], [1 / 3, 2 / 3, 1 / 3], [2 / 3, 1 / 3, 2 / 3]], "RHL1"),
        ((4, 5, 6, 90, 100, 90), [[0, 0, 0]], "MCL"), ((5, 4, 6, 90, 110, 90), [[0, 0, 0], [0.5, 0.5, 0]], "MCLC1"),
        ((3.9, 5.1, 6.2, 87, 86, 84), [[0, 0, 0]], "TRI1a"),
    ]
    for params, cen, variant in cases:
        kp = kpath(_lat(params, cen))
        assert kp.lattice.variant == variant, (params, kp.lattice.variant)
        assert len(kp.lattice.species) == 1  # always reduced to the primitive cell
        assert "Γ" in kp.points and kp.path


def test_kpath_geometry_and_atoms_lower_the_symmetry():
    si = parse_structure(SI_CIF, "Si.cif")
    kp = kpath(si)
    assert kp.lattice.kind == "FCC" and len(kp.lattice.species) == 2 and kp.lattice.point_group_order == 48
    assert abs(kp.length("Γ", "X") - 2 * math.pi / 5.4307) < 1e-6
    assert abs(kp.length("Γ", "L") - math.sqrt(3) * math.pi / 5.4307) < 1e-6
    # a cubic box whose atoms only have 4/mmm symmetry is tetragonal
    tet = _lat((4, 4, 4, 90, 90, 90), atoms=(("Ti", (0, 0, 0)), ("O", (0, 0, 0.3))))
    assert kpath(tet).lattice.kind == "TET"
    # trigonal crystal on a hexagonal lattice (Bi2Te3-like layer) uses the HEX path
    trig = _lat((4.4, 4.4, 30, 90, 90, 120), atoms=(("Bi", (1 / 3, 2 / 3, 0.4)), ("Bi", (2 / 3, 1 / 3, 0.6)), ("Te", (0, 0, 0))))
    assert kpath(trig).lattice.kind == "HEX" and kpath(trig).lattice.system == "trigonal"
    # general position breaks the monoclinic 2-fold → triclinic
    p1 = _lat((6, 5, 4, 90, 115, 90), atoms=(("Si", (0, 0, 0)), ("O", (0.13, 0.21, 0.37))))
    assert kpath(p1).lattice.kind == "TRI"


def test_band_inputs_qe_and_vasp():
    from quanta.tools.symmetry import standard_structure

    si = parse_structure(SI_CIF, "Si.cif")
    kp = kpath(si)
    prim = standard_structure(kp)
    assert len(prim.species) == 2 and abs(prim.volume - 5.4307 ** 3 / 4) < 1e-6
    txt = qe_input(prim, Options(calculation="bands", nbnd=12), kpath(prim))
    assert "verbosity = 'high'" in txt and "nbnd = 12" in txt and "K_POINTS crystal_b" in txt
    assert "    0.50000000   0.00000000   0.50000000" in txt and "!G" in txt and "!X" in txt
    k = kpoints(prim, Options(calculation="bands"), kpath(prim))
    assert k.splitlines()[2] == "Line-mode" and k.count("! G") == 3
    nscf = qe_input(prim, Options(calculation="nscf", k_spacing=0.3))
    assert "tetrahedra_opt" in nscf


def test_generate_endpoint_uses_primitive_cell(app, admin):
    c = admin
    r = c.post("/api/tools/structure", json={"text": SI_CIF, "filename": "Si.cif"})
    assert r.status_code == 200
    sym = r.json()["symmetry"]
    assert sym["lattice"] == "FCC" and sym["primitive"]["natoms"] == 2 and sym["path"][0][:3] == ["Γ", "X", "W"]
    r = c.post("/api/tools/generate", json={"text": SI_CIF, "filename": "Si.cif", "calculation": "bands", "prefix": "si"})
    out = r.json()
    assert "nat = 2" in out["files"]["si.bands.in"] and any("FCC" in n for n in out["notes"])
    r = c.post("/api/tools/generate", json={"text": SI_CIF, "filename": "Si.cif", "primitive": False})
    assert "nat = 8" in r.json()["files"]["calc.scf.in"]


def test_brillouin_zone_shapes_and_view(admin):
    from quanta.tools.structure import parse_structure
    from quanta.tools.symmetry import kpath
    from quanta.tools.view import view

    def bz(text):
        s = parse_structure(text, "POSCAR")
        return view(s, kpath(s))["bz"]

    fcc = bz("Si\n5.43\n0 0.5 0.5\n0.5 0 0.5\n0.5 0.5 0\nSi\n2\nDirect\n0 0 0\n0.25 0.25 0.25\n")
    assert len(fcc["vertices"]) == 24 and sorted(len(f) for f in fcc["faces"]) == [4] * 6 + [6] * 8  # truncated octahedron
    bcc = bz("Fe\n2.87\n-0.5 0.5 0.5\n0.5 -0.5 0.5\n0.5 0.5 -0.5\nFe\n1\nDirect\n0 0 0\n")
    assert len(bcc["vertices"]) == 14 and len(bcc["faces"]) == 12  # rhombic dodecahedron
    hexa = bz("C\n1\n2.46 0 0\n-1.23 2.1304 0\n0 0 6.7\nC\n2\nDirect\n0 0 0.25\n0.3333333 0.6666667 0.25\n")
    assert len(hexa["vertices"]) == 12 and len(hexa["faces"]) == 8  # hexagonal prism
    assert {"Γ", "X", "L", "W", "K", "U"} <= set(fcc["points"])
    out = admin.post("/api/tools/structure", json={"text": "Si\n5.43\n0 0.5 0.5\n0.5 0 0.5\n0.5 0.5 0\nSi\n2\nDirect\n0 0 0\n0.25 0.25 0.25\n",
                                                   "filename": "POSCAR"}).json()
    c = out["view"]["crystal"]
    assert len(c["atoms"]) == 9 and len(c["bonds"]) == 4  # 8 corners + 1 inside, the 4 tetrahedral bonds


SI_POSCAR = "Si\n5.43\n0 0.5 0.5\n0.5 0 0.5\n0.5 0.5 0\nSi\n2\nDirect\n0 0 0\n0.25 0.25 0.25\n"


def test_convergence_series_and_slurm(admin):
    base = {"text": SI_POSCAR, "filename": "POSCAR", "prefix": "si"}
    r = admin.post("/api/tools/generate", json={**base, "series": "ecut", "series_values": [20, 30, 40],
                                                "slurm": {"partition": "cpu", "ntasks_per_node": 32, "time": "2:00:00",
                                                          "modules": "quantum-espresso/7.2\nsource /opt/intel/setvars.sh"}}).json()
    names = sorted(r["files"])
    assert names == ["job.sh", "si.ecut20.in", "si.ecut30.in", "si.ecut40.in"]
    assert "ecutwfc = 30" in r["files"]["si.ecut30.in"].replace("30.0", "30") and "prefix = 'si_ecut30'" in r["files"]["si.ecut30.in"]
    job = r["files"]["job.sh"]
    assert "#SBATCH --partition=cpu" in job and "#SBATCH --ntasks-per-node=32" in job
    assert "module load quantum-espresso/7.2" in job and "\nsource /opt/intel/setvars.sh" in job
    assert 'srun pw.x -in "$f"' in job and r["run"] == "sbatch job.sh"
    k = admin.post("/api/tools/generate", json={**base, "series": "kpoints"}).json()
    meshes = [n for n in k["files"] if n.startswith("si.k")]
    assert len(meshes) >= 4
    assert len(set(k["files"][n].split("K_POINTS")[1] for n in meshes)) == len(meshes)  # no duplicated mesh
    v = admin.post("/api/tools/generate", json={**base, "code": "vasp", "series": "ecut", "series_values": [400, 500]}).json()
    assert v["files"]["ecut500/INCAR"].count("ENCUT = 500") == 1 and "ecut400/POSCAR" in v["files"]
    assert admin.post("/api/tools/generate", json={**base, "calculation": "bands", "series": "ecut"}).status_code == 422
    bad = admin.post("/api/tools/generate", json={**base, "slurm": {"partition": "cpu; rm -rf /"}})
    assert bad.status_code == 422


def test_generate_zip(admin):
    import io
    import zipfile

    r = admin.post("/api/tools/generate/zip", json={"text": SI_POSCAR, "filename": "POSCAR", "prefix": "si", "code": "vasp",
                                                    "series": "kpoints", "series_values": [0.4, 0.2],
                                                    "slurm": {"modules": "vasp/6.4"}})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "si/job.sh" in names and "si/LEIA-ME.txt" in names and sum(n.endswith("/INCAR") for n in names) == 2

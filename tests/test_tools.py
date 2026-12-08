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

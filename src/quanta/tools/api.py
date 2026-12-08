"""Calculation helpers: structure → Quantum ESPRESSO / VASP inputs."""

from dataclasses import fields
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core.deps import current_user
from . import convergence, dft, eos, view
from .structure import HUBBARD_SHELL, MAGNETIC, kgrid, parse_structure
from .symmetry import kpath, standard_structure

router = APIRouter(prefix="/api/tools", dependencies=[Depends(current_user)])


class StructureIn(BaseModel):
    text: str = Field(min_length=10, max_length=2_000_000)
    filename: str = Field("", max_length=255)


class GenIn(StructureIn):
    code: Literal["qe", "vasp"] = "qe"
    calculation: Literal["scf", "relax", "vc-relax", "nscf", "bands"] = "scf"
    functional: Literal["PBE", "PBEsol", "LDA"] = "PBE"
    ecutwfc: float = Field(50, gt=5, le=400)
    ecutrho: float | None = Field(None, gt=5, le=3200)
    k_spacing: float = Field(0.25, gt=0.02, le=2)
    metal: bool = False
    smearing_ry: float = Field(0.01, gt=0, le=0.1)
    spin: bool = False
    magmom: dict[str, float] = {}
    hubbard_u: dict[str, float] = {}
    conv_thr: float = Field(1e-8, gt=0, le=1e-3)
    prefix: str = Field("calc", pattern=r"^[A-Za-z0-9_.-]{1,40}$")
    pseudo_dir: str = Field("./pseudo", max_length=300)
    pseudo: dict[str, str] = {}
    vdw: Literal["none", "d3"] = "none"
    soc: bool = False
    primitive: bool = True
    nbnd: int | None = Field(None, ge=1, le=10000)
    path_points: int = Field(100, ge=10, le=2000)


def _kpath(s):
    try:
        return kpath(s)
    except (ValueError, KeyError, IndexError, ZeroDivisionError, TypeError):
        return None


def _structure(data: StructureIn):
    try:
        return parse_structure(data.text, data.filename)
    except (ValueError, IndexError, KeyError, ZeroDivisionError) as e:
        raise HTTPException(422, f"não consegui ler a estrutura: {e}") from None


@router.post("/structure")
def structure(data: StructureIn):
    s = _structure(data)
    out = s.to_dict()
    out["suggest"] = {
        "magnetic": [e for e in s.elements if e in MAGNETIC],
        "hubbard": {e: HUBBARD_SHELL[e] for e in s.elements if e in HUBBARD_SHELL},
        "kgrid": {str(sp): kgrid(s.cell, sp) for sp in (0.4, 0.3, 0.25, 0.2, 0.15)},
    }
    kp = _kpath(s)
    out["symmetry"] = kp.to_dict() if kp else None
    out["view"] = view.view(s, kp)
    if kp:
        prim = standard_structure(kp)
        out["suggest"]["kgrid_primitive"] = {str(sp): kgrid(prim.cell, sp) for sp in (0.4, 0.3, 0.25, 0.2, 0.15)}
    return out


@router.post("/generate")
def generate(data: GenIn):
    s = _structure(data)
    opts = dft.Options(**{f.name: getattr(data, f.name) for f in fields(dft.Options)})
    kp = _kpath(s)
    notes = list(s.notes)
    if kp and data.primitive and len(kp.lattice.species) < len(s.species):
        s = standard_structure(kp, s.name)
        kp = _kpath(s)  # same path, now expressed in the cell written to the input
        notes.append(f"usei a célula primitiva padrão ({len(s.species)} átomos): use a mesma célula no scf e nas bandas")
    elif kp and data.primitive and data.calculation == "bands":
        notes.append("caminho de bandas na convenção de Setyawan-Curtarolo, nas coordenadas da sua célula")
    if data.calculation == "bands":
        if kp is None:
            notes.append("não consegui identificar a rede: o caminho de bandas não foi gerado")
        else:
            notes.append(f"rede {kp.lattice.variant}: caminho {' | '.join('–'.join(x) for x in kp.path)}")
        if data.code == "qe":
            notes.append("rode antes o scf com o mesmo prefix/outdir; aumente nbnd para ver bandas de condução")
    if data.calculation == "nscf" and data.code == "qe":
        notes.append("nscf para DOS: malha 2× mais densa e tetraedros; depois rode dos.x com o arquivo .dos.in")
    if any(e in MAGNETIC for e in s.elements) and not (data.spin or data.magmom):
        notes.append("há elementos magnéticos: considere ligar o spin (magnetismo)")
    if data.metal is False and any(e in MAGNETIC for e in s.elements):
        notes.append("se o material for metálico, marque 'metal' (smearing)")
    if (data.spin or data.magmom) and any(e in MAGNETIC for e in s.elements):
        notes.append("ordem magnética inicial ferromagnética; para antiferromagnetismo, dê rótulos diferentes aos sítios "
                     "(ex.: Ni1 e Ni2 em espécies separadas) com magnetizações opostas, numa célula que comporte a ordem")
    k = kgrid(s.cell, data.k_spacing)
    if data.code == "qe":
        files = {f"{data.prefix}.{data.calculation}.in": dft.qe_input(s, opts, kp)}
        run = f"mpirun -np 4 pw.x -in {data.prefix}.{data.calculation}.in > {data.prefix}.{data.calculation}.out"
        if data.calculation == "nscf":
            files[f"{data.prefix}.dos.in"] = dft.dos_input(opts)
            run += f"\ndos.x -in {data.prefix}.dos.in > {data.prefix}.dos.out"
    else:
        files = {"POSCAR": dft.poscar(s), "INCAR": dft.incar(s, opts), "KPOINTS": dft.kpoints(s, opts, kp)}
        notes.append(dft.potcar_hint(s).strip())
        run = "mpirun -np 4 vasp_std" if not data.soc else "mpirun -np 4 vasp_ncl"
    return {"structure": s.to_dict(), "kgrid": k, "files": files, "notes": notes, "run": run,
            "symmetry": kp.to_dict() if kp else None}


class EosFile(BaseModel):
    filename: str = Field("", max_length=255)
    text: str = Field(min_length=1, max_length=20_000_000)


class EosIn(BaseModel):
    files: list[EosFile] = Field([], max_length=200)
    table: str = Field("", max_length=200_000)
    volume_unit: Literal["A3", "bohr3"] = "A3"
    energy_unit: Literal["eV", "Ry", "meV"] = "eV"


@router.post("/eos")
def equation_of_state(data: EosIn):
    try:
        pts = [eos.read_point(f.text, f.filename) for f in data.files]
        if data.table.strip():
            pts += eos.read_table(data.table, data.volume_unit, data.energy_unit)
        return eos.birch_murnaghan(pts)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


class ConvIn(BaseModel):
    files: list[EosFile] = Field(min_length=1, max_length=200)
    tol_meV: float = Field(1.0, gt=0, le=100)
    tol_kbar: float = Field(1.0, gt=0, le=100)


@router.post("/convergence")
def convergence_test(data: ConvIn):
    try:
        return convergence.analyze([convergence.read_run(f.text, f.filename) for f in data.files], data.tol_meV, data.tol_kbar)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    except AttributeError:
        raise HTTPException(422, "saída incompleta: faltam o corte, a malha k ou o número de átomos") from None

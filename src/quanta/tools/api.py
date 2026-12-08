"""Calculation helpers: structure → Quantum ESPRESSO / VASP inputs."""

from dataclasses import fields
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..core.deps import current_user
from . import dft
from .structure import HUBBARD_SHELL, MAGNETIC, kgrid, parse_structure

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
    return out


@router.post("/generate")
def generate(data: GenIn):
    s = _structure(data)
    opts = dft.Options(**{f.name: getattr(data, f.name) for f in fields(dft.Options)})
    notes = list(s.notes)
    if any(e in MAGNETIC for e in s.elements) and not (data.spin or data.magmom):
        notes.append("há elementos magnéticos: considere ligar o spin (magnetismo)")
    if data.metal is False and any(e in MAGNETIC for e in s.elements):
        notes.append("se o material for metálico, marque 'metal' (smearing)")
    if (data.spin or data.magmom) and any(e in MAGNETIC for e in s.elements):
        notes.append("ordem magnética inicial ferromagnética; para antiferromagnetismo, dê rótulos diferentes aos sítios "
                     "(ex.: Ni1 e Ni2 em espécies separadas) com magnetizações opostas, numa célula que comporte a ordem")
    k = kgrid(s.cell, data.k_spacing)
    if data.code == "qe":
        files = {f"{data.prefix}.{data.calculation}.in": dft.qe_input(s, opts)}
        run = f"mpirun -np 4 pw.x -in {data.prefix}.{data.calculation}.in > {data.prefix}.{data.calculation}.out"
    else:
        files = {"POSCAR": dft.poscar(s), "INCAR": dft.incar(s, opts), "KPOINTS": dft.kpoints(s, opts)}
        notes.append(dft.potcar_hint(s).strip())
        run = "mpirun -np 4 vasp_std" if not data.soc else "mpirun -np 4 vasp_ncl"
    return {"structure": s.to_dict(), "kgrid": k, "files": files, "notes": notes, "run": run}

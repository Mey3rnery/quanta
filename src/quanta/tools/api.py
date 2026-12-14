"""Calculation helpers: structure → Quantum ESPRESSO / VASP inputs; Monte Carlo with RASPA3 and VAMPIRE."""

import io
import re
import zipfile
from dataclasses import fields, replace
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..core.deps import current_user
from ..core.models import User
from . import convergence, dft, eos, jobs, montecarlo, view
from .structure import HUBBARD_SHELL, MAGNETIC, kgrid, parse_structure
from .symmetry import kpath, standard_structure

router = APIRouter(prefix="/api/tools", dependencies=[Depends(current_user)])


class StructureIn(BaseModel):
    text: str = Field(min_length=10, max_length=2_000_000)
    filename: str = Field("", max_length=255)


class SlurmIn(BaseModel):
    """Batch script for a Slurm cluster (the Quanta server never connects to the cluster)."""
    partition: str = Field("", max_length=60, pattern=r"^[A-Za-z0-9_,.-]*$")
    account: str = Field("", max_length=60, pattern=r"^[A-Za-z0-9_.-]*$")
    nodes: int = Field(1, ge=1, le=1000)
    ntasks_per_node: int = Field(16, ge=1, le=1024)
    time: str = Field("24:00:00", pattern=r"^(\d+-)?\d{1,3}:\d{2}(:\d{2})?$")
    modules: str = Field("", max_length=2000)  # one per line ("quantum-espresso/7.2" or a full "module load …" / source line)
    binary: str = Field("", max_length=300)  # pw.x / vasp_std path when not in PATH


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
    # convergence series (scf only): cutoffs (Ry for QE, eV for VASP) or k spacings (Å⁻¹); empty = sensible defaults
    series: Literal["none", "ecut", "kpoints"] = "none"
    series_values: list[float] = Field([], max_length=20)
    slurm: SlurmIn | None = None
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
    if data.series != "none":
        if data.calculation != "scf":
            raise HTTPException(422, "a série de convergência é feita com cálculos scf")
        files, run, more = _series(s, opts, kp, data)
        notes += more
        if data.slurm:
            files["job.sh"] = _slurm(data, run, f"{data.prefix}-conv")
            run = "sbatch job.sh"
        return {"structure": s.to_dict(), "kgrid": k, "files": files, "notes": notes, "run": run,
                "symmetry": kp.to_dict() if kp else None}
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
    if data.slurm:
        files["job.sh"] = _slurm(data, run, f"{data.prefix}-{data.calculation}")
        run = "sbatch job.sh"
    return {"structure": s.to_dict(), "kgrid": k, "files": files, "notes": notes, "run": run,
            "symmetry": kp.to_dict() if kp else None}


@router.post("/generate/zip")
def generate_zip(data: GenIn):
    """All generated files in one .zip (folders kept: VASP series use one folder per run)."""
    out = generate(data)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in out["files"].items():
            z.writestr(f"{data.prefix}/{name}", body)
        z.writestr(f"{data.prefix}/LEIA-ME.txt", "Como rodar:\n" + out["run"] + "\n\n" + "\n\n".join(out["notes"]) + "\n")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{data.prefix}.zip"'})


def _series(s, opts, kp, data):
    """One scf input per cutoff or k mesh, plus the loop that runs them all."""
    vasp = data.code == "vasp"
    files: dict[str, str] = {}
    notes = []
    if data.series == "ecut":
        vals = sorted(set(data.series_values)) or ([300, 350, 400, 450, 500, 550, 600, 700] if vasp else [25, 30, 35, 40, 50, 60, 70, 80])
        if not vasp and (min(vals) <= 5 or max(vals) > 400) or vasp and (min(vals) < 50 or max(vals) > 3000):
            raise HTTPException(422, "cortes fora da faixa (QE: Ry; VASP: eV)")
        for v in vals:
            tag = f"ecut{v:g}"
            if vasp:
                incar = re.sub(r"^ENCUT = .*$", f"ENCUT = {v:g}", dft.incar(s, opts), flags=re.M)
                files.update({f"{tag}/INCAR": incar, f"{tag}/POSCAR": dft.poscar(s), f"{tag}/KPOINTS": dft.kpoints(s, opts, kp)})
            else:
                ratio = (opts.ecutrho / opts.ecutwfc) if opts.ecutrho else None
                o = replace(opts, ecutwfc=float(v), ecutrho=ratio * v if ratio else None, prefix=f"{opts.prefix}_{tag}")
                files[f"{opts.prefix}.{tag}.in"] = dft.qe_input(s, o, kp)
        notes.append(f"série de corte: {', '.join(f'{v:g}' for v in vals)} {'eV' if vasp else 'Ry'}, com a malha k fixa "
                     f"({'×'.join(map(str, kgrid(s.cell, data.k_spacing)))})")
    else:
        spac = sorted(set(data.series_values), reverse=True) or [0.5, 0.4, 0.3, 0.25, 0.2, 0.15, 0.12]
        if min(spac) <= 0.02 or max(spac) > 2:
            raise HTTPException(422, "espaçamentos k entre 0,02 e 2 Å⁻¹")
        seen = []
        for sp in spac:
            mesh = kgrid(s.cell, sp)
            if mesh in seen:
                continue
            seen.append(mesh)
            tag = "k" + "x".join(map(str, mesh))
            o = replace(opts, k_spacing=sp, prefix=f"{opts.prefix}_{tag}")
            if vasp:
                files.update({f"{tag}/INCAR": dft.incar(s, o), f"{tag}/POSCAR": dft.poscar(s), f"{tag}/KPOINTS": dft.kpoints(s, o, kp)})
            else:
                files[f"{opts.prefix}.{tag}.in"] = dft.qe_input(s, o, kp)
        notes.append("série de malhas k: " + ", ".join("×".join(map(str, m)) for m in seen) + " (espaçamentos que dão a mesma malha foram juntados)")
    if vasp:
        notes.append(dft.potcar_hint(s).strip() + "\n(coloque o mesmo POTCAR em cada pasta)")
        run = "for d in */; do (cd \"$d\" && mpirun -np 4 vasp_std > vasp.out); done"
    else:
        run = f"for f in {opts.prefix}.*.in; do mpirun -np 4 pw.x -in \"$f\" > \"${{f%.in}}.out\"; done"
    notes.append("depois envie todas as saídas (" + ("os OUTCAR de cada pasta" if vasp else "os .out") +
                 ") de uma vez em Ferramentas → Convergência: o app diz qual valor usar")
    return files, run, notes


def _slurm(data, run: str, name: str) -> str:
    sl = data.slurm
    lines = ["#!/bin/bash", f"#SBATCH --job-name={name}"]
    if sl.partition:
        lines.append(f"#SBATCH --partition={sl.partition}")
    if sl.account:
        lines.append(f"#SBATCH --account={sl.account}")
    lines += [f"#SBATCH --nodes={sl.nodes}", f"#SBATCH --ntasks-per-node={sl.ntasks_per_node}", "#SBATCH --cpus-per-task=1",
              f"#SBATCH --time={sl.time}", "#SBATCH --output=%x-%j.log", ""]
    for m in sl.modules.splitlines():
        m = m.strip()
        if m:
            lines.append(m if m.split()[0] in ("module", "source", "export", "ml", ".", "conda", "spack") else f"module load {m}")
    lines += ["export OMP_NUM_THREADS=1", 'cd "$SLURM_SUBMIT_DIR"', ""]
    prog = "pw.x" if data.code == "qe" else ("vasp_ncl" if data.soc else "vasp_std")
    body = run.replace("mpirun -np 4 ", "srun ")
    if sl.binary:
        body = re.sub(rf"(?<![\w/]){re.escape(prog)}\b", sl.binary, body)
    lines += body.splitlines()
    return "\n".join(lines) + "\n"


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


# ---------------------------------------------------------------- Monte Carlo with external programs

class RaspaIn(StructureIn):
    gas: Literal[tuple(montecarlo.GASES)] = "methane"  # type: ignore[valid-type]
    temperature: float = Field(298.0, gt=0, le=2000)
    pressures: list[float] = Field(default_factory=lambda: [0.1, 0.5, 1, 2, 5, 10], min_length=1, max_length=40)  # bar
    quality: Literal["quick", "normal", "precise"] = "normal"


class VampireIn(BaseModel):
    name: str = Field("material", max_length=40)
    crystal: Literal["sc", "bcc", "fcc", "hcp"] = "bcc"
    a: float = Field(2.87, gt=0.5, le=50)  # Å
    size: float = Field(3.0, gt=0.5, le=50)  # nm
    J: float = Field(10.0, ge=-1000, le=1000)  # meV per bond
    moment: float = Field(2.2, gt=0, le=20)  # μB
    Ku: float = Field(0.0, ge=-100, le=100)  # meV per atom
    tmin: float = Field(0, ge=0)
    tmax: float = Field(1500, gt=0, le=20000)
    tstep: float = Field(50, gt=0)
    equilibration: int = Field(2000, ge=10, le=10_000_000)
    loops: int = Field(5000, ge=10, le=10_000_000)


def _raspa(data: RaspaIn):
    try:
        plan = montecarlo.raspa_plan(data.text, data.filename, data.gas, data.temperature, data.pressures, data.quality)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    return plan, montecarlo.raspa_files(plan, data.text)


def _zip(folder: str, files: dict[str, str], readme: str) -> Response:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(f"{folder}/{name}", body)
        z.writestr(f"{folder}/LEIA-ME.txt", readme)
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{folder}.zip"'})


@router.get("/mc/status")
def mc_status():
    """Which programs can run on this server."""
    return {"raspa": not (problem := jobs.raspa_problem()), "raspa_problem": problem, "vampire": jobs.vampire_executable() is not None,
            "gases": {k: v["label"] for k, v in montecarlo.GASES.items()}}


@router.post("/mc/raspa/plan")
def raspa_plan(data: RaspaIn):
    plan, files = _raspa(data)
    return {**plan, "files": {k: v for k, v in files.items() if k != "framework.cif"}}


@router.post("/mc/raspa/zip")
def raspa_zip(data: RaspaIn):
    plan, files = _raspa(data)
    readme = ("Isoterma de adsorção com RASPA3\n\n1. pip install raspalib\n2. python run.py   (ou sbatch job.sh no cluster)\n"
              "3. envie a pasta output (ou um .zip dela) para o Quanta, em Dados e medidas: a isoterma sai pronta.\n\n"
              + "\n".join(plan["notes"]) + "\n")
    return _zip(f"raspa_{data.gas}_{data.temperature:g}K", files, readme)


@router.post("/mc/vampire/zip")
def vampire_zip(data: VampireIn):
    try:
        files = montecarlo.vampire_files(data.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    readme = ("Temperatura de Curie com VAMPIRE (https://vampire.york.ac.uk)\n\n1. rode vampire-serial nesta pasta "
              "(ou sbatch job.sh no cluster)\n2. envie o arquivo output para o Quanta, em Dados e medidas: o gráfico de "
              "m, χ e C × T sai pronto, com a T_c estimada.\n")
    return _zip(f"vampire_{data.name or 'material'}", files, readme)


def _finish(request: Request, user: User, label: str):
    def finish(job: jobs.Job, outs: list[tuple[str, bytes]]) -> list[int]:
        from ..data.api import ingest

        if not outs:
            raise RuntimeError("o cálculo terminou sem gerar resultado")
        with request.app.state.sessionmaker() as db:
            u = db.get(User, user.id)
            ds = ingest(db, u, request.app.state.settings, outs)
            for d in ds:
                if label:
                    d.title = f"{label} — {d.title}"[:300]
            db.commit()
            return [d.id for d in ds]
    return finish


def _jobs_root(request: Request):
    return request.app.state.settings.data_dir / "jobs"


@router.post("/mc/raspa/run", status_code=201)
def raspa_run(data: RaspaIn, request: Request, user: User = Depends(current_user)):
    if problem := jobs.raspa_problem():
        raise HTTPException(503, "falta o OpenCL neste computador, e o RASPA3 precisa dele" if problem == "opencl" else "o RASPA3 (raspalib) não está instalado neste servidor")
    plan, files = _raspa(data)

    def collect(folder):
        return [(p.name, p.read_bytes()) for p in sorted((folder / "output").glob("output_*.json"))]

    def progress(folder):
        return len(list((folder / "output").glob("output_*.json")))

    label = f"{montecarlo.GASES[data.gas]['label']} a {data.temperature:g} K"
    try:
        job = jobs.start(user_id=user.id, kind="raspa", title=label, root=_jobs_root(request), files=files,
                         cmd=[jobs.python(), "run.py"], total=len(plan["pressures"]), collect=collect, progress=progress,
                         finish=_finish(request, user, ""))
    except RuntimeError as e:
        raise HTTPException(429, str(e)) from None
    return job.out()


@router.post("/mc/vampire/run", status_code=201)
def vampire_run(data: VampireIn, request: Request, user: User = Depends(current_user)):
    exe = jobs.vampire_executable()
    if not exe:
        raise HTTPException(503, "o VAMPIRE não está instalado neste servidor (baixe os arquivos e rode no cluster)")
    try:
        files = montecarlo.vampire_files(data.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    n = int((data.tmax - data.tmin) // data.tstep) + 1

    def collect(folder):
        p = folder / "output"
        return [("output", p.read_bytes())] if p.exists() else []

    def progress(folder):
        p = folder / "output"
        if not p.exists():
            return 0
        return sum(1 for ln in p.read_text("latin-1").splitlines() if ln[:1].isdigit())

    try:
        job = jobs.start(user_id=user.id, kind="vampire", title=data.name, root=_jobs_root(request), files=files, cmd=[exe],
                         total=n, collect=collect, progress=progress, finish=_finish(request, user, data.name))
    except RuntimeError as e:
        raise HTTPException(429, str(e)) from None
    return job.out()


@router.get("/jobs")
def list_jobs(user: User = Depends(current_user)):
    mine = [j for j in jobs.JOBS.values() if j.user_id == user.id]
    return [j.out() for j in sorted(mine, key=lambda j: -j.started)[:20]]


def _job(jid: str, user: User) -> jobs.Job:
    j = jobs.JOBS.get(jid)
    if j is None or (j.user_id != user.id and not user.can("admin")):
        raise HTTPException(404, "cálculo não encontrado")
    return j


@router.get("/jobs/{jid}")
def get_job(jid: str, user: User = Depends(current_user)):
    return _job(jid, user).out()


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: str, user: User = Depends(current_user)):
    j = _job(jid, user)
    jobs.cancel(j)
    return j.out()

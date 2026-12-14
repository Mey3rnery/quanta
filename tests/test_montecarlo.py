"""Monte Carlo with external programs: VAMPIRE (real output of a Co run) and RASPA3 (real isotherm of methane in
silicalite, and a short run on this server through raspalib)."""

import sys
import io
import json
import stat
import time
import zipfile
from pathlib import Path

import pytest

from quanta.data.readers import parse_all
from quanta.tools import jobs, montecarlo

DATA = Path(__file__).parent / "data"
MFI = (DATA / "third_party" / "MFI_SI.cif").read_text()


def test_vampire_output_gives_curie_temperature():
    (p,) = parse_all((DATA / "vampire_co" / "output").read_bytes(), "output")
    assert p.reader == "vampire" and p.kind == "montecarlo"
    assert [c.name for c in p.columns] == ["Temperatura", "m", "χx", "χy", "χz", "χ", "C"]
    assert p.meta["tc_chi_K"] == 2700 and 2600 < p.meta["tc_fit_K"] < 2800
    assert 0.3 < p.meta["beta"] < 0.45  # 3D Heisenberg: 0.365


def test_vampire_inputs():
    f = montecarlo.vampire_files({"name": "Fe", "crystal": "bcc", "a": 2.87, "size": 3, "J": 10, "moment": 2.2, "Ku": 0,
                                  "tmin": 0, "tmax": 1500, "tstep": 50, "equilibration": 1000, "loops": 2000})
    assert set(f) == {"input", "Fe.mat", "job.sh"}
    assert "output:column-headers" in f["input"] and "material:file = Fe.mat" in f["input"]
    assert "exchange-matrix[1] = 1.602177e-21 !J" in f["Fe.mat"]  # 10 meV


def test_raspa_plan_zeolite_and_mof():
    plan = montecarlo.raspa_plan(MFI, "MFI_SI.cif", "CO2", 300, [1, 0.1], "quick")
    assert plan["zeolite"] and plan["cells"] == [2, 2, 2] and plan["charges"] == "pseudo" and plan["pressures"] == [0.1, 1]
    ff = json.loads(montecarlo.raspa_files(plan, MFI)["force_field.json"])
    assert {p["name"]: p["parameters"] for p in ff["SelfInteractions"]}["Si"] == [22.0, 2.3]
    mof = "data_x\n_cell_length_a 10\n_cell_length_b 10\n_cell_length_c 30\n_cell_angle_alpha 90\n_cell_angle_beta 90\n" \
          "_cell_angle_gamma 90\nloop_\n_atom_site_label\n_atom_site_fract_x\n_atom_site_fract_y\n_atom_site_fract_z\nCu1 0 0 0\nO1 0.2 0 0\n"
    plan = montecarlo.raspa_plan(mof, "m.cif", "CO2", 300, [1], "quick")
    assert plan["cells"] == [3, 3, 1] and plan["charges"] == "qeq" and "QEq" in plan["notes"][0]
    with pytest.raises(ValueError, match="Lennard-Jones para: U"):
        montecarlo.raspa_plan(mof.replace("Cu1", "U1"), "m.cif", "methane", 300, [1], "quick")


def test_raspa_isotherm_from_zip(app, admin):
    raw = (DATA / "raspa_mfi_methane.zip").read_bytes()
    (d,) = admin.post("/api/data", files=[("files", ("saida.zip", raw))]).json()
    assert d["kind"] == "isotherm" and not d["error"]
    full = admin.get(f"/api/data/{d['id']}").json()
    p, q = full["data"][0], full["data"][1]
    assert p == [0.1, 1.0, 10.0] and 0.55 < q[1] < 0.75  # silicalite, 300 K, 1 bar: ≈ 0.65 mol/kg
    assert 18 < full["data"][5][1] < 22  # isosteric heat ≈ 20 kJ/mol


def _wait(admin, jid):
    for _ in range(600):
        j = admin.get(f"/api/tools/jobs/{jid}").json()
        if j["status"] != "running":
            return j
        time.sleep(0.2)
    raise AssertionError("cálculo não terminou")


def test_raspa_runs_here(app, admin, monkeypatch):
    monkeypatch.setitem(montecarlo.CYCLES, "quick", (60, 30))
    body = {"text": MFI, "filename": "MFI_SI.cif", "gas": "methane", "temperature": 300, "pressures": [1, 10], "quality": "quick"}
    r = admin.post("/api/tools/mc/raspa/run", json=body)
    assert r.status_code == 201, r.text
    j = _wait(admin, r.json()["id"])
    assert j["status"] == "done", j
    d = admin.get(f"/api/data/{j['datasets'][0]}").json()
    assert d["kind"] == "isotherm" and d["data"][0] == [1.0, 10.0] and d["title"].startswith("Isoterma") and "CH₄" in d["title"]
    z = admin.post("/api/tools/mc/raspa/zip", json=body)
    assert {n.split("/", 1)[1] for n in zipfile.ZipFile(io.BytesIO(z.content)).namelist()} >= {"run.py", "framework.cif", "methane.json"}


@pytest.mark.skipif(sys.platform == "win32", reason="o programa de mentira é um script de Linux")
def test_vampire_runs_here_with_installed_program(app, admin, monkeypatch, tmp_path):
    fake = tmp_path / "vampire-serial"
    fake.write_text(f"#!/bin/sh\ncp {DATA / 'vampire_co' / 'output'} output\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("QUANTA_VAMPIRE", str(fake))
    assert admin.get("/api/tools/mc/status").json()["vampire"]
    r = admin.post("/api/tools/mc/vampire/run", json={"name": "Co", "crystal": "fcc", "a": 3.54, "tmax": 3200, "tstep": 100})
    j = _wait(admin, r.json()["id"])
    assert j["status"] == "done" and j["done"] == j["total"] == 33
    assert admin.get(f"/api/data/{j['datasets'][0]}").json()["meta"]["tc_chi_K"] == 2700


def test_no_vampire_means_503(app, admin, monkeypatch):
    monkeypatch.setattr(jobs, "vampire_executable", lambda: None)
    assert admin.post("/api/tools/mc/vampire/run", json={}).status_code == 503


def test_raspa_says_when_opencl_is_missing(admin, monkeypatch):
    class NoOpenCL:
        def find_spec(self, name, path=None, target=None):
            if name == "raspalib":
                raise ImportError("libOpenCL.so.1: cannot open shared object file: No such file or directory")

    monkeypatch.delitem(sys.modules, "raspalib", raising=False)
    monkeypatch.setattr(sys, "meta_path", [NoOpenCL(), *sys.meta_path])
    status = admin.get("/api/tools/mc/status").json()
    assert status["raspa"] is False and status["raspa_problem"] == "opencl"
    r = admin.post("/api/tools/mc/raspa/run", json={"text": MFI, "filename": "MFI_SI.cif", "gas": "methane", "temperature": 300, "pressures": [1]})
    assert r.status_code == 503 and "OpenCL" in r.json()["detail"]

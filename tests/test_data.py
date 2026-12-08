import io
import math

import pytest
from conftest import login_as

from quanta.data import analysis
from quanta.data.readers import parse

TT = [20 + 0.02 * i for i in range(2501)]  # 20–70° 2θ


def gauss(x, x0, fwhm, a):
    s = fwhm / (2 * math.sqrt(2 * math.log(2)))
    return a * math.exp(-((x - x0) ** 2) / (2 * s * s))


XRD_Y = [50 + gauss(x, 35.45, 0.30, 1000) + gauss(x, 43.10, 0.35, 300) + gauss(x, 62.6, 0.4, 450) for x in TT]

XRDML = f"""<?xml version="1.0" encoding="UTF-8"?>
<xrdMeasurements xmlns="http://www.xrdml.com/XRDMeasurement/2.1">
 <sample type="To be analyzed"><id>Fe3O4 #12</id></sample>
 <xrdMeasurement measurementType="Scan">
  <usedWavelength intended="K-Alpha 1"><kAlpha1 unit="Angstrom">1.5405980</kAlpha1></usedWavelength>
  <incidentBeamPath><xRayTube anodeMaterial="Cu"/></incidentBeamPath>
  <scan scanAxis="Gonio">
   <dataPoints>
    <positions axis="2Theta" unit="deg"><startPosition>20.00</startPosition><endPosition>70.00</endPosition></positions>
    <positions axis="Omega" unit="deg"><startPosition>10.00</startPosition><endPosition>35.00</endPosition></positions>
    <commonCountingTime unit="seconds">0.5</commonCountingTime>
    <counts unit="counts">{" ".join(f"{y:.1f}" for y in XRD_Y)}</counts>
   </dataPoints>
  </scan>
 </xrdMeasurement>
</xrdMeasurements>"""


def test_xrdml_peaks_and_scherrer():
    p = parse(XRDML.encode(), "amostra.xrdml")
    assert p.reader == "xrdml" and p.kind == "xrd" and p.meta["sample"] == "Fe3O4 #12" and p.meta["anode"] == "Cu"
    xs, ys = p.columns[0].values, p.columns[1].values
    assert len(xs) == 2501 and abs(xs[-1] - 70) < 1e-9
    peaks = analysis.find_peaks(xs, ys)
    assert [round(pk["x"], 1) for pk in peaks] == [35.4, 43.1, 62.6]
    # a noisy twin maximum on a peak is merged into one
    noisy = [y + (8 if i % 2 else -8) for i, y in enumerate(ys)]
    assert [round(pk["x"]) for pk in analysis.find_peaks(xs, noisy)] == [35, 43, 63]
    main = max(peaks, key=lambda pk: pk["y"])
    assert abs(main["fwhm"] - 0.30) < 0.02
    # D = 0.9·1.5406 Å / (β cos θ) ≈ 27.8 nm for 0.30° at 35.45°
    assert 26 < analysis.scherrer_nm(main["x"], main["fwhm"]) < 30


def test_rigaku_ras_and_xy():
    ras = "*RAS_DATA_START\n*FILE_SAMPLE \"LaB6\"\n*HW_XG_TARGET_NAME \"Cu\"\n*RAS_INT_START\n" + \
          "".join(f"{x:.2f} {y:.1f} 1.0\n" for x, y in zip(TT[:50], XRD_Y[:50])) + "*RAS_INT_END\n*RAS_DATA_END\n"
    p = parse(ras.encode(), "lab6.ras")
    assert p.reader == "rigaku_ras" and p.meta["file_sample"] == "LaB6" and len(p.columns[0].values) == 50
    xy = "# Bruker D8, Cu\n" + "".join(f"{x:.3f}\t{y:.2f}\t{math.sqrt(y):.2f}\n" for x, y in zip(TT[:30], XRD_Y[:30]))
    p = parse(xy.encode(), "filme.xye")
    assert p.kind == "xrd" and [c.name for c in p.columns] == ["2θ", "Intensidade", "σ"] and p.y == [1]


def test_quantum_design_mpms_mt_and_mh():
    head = "[Header]\nTITLE,Fe3O4 film\nBYAPP,MPMS3, 1.0\n[Data]\nTime Stamp (sec),Temperature (K),Magnetic Field (Oe),DC Moment Free Ctr (emu),DC Moment Err Free Ctr (emu)\n"
    mt = head + "".join(f"{i},{300 - 5 * i},1000,{1e-4 * (1 + i / 50):.6e},1e-7\n" for i in range(50))
    p = parse(mt.encode(), "MT_ZFC.dat")
    assert (p.reader, p.kind) == ("quantum_design", "magnetometry")
    assert (p.columns[p.x].name, p.columns[p.x].unit) == ("Temperature", "K") and p.columns[p.y[0]].unit == "emu"
    mh = head + "".join(f"{i},300,{-50000 + 2000 * i},{1e-4 * math.tanh((-50000 + 2000 * i) / 5000):.6e},1e-7\n" for i in range(51))
    p = parse(mh.encode(), "MH_300K.dat")
    assert p.columns[p.x].name == "Magnetic Field"


def test_jcamp_affn_and_dif():
    affn = "##TITLE= Poliestireno\n##JCAMP-DX= 4.24\n##DATA TYPE= INFRARED SPECTRUM\n##XUNITS= 1/CM\n##YUNITS= TRANSMITTANCE\n" \
           "##XFACTOR= 1\n##YFACTOR= 0.01\n##FIRSTX= 4000\n##LASTX= 3994\n##DELTAX= -2\n##NPOINTS= 4\n##XYDATA= (X++(Y..Y))\n" \
           "4000 95 94 90 88\n##END=\n"
    p = parse(affn.encode(), "ps.jdx")
    assert p.columns[0].values == [4000, 3998, 3996, 3994] and p.columns[1].values == pytest.approx([0.95, 0.94, 0.90, 0.88])
    assert p.columns[0].unit == "cm⁻¹" and p.meta["datatype"] == "INFRARED SPECTRUM"
    dif = "##TITLE= t\n##JCAMP-DX= 5.01\n##XUNITS= 1/CM\n##YUNITS= ABSORBANCE\n##XFACTOR= 1\n##YFACTOR= 1\n##FIRSTX= 1\n" \
          "##LASTX= 7\n##DELTAX= 1\n##NPOINTS= 7\n##XYDATA= (X++(Y..Y))\n1 A0J0J0n%T\n6 B5j\n##END=\n"
    p = parse(dif.encode(), "d.dx")
    assert p.columns[0].values == [1, 2, 3, 4, 5, 6, 7] and p.columns[1].values == [10, 20, 30, 25, 25, 25, 24]


QE_OUT = """
     Program PWSCF v.7.3 starts on  7Dec2026 at 10: 0: 0
     number of atoms/cell      =            2
     kinetic-energy cutoff     =      45.0000  Ry
     number of k points=    10
     total energy              =     -15.80000000 Ry
     estimated scf accuracy    <       0.06000000 Ry
     total energy              =     -15.84000000 Ry
     estimated scf accuracy    <       0.00200000 Ry
     total energy              =     -15.84100000 Ry
     estimated scf accuracy    <       0.00000300 Ry
     the Fermi energy is     6.4321 ev
!    total energy              =     -15.84110000 Ry
     convergence has been achieved in   3 iterations
     JOB DONE.
"""


def test_qe_and_vasp():
    p = parse(QE_OUT.encode(), "si.scf.out")
    assert p.reader == "qe_pw_out" and p.columns[1].values == [-15.8, -15.84, -15.841]
    assert p.meta["fermi_eV"] == "6.4321" and p.meta["final_energy_Ry"] == "-15.84110000" and p.meta["job_done"] is True
    assert abs(float(p.meta["final_energy_eV"]) - (-15.8411 * 13.605693122994)) < 1e-4
    osz = "       N       E                     dE             d eps       ncg     rms          rms(c)\n" \
          "DAV:   1    -0.1E+02   -0.1E+02   -0.4E+03  1000   0.2E+02\n" \
          "   1 F= -.10820000E+02 E0= -.10810000E+02  d E =-.108E+02  mag=     2.1000\n" \
          "   2 F= -.10830000E+02 E0= -.10820000E+02  d E =-.100E-01  mag=     2.0500\n"
    p = parse(osz.encode(), "OSZICAR")
    assert p.reader == "vasp_oszicar" and p.columns[2].values == [-10.81, -10.82] and p.columns[3].name == "Magnetização"


def test_csv_with_units_comma_decimals_and_xlsx():
    text = "# amostra: filme 12\n# campo: 1 kOe\nT (K);R [Ohm];I (A)\n" + "".join(f"{t};{100 + t / 10:.2f};1e-6\n".replace(".", ",", 1) for t in range(2, 300, 3))
    p = parse(text.encode("latin-1"), "RxT.csv")
    assert [(c.name, c.unit) for c in p.columns] == [("T", "K"), ("R", "Ohm"), ("I", "A")]
    assert p.meta["amostra"] == "filme 12" and p.columns[0].values[:2] == [2.0, 5.0]
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Tempo (s)", "Pressão (mbar)"])
    for i in range(20):
        ws.append([i, 1e-6 * (1 + i)])
    buf = io.BytesIO()
    wb.save(buf)
    p = parse(buf.getvalue(), "vacuo.xlsx")
    assert p.reader == "xlsx" and p.columns[1].unit == "mbar" and len(p.columns[1].values) == 20
    with pytest.raises(ValueError):
        parse(b"\x00\x01\x02binary", "foto.bin")


def test_linear_fit_errors():
    xs = [1, 2, 3, 4, 5, 6]
    ys = [2.1, 3.9, 6.2, 7.8, 10.1, 12.0]
    r = analysis.linear_fit(xs, ys)
    assert abs(r["slope"] - 1.991429) < 1e-5 and r["r2"] > 0.99 and 0 < r["slope_err"] < 0.1


def test_upload_share_plot_and_fit(app, admin):
    joao, outro = login_as(app, admin, "joao", "member"), login_as(app, admin, "outro", "member")
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    lab = admin.post("/api/labs", json={"name": "Materiais", "code": "LMM"}).json()
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids["joao"], "role": "member"})
    # Curie-Weiss paramagnet: χ = C/(T − θ) with C = 0.5, θ = −20 K
    chi = "T (K),chi (emu/mol Oe)\n" + "".join(f"{t},{0.5 / (t + 20):.8e}\n" for t in range(10, 301, 5))
    out = joao.post("/api/data", params={"lab_id": lab["id"]},
                    files=[("files", ("chi_T.csv", io.BytesIO(chi.encode()), "text/csv")),
                           ("files", ("foto.png", io.BytesIO(b"\x89PNG\r\n\x1a\nxxxx"), "image/png"))]).json()
    assert out[0]["reader"] == "text" and out[0]["columns"][1]["unit"] == "emu/mol Oe"
    assert out[1]["error"] == "formato não reconhecido" and out[1]["columns"] == []
    did = out[0]["id"]
    assert outro.get(f"/api/data/{did}").status_code == 404
    assert outro.post("/api/data", params={"lab_id": lab["id"]}, files=[("files", ("a.csv", io.BytesIO(chi.encode()), "text/csv"))]).status_code == 403
    d = admin.get(f"/api/data/{did}").json()
    assert len(d["data"][0]) == 59
    r = joao.post(f"/api/data/{did}/fit", json={"x": 0, "y": 1, "xmin": 50, "transform_y": "inverse"}).json()
    assert abs(r["curie_constant"] - 0.5) < 1e-4 and abs(r["theta"] - (-20)) < 0.05
    joao.patch(f"/api/data/{did}", json={"plot": {"x": 0, "y": [1], "log_y": True}, "title": "χ(T) filme 12", "tags": ["SQUID"]})
    assert joao.get("/api/data", params={"q": "filme"}).json()[0]["plot"]["log_y"] is True
    csv_out = joao.get(f"/api/data/{did}/export.csv").text
    assert csv_out.splitlines()[0] == "T (K),chi (emu/mol Oe)"
    assert joao.get(f"/api/data/{did}/file").content == chi.encode()
    assert outro.delete(f"/api/data/{did}").status_code == 404
    assert joao.delete(f"/api/data/{did}").status_code == 204

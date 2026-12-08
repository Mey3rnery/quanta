"""Specialised libraries (data/bridge.py): real files where a licensed sample exists, files written by the libraries
themselves otherwise (Nanonis, Gwyddion, EDF, NeXus, PNG)."""

import io
import struct
from pathlib import Path

import numpy as np

from quanta.data.images import frame, open_image
from quanta.data.readers import parse_all

TP = Path(__file__).parent / "data" / "third_party"


def test_raman_map_gives_spectra_intensity_map_and_photo():
    ps = parse_all((TP / "renishaw_test_map.wdf").read_bytes(), "map.wdf")
    spec, total, photo = ps
    assert spec.kind == "spectrum" and spec.meta["spectra"] == 9 and spec.columns[1].name == "Média"
    assert spec.columns[-1].name == "Deslocamento Raman" and spec.columns[-1].unit == "cm⁻¹"  # laser 325 nm in the file
    assert total.kind == "image" and total.meta["title"] == "Mapa de intensidade total" and total.meta["pixel_unit"] == "µm"
    assert photo.kind == "image" and photo.meta.get("colour")
    img = open_image((TP / "renishaw_test_map.wdf").read_bytes(), "map.wdf", n=photo.meta["image_source"])
    assert img.rgb and frame(img, 0).shape == (img.height, img.width, 3)


def test_velox_emd_stack():
    (p,) = parse_all((TP / "fei_example_tem_stack.emd").read_bytes(), "stack.emd")
    assert p.kind == "image" and p.meta["frames"] == 2 and p.meta["pixel_unit"] == "pm"


def test_biologic_cyclic_voltammetry():
    (p,) = parse_all((TP / "CV_C01.mpr").read_bytes(), "CV_C01.mpr")
    names = [c.name for c in p.columns]
    assert p.kind == "electrochem" and "flags" not in names
    assert names[p.x] == "Ewe" and names[p.y[0]] == "I" and p.columns[p.y[0]].unit == "mA"  # a CV: I against E


def _sxm(nx=4, ny=3):
    header = (":NANONIS_VERSION:\n2\n:SCANIT_TYPE:\n              FLOAT            MSBFIRST\n:REC_DATE:\n 08.12.2026\n"
              f":REC_TIME:\n12:00:00\n:SCAN_PIXELS:\n       {nx}       {ny}\n:SCAN_RANGE:\n           1.000000E-8           7.500000E-9\n"
              ":SCAN_OFFSET:\n         0.000000E+0         0.000000E+0\n:SCAN_ANGLE:\n            0.000E+0\n:SCAN_TIME:\n             1.000E+0             1.000E+0\n:SCAN_DIR:\ndown\n:BIAS:\n1.000E-1\n:DATA_INFO:\n\tChannel\tName\tUnit\tDirection\tCalibration\tOffset\n"
              "\t14\tZ\tm\tboth\t1.000E+0\t0.000E+0\n\n:SCANIT_END:\n\n\n")
    data = np.arange(2 * nx * ny, dtype=">f4") * 1e-10
    return header.encode() + b"\x1a\x04" + data.tobytes()


def test_nanonis_sxm():
    ps = parse_all(_sxm(), "topo.sxm")
    assert [p.meta["title"] for p in ps] == ["Z (ida)", "Z (volta)"]
    assert ps[0].meta["width"] == 4 and ps[0].meta["height"] == 3 and ps[0].meta["pixel_unit"] == "nm"
    assert abs(ps[0].meta["pixel_size"] - 2.5) < 1e-9  # 10 nm / 4 px


def test_gwyddion(tmp_path):
    from gwyfile.objects import GwyContainer, GwyDataField, GwySIUnit

    c = GwyContainer()
    c["/0/data"] = GwyDataField(np.arange(20.0).reshape(4, 5) * 1e-9, xreal=5e-6, yreal=4e-6, si_unit_xy=GwySIUnit(unitstr="m"))
    c["/0/data/title"] = "Altura"
    c.tofile(str(tmp_path / "a.gwy"))
    (p,) = parse_all((tmp_path / "a.gwy").read_bytes(), "a.gwy")
    assert p.meta["title"] == "Altura" and p.meta["pixel_unit"] == "µm" and abs(p.meta["pixel_size"] - 1.0) < 1e-9


def test_xray_detector_edf(tmp_path):
    import fabio

    fabio.edfimage.EdfImage(data=np.arange(64, dtype=np.uint16).reshape(8, 8)).write(str(tmp_path / "f.edf"))
    (p,) = parse_all((tmp_path / "f.edf").read_bytes(), "f.edf")
    assert p.kind == "image" and p.meta["width"] == 8 and p.meta["max"] == 63


def test_nexus_nxdata():
    import h5py

    buf = io.BytesIO()
    with h5py.File(buf, "w") as f:
        e = f.create_group("entry")
        e.attrs["NX_class"] = "NXentry"
        d = e.create_group("data")
        d.attrs.update({"NX_class": "NXdata", "signal": "counts", "axes": "two_theta"})
        d.create_dataset("two_theta", data=np.linspace(10, 80, 50)).attrs["units"] = "deg"
        d.create_dataset("counts", data=np.sin(np.linspace(0, 6, 50)) + 2)
    (p,) = parse_all(buf.getvalue(), "scan.nxs")
    assert p.reader == "nexus" and p.columns[0].name == "two_theta" and p.columns[0].unit == "deg" and len(p.columns[1].values) == 50


def test_colour_photo_png(app, admin):
    from PIL import Image as Pil

    buf = io.BytesIO()
    a = np.zeros((10, 20, 3), np.uint8)
    a[..., 0] = 200  # red
    Pil.fromarray(a).save(buf, format="PNG")
    out = admin.post("/api/data", files=[("files", ("foto.png", buf.getvalue()))]).json()
    assert out[0]["kind"] == "image" and not out[0]["error"]
    r = admin.get(f"/api/data/{out[0]['id']}/image")
    assert r.headers["x-channels"] == "3" and r.content[:3] == bytes([200, 0, 0]) and len(r.content) == 10 * 20 * 3


def test_library_refuses_then_own_reader():
    """A TIFF the library can't open (truncated header tags) still goes through our own reader."""
    w, h = 3, 2
    body = struct.pack("<6H", *range(6))
    tags = [(256, 3, 1, w), (257, 3, 1, h), (258, 3, 1, 16), (259, 3, 1, 1), (273, 4, 1, 8), (279, 4, 1, len(body))]
    ifd = struct.pack("<H", len(tags)) + b"".join(struct.pack("<HHII", *t) for t in tags) + b"\0\0\0\0"
    raw = b"II*\0" + struct.pack("<I", 8 + len(body)) + body + ifd
    (p,) = parse_all(raw, "x.tif")
    assert p.kind == "image" and p.meta["width"] == 3


def test_nanonis_dat_spectroscopy():
    raw = (b"Experiment\tbias spectroscopy\nDate\t08.12.2026 12:00:00\n\n[DATA]\n"
           b"Bias calc (V)\tCurrent (A)\tLIX 1 omega (A)\n-1.0\t-2e-10\t1e-12\n0.0\t0.0\t2e-12\n1.0\t3e-10\t1.5e-12\n")
    (p,) = parse_all(raw, "spec.dat")
    assert p.reader == "nanonis" and p.columns[0].name == "Bias calc" and p.columns[0].unit == "V"
    assert p.columns[1].values == [-2e-10, 0.0, 3e-10]

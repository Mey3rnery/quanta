"""Instrument formats, tested with real files from open projects (tests/data/third_party/README.md)."""

import struct
from pathlib import Path

from quanta.data.readers import parse, parse_all

TP = Path(__file__).parent / "data" / "third_party"


def _peak(xs, ys, lo, hi):
    pts = [(y, x) for x, y in zip(xs, ys) if lo <= x <= hi and y is not None]
    return max(pts)[1]


def test_bruker_raw_matches_bruker_uxd_export():
    raw = parse((TP / "BT86.raw").read_bytes(), "BT86.raw")
    uxd = parse((TP / "BT86_.UXD").read_bytes(), "BT86_.UXD")
    assert raw.reader == "bruker_raw" and raw.kind == "xrd" and uxd.reader == "bruker_uxd"
    assert raw.meta["anode"] == "Cu" and raw.meta["wavelength_A"] == 1.5406 and raw.meta["sample"] == "BT86"
    assert len(raw.columns[0].values) == len(uxd.columns[0].values) == 2374
    assert raw.columns[1].values == uxd.columns[1].values  # same counts as the UXD written by DIFFRAC
    assert max(abs(a - b) for a, b in zip(raw.columns[0].values, uxd.columns[0].values)) < 0.006  # UXD keeps 3 decimals
    multi = parse((TP / "format1.raw").read_bytes(), "format1.raw")
    assert [c.name for c in multi.columns] == ["2θ", "Faixa 1", "Faixa 2", "Faixa 3"]


def test_bruker_raw_other_versions_explain():
    out = None
    try:
        parse(b"RAW4.00" + b"\0" * 2000, "x.raw")
    except ValueError as e:
        out = str(e)
    assert out and "versão" in out and ".uxd" in out


def test_vamas_xps_regions_in_binding_energy():
    """Kratos Axis file: Au 4f7/2 at 84.0 eV, C 1s at 284.9 eV, O 1s ~531.6 eV (BE = hν − KE)."""
    ps = parse_all((TP / "mjr9_59c.vms").read_bytes(), "mjr9_59c.vms")
    regions = {p.meta["region"]: p for p in ps}
    assert {"Au 4f", "C 1s", "O 1s", "N 1s", "S 2p"} <= set(regions)
    for region, (lo, hi, ref) in {"Au 4f": (82, 86, 84.0), "C 1s": (282, 288, 284.9), "O 1s": (529, 535, 531.6)}.items():
        p = regions[region]
        assert p.columns[0].name == "Energia de ligação" and p.columns[p.y[0]].unit == "contagens/s"
        assert abs(_peak(p.columns[0].values, p.columns[p.y[0]].values, lo, hi) - ref) < 0.5, region


def test_specs_xy_regions_and_xas():
    ps = parse_all((TP / "specsxy_example.xy").read_bytes(), "specsxy_example.xy")
    by = {p.meta["region"]: p for p in ps}
    si = by["Si2p"]
    assert abs(_peak(si.columns[0].values, si.columns[si.y[0]].values, 95, 105) - 99.4) < 0.3  # elemental Si 2p
    xas = next(p for name, p in by.items() if "XAS" in name)
    assert xas.columns[0].name == "Energia do fóton"


def test_upload_vamas_gives_one_dataset_per_region(app, admin):
    out = admin.post("/api/data", files=[("files", ("au.vms", (TP / "mjr9_59c.vms").read_bytes()))]).json()
    assert len(out) >= 7 and all(o["kind"] == "spectrum" and not o["error"] for o in out)
    assert any(o["title"] == "au — C 1s" for o in out)


def test_spc_files():
    ir = parse((TP / "Ft-ir.spc").read_bytes(), "Ft-ir.spc")
    assert ir.columns[0].name == "Número de onda" and ir.columns[1].name == "Transmitância"
    assert ir.columns[0].values[0] == 4000 and abs(ir.columns[0].values[-1] - 450) < 1e-6 and max(ir.columns[1].values) <= 100.01
    assert ir.meta["MODEL"] == "PE Spectrum 2000"  # instrument log block
    raman = parse((TP / "RAMAN.SPC").read_bytes(), "RAMAN.SPC")
    assert raman.columns[0].name == "Deslocamento Raman"
    nir = parse((TP / "nir.spc").read_bytes(), "nir.spc")
    assert len(nir.columns) == 21 and nir.columns[1].name == "Kubelka-Munk 1"
    ms = parse_all((TP / "m_xyxy.spc").read_bytes(), "m_xyxy.spc")
    assert len(ms) == 10 and ms[0].columns[0].name == "m/z" and "512" in ms[0].notes[0]


def test_renishaw_wdf():
    one = parse((TP / "renishaw_test_spectrum.wdf").read_bytes(), "s.wdf")
    assert one.reader == "wdf" and one.meta["laser_nm"] == 325.0 and len(one.columns) == 2
    line = parse((TP / "renishaw_test_linescan.wdf").read_bytes(), "l.wdf")
    assert line.meta["spectra"] == 5 and line.columns[1].name == "Média" and len(line.columns) == 7


def _opus_params(items):
    out = b""
    for name, typ, val in items:
        if typ == 0:
            v = struct.pack("<i", val)
        elif typ == 1:
            v = struct.pack("<d", val)
        else:
            v = val.encode() + b"\0"
            v += b"\0" * (-len(v) % 4)
        out += name.encode() + b"\0" + struct.pack("<HH", typ, len(v) // 2) + v
    return out + b"END\0" + b"\0" * 8


def test_bruker_opus_absorbance():
    n = 50
    ys = [0.1 + 0.01 * i for i in range(n)]
    data = struct.pack(f"<{n}f", *ys)
    status = _opus_params([("NPT", 0, n), ("FXV", 1, 4000.0), ("LXV", 1, 400.0), ("CSF", 1, 1.0), ("DXU", 3, "WN")])
    params = _opus_params([("INS", 2, "VERTEX 70"), ("RES", 1, 4.0), ("NSS", 0, 64)])
    blocks = [((15, 16, 0, 0), data), ((31, 16, 0, 0), status), ((32, 0, 0, 0), params)]
    head = bytearray(504)
    head[:4] = b"\x0a\x0a\xfe\xfe"
    off = 504
    body = b""
    for i, (t, blob) in enumerate(blocks):
        struct.pack_into("<4BII", head, 24 + 12 * i, *t, len(blob) // 4, off + len(body))
        body += blob
    p = parse(bytes(head) + body, "sample.0")
    assert p.reader == "opus" and p.columns[1].name == "Absorbância" and abs(p.columns[1].values[-1] - ys[-1]) < 1e-6
    assert p.columns[0].values[0] == 4000 and p.columns[0].values[-1] == 400 and p.meta["instrument"] == "VERTEX 70"
    assert p.meta["scans"] == 64


def test_fits_table_and_image_message():
    t = parse((TP / "table.fits").read_bytes(), "table.fits")
    assert t.reader == "fits" and t.columns[0].name == "V_mag" and t.columns[0].values == [11.1, 12.3, 15.2]
    msg = None
    try:
        parse((TP / "test0.fits").read_bytes(), "test0.fits")
    except ValueError as e:
        msg = str(e)
    assert msg and "imagem" in msg


def test_fits_1d_spectrum():
    n = 100
    cards = ["SIMPLE  =                    T", "BITPIX  =                  -32", "NAXIS   =                    1",
             f"NAXIS1  = {n:20d}", "CRVAL1  =               4000.0", "CDELT1  =                  2.0", "CRPIX1  =                  1.0",
             "CTYPE1  = 'WAVE    '", "CUNIT1  = 'Angstrom'", "BUNIT   = 'erg/s/cm2/A'", "OBJECT  = 'Vega    '", "END"]
    head = "".join(c.ljust(80) for c in cards).encode()
    head += b" " * (-len(head) % 2880)
    data = struct.pack(f">{n}f", *[float(i) for i in range(n)])
    data += b"\0" * (-len(data) % 2880)
    p = parse(head + data, "vega.fits")
    assert p.kind == "spectrum" and p.columns[0].name == "Comprimento de onda" and p.columns[0].values[:2] == [4000.0, 4002.0]
    assert p.meta["object"] == "Vega" and p.columns[1].values[5] == 5.0

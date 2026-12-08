"""Images: real microscopy files (tests/data/third_party) and TIFF compressions built here."""

import struct
import zlib
from pathlib import Path

import numpy as np
import pytest

from quanta.data.images import frame, open_image, parsed
from quanta.data.readers import parse

TP = Path(__file__).parent / "data" / "third_party"


def _img(name, own=False):
    return open_image((TP / name).read_bytes(), name, own=own)


OWN = pytest.mark.parametrize("own", [False, True], ids=["biblioteca", "leitor-proprio"])


@OWN
def test_dm3_and_its_tiff_export_agree(own):
    """The same TEM image saved by DigitalMicrograph as .dm3 and as .tif: same pixels and pixel size (0.16867 µm)."""
    dm, tif = _img("test_dm_image_um_unit.dm3", own), _img("test_loading_image_saved_with_DM.tif", own)
    assert (dm.width, dm.height) == (tif.width, tif.height) == (68, 68)
    assert np.array_equal(frame(dm, 0), frame(tif, 0))
    assert dm.unit == tif.unit == "µm" and abs(dm.pixel_size - 0.16867) < 1e-4 and abs(tif.pixel_size - 0.16867) < 1e-4
    p = parsed(dm)
    assert p.kind == "image" and p.meta["microscope"] == "FEI Tecnai" and p.meta["voltage_V"] == 200000


@OWN
def test_dm4_and_stack(own):
    small = _img("test-1.dm4", own)
    assert (small.width, small.height) == (2, 2) and sorted(frame(small, 0).ravel()) == [1, 2, 3, 4]
    stack = _img("test_stackbuilder_imagestack.dm3", own)
    p = parsed(stack)
    assert stack.frames == 3 and p.meta["pixel_unit"] == "nm" and abs(p.meta["pixel_size"] - 59.98) < 0.01


@OWN
def test_imagej_stack_and_fei_sem(own):
    ij = _img("test_loading_image_saved_with_imageJ_stack.tif", own)
    assert ij.frames == 2 and ij.unit == "µm" and abs(ij.pixel_size - 0.16867) < 1e-4 and ij.frame_step == 2.5
    assert frame(ij, 1).shape == (68, 68)
    fei = _img("FEI-Helios-Ebeam-8bits.tif", own)
    # 512 px × 3.3724 µm = 1.73 mm, the horizontal field width printed on the microscope's data bar (cut off here)
    assert fei.width == 512 and fei.height == 442 and fei.unit == "m" and abs(fei.pixel_size * 512 - 1.7267e-3) < 1e-6
    p = parsed(fei)
    assert p.meta["pixel_unit"] == "µm" and any("barra de dados" in n for n in p.notes)
    assert any(str(v).startswith("Helios") for v in p.meta.values())


def _lzw_encode(data: bytes) -> bytes:
    table = {bytes([i]): i for i in range(256)}
    nxt, width, out, bits, nbits = 258, 9, bytearray(), 0, 0

    def emit(code):
        nonlocal bits, nbits
        bits = (bits << width) | code
        nbits += width
        while nbits >= 8:
            nbits -= 8
            out.append((bits >> nbits) & 255)

    emit(256)
    w = b""
    for c in data:
        wc = w + bytes([c])
        if wc in table:
            w = wc
            continue
        emit(table[w])
        table[wc] = nxt
        nxt += 1
        if nxt >= 4094:  # table full: clear (as libtiff does)
            emit(256)
            table = {bytes([i]): i for i in range(256)}
            nxt, width = 258, 9
        if nxt >= (1 << width) and width < 12:  # libtiff: encoder switches one code after the decoder
            width += 1
        w = bytes([c])
    emit(table[w])
    emit(257)
    if nbits:
        out.append((bits << (8 - nbits)) & 255)
    return bytes(out)


def _tiff(w, h, pixels16, comp):
    raw = struct.pack(f"<{w * h}H", *pixels16)
    body = {1: raw, 5: _lzw_encode(raw), 8: zlib.compress(raw)}[comp]
    tags = [(256, 3, 1, w), (257, 3, 1, h), (258, 3, 1, 16), (259, 3, 1, comp), (262, 3, 1, 1), (273, 4, 1, 8),
            (277, 3, 1, 1), (278, 3, 1, h), (279, 4, 1, len(body))]
    ifd_off = 8 + len(body)
    ifd = struct.pack("<H", len(tags)) + b"".join(struct.pack("<HHII", t, ty, c, v) for t, ty, c, v in tags) + b"\0\0\0\0"
    return b"II*\0" + struct.pack("<I", ifd_off) + body + ifd


def test_tiff_compressions_and_upload(app, admin):
    w, h = 40, 30
    px = [(x * 37 + y * 101) % 65536 for y in range(h) for x in range(w)]
    w2, h2 = 300, 200  # long enough for LZW to pass 9→10→11→12 bits
    big = [((x * x + 7 * y) // 3) % 4096 for y in range(h2) for x in range(w2)]
    assert frame(open_image(_tiff(w2, h2, big, 5), 'b.tif', own=True), 0).ravel().tolist() == big
    for comp in (1, 5, 8):
        for own in (False, True):
            im = open_image(_tiff(w, h, px, comp), "a.tif", own=own)
            assert frame(im, 0).ravel().tolist() == px, (comp, own)
    out = admin.post("/api/data", files=[("files", ("a.tif", _tiff(w, h, px, 5)))]).json()
    assert out[0]["kind"] == "image" and not out[0]["error"]
    r = admin.get(f"/api/data/{out[0]['id']}/image", params={"max_side": 20})
    assert r.status_code == 200 and r.headers["x-width"] == "20" and r.headers["x-height"] == "15"
    vals = struct.unpack(f"<{20 * 15}f", r.content)
    assert abs(vals[0] - sum(px[y * w + x] for y in (0, 1) for x in (0, 1)) / 4) < 1e-3  # 2×2 block average


def test_fits_image_upload():
    p = parse((TP / "test0.fits").read_bytes(), "test0.fits")
    assert p.kind == "image" and p.meta["width"] == 40 and p.meta["height"] == 40

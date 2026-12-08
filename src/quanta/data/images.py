"""Images (microscopy, FITS, STM/AFM) in pure Python: TIFF (with LZW, Deflate, PackBits), Gatan DM3/DM4, FITS 2D/3D.

An image dataset keeps only a histogram as columns; the pixels are read again from the original file when the viewer
asks for them (downsampled to a screen-sized grid).
"""

import math
import re
import struct
import zlib
from array import array
from dataclasses import dataclass, field

import numpy as np

from .readers import Column, NotMine, Parsed

MAX_PIXELS = 64_000_000  # per frame; larger files are refused with a clear message


@dataclass
class Image:
    width: int
    height: int
    frames: int
    load: object  # callable(frame) → array of floats, row-major, length width*height
    pixel_size: float | None = None
    unit: str = ""
    meta: dict = field(default_factory=dict)
    frame_step: float | None = None
    frame_unit: str = ""
    rgb: bool = False  # colour picture: frames are (h, w, 3) uint8


# ---------------------------------------------------------------- TIFF

TIFF_TYPES = {1: ("B", 1), 2: ("s", 1), 3: ("H", 2), 4: ("I", 4), 5: ("II", 8), 6: ("b", 1), 7: ("B", 1), 8: ("h", 2),
              9: ("i", 4), 10: ("ii", 8), 11: ("f", 4), 12: ("d", 8), 16: ("Q", 8), 17: ("q", 8)}
UNITS_NORM = {"micron": "µm", "microns": "µm", "um": "µm", "µm": "µm", "μm": "µm", "\\u00B5m": "µm", "nm": "nm", "nanometer": "nm",
              "mm": "mm", "cm": "cm", "m": "m", "pixel": "", "pixels": "", "inch": "in", "a": "Å", "å": "Å", "angstrom": "Å"}


def _tiff_ifds(b: bytes):
    bo = {b"II": "<", b"MM": ">"}.get(b[:2])
    if bo is None:
        raise NotMine
    magic = struct.unpack_from(bo + "H", b, 2)[0]
    if magic == 43:
        raise ValueError("BigTIFF ainda não é lido")
    if magic != 42:
        raise NotMine
    off = struct.unpack_from(bo + "I", b, 4)[0]
    ifds, seen = [], set()
    while off and off not in seen and off + 2 <= len(b) and len(ifds) < 10000:
        seen.add(off)
        n = struct.unpack_from(bo + "H", b, off)[0]
        tags = {}
        for i in range(n):
            e = off + 2 + 12 * i
            tag, typ, cnt = struct.unpack_from(bo + "HHI", b, e)
            if typ not in TIFF_TYPES:
                continue
            fmt, size = TIFF_TYPES[typ]
            total = size * cnt
            pos = e + 8 if total <= 4 else struct.unpack_from(bo + "I", b, e + 8)[0]
            if pos + total > len(b):
                continue
            if typ == 2:
                tags[tag] = b[pos:pos + cnt].split(b"\0")[0].decode("latin-1", "replace")
            elif typ in (5, 10):
                v = struct.unpack_from(bo + fmt[0] * (2 * cnt), b, pos)
                tags[tag] = [v[2 * k] / v[2 * k + 1] if v[2 * k + 1] else 0.0 for k in range(cnt)]
            elif typ == 7 and cnt > 16:
                tags[tag] = b[pos:pos + cnt]
            else:
                tags[tag] = list(struct.unpack_from(bo + fmt * cnt, b, pos))
        ifds.append(tags)
        off = struct.unpack_from(bo + "I", b, off + 2 + 12 * n)[0] if off + 2 + 12 * n + 4 <= len(b) else 0
    return bo, ifds


def _lzw(data: bytes) -> bytes:
    """TIFF LZW (MSB-first codes, 9–12 bits, 256 = clear, 257 = end)."""
    out = bytearray()
    table = [bytes([i]) for i in range(256)] + [b"", b""]
    width, prev = 9, None
    bitbuf = bitcnt = 0
    for byte in data:
        bitbuf = (bitbuf << 8) | byte
        bitcnt += 8
        while bitcnt >= width:
            bitcnt -= width
            code = (bitbuf >> bitcnt) & ((1 << width) - 1)
            if code == 256:
                table = table[:258]
                width, prev = 9, None
                continue
            if code == 257:
                return bytes(out)
            if prev is None:
                entry = table[code]
            elif code < len(table):
                entry = table[code]
                if len(table) < 4096:
                    table.append(prev + entry[:1])
            elif code == len(table):
                entry = prev + prev[:1]
                table.append(entry)
            else:
                raise ValueError("TIFF LZW corrompido")
            out += entry
            prev = entry
            if len(table) + 1 >= (1 << width) and width < 12:
                width += 1
    return bytes(out)


def _packbits(data: bytes) -> bytes:
    out, i = bytearray(), 0
    while i < len(data):
        n = data[i]
        i += 1
        if n < 128:
            out += data[i:i + n + 1]
            i += n + 1
        elif n > 128:
            out += data[i:i + 1] * (257 - n)
            i += 1
    return bytes(out)


def _tiff_frame(b, bo, t) -> array:
    w, h = t[256][0], t[257][0]
    spp = t.get(277, [1])[0]
    bits = t.get(258, [1])[0]
    fmt = t.get(339, [1])[0]
    comp = t.get(259, [1])[0]
    if w * h > MAX_PIXELS:
        raise ValueError(f"imagem grande demais ({w}×{h})")
    code = {(1, 8): "B", (1, 16): "H", (1, 32): "I", (2, 8): "b", (2, 16): "h", (2, 32): "i", (3, 32): "f", (3, 64): "d"}.get((fmt, bits))
    if code is None:
        raise ValueError(f"TIFF com {bits} bits por amostra (formato {fmt}) ainda não é lido")
    if 322 in t:  # tiled
        tw, th = t[322][0], t[323][0]
        offs, cnts = t[324], t[325]
        chunks = [(o, c) for o, c in zip(offs, cnts)]
    else:
        offs, cnts = t.get(273, []), t.get(279, [])
        chunks = list(zip(offs, cnts))
        tw, th = w, t.get(278, [h])[0]
    raw = []
    for o, c in chunks:
        d = b[o:o + c]
        if comp == 5:
            d = _lzw(d)
        elif comp in (8, 32946):
            d = zlib.decompress(d)
        elif comp == 32773:
            d = _packbits(d)
        elif comp != 1:
            raise ValueError(f"TIFF com compressão {comp} ainda não é lido (JPEG e outras)")
        raw.append(d)
    item = array(code).itemsize
    row_bytes = tw * spp * item
    pred = t.get(317, [1])[0]

    def unpack(d):
        a = array(code)
        a.frombytes(d[: len(d) - len(d) % item])
        if (bo == ">") != (struct.pack("=H", 1) == b"\0\1") and item > 1:
            a.byteswap()
        return a

    if 322 in t:
        full = array(code, bytes(w * h * spp * item))
        across = (w + tw - 1) // tw
        for k, d in enumerate(raw):
            a = unpack(d)
            ty, tx = divmod(k, across)
            for r in range(th):
                y = ty * th + r
                if y >= h:
                    break
                n = min(tw, w - tx * tw) * spp
                full[(y * w + tx * tw) * spp:(y * w + tx * tw) * spp + n] = a[r * tw * spp: r * tw * spp + n]
        px = full
    else:
        px = unpack(b"".join(raw))
    if pred == 2:  # horizontal differencing
        for y in range(h):
            base = y * w * spp
            for x in range(spp, w * spp):
                px[base + x] = (px[base + x] + px[base + x - spp]) & ((1 << bits) - 1) if fmt == 1 else px[base + x] + px[base + x - spp]
    _ = row_bytes
    n = w * h
    if spp == 1:
        return array("d", px[:n])
    # colour: luminance (Rec. 601) for analysis
    out = array("d", bytes(8 * n))
    for i in range(n):
        r, g, bb = px[i * spp], px[i * spp + 1], px[i * spp + 2]
        out[i] = 0.299 * r + 0.587 * g + 0.114 * bb
    return out


def read_tiff(raw: bytes, name: str) -> Image:
    bo, ifds = _tiff_ifds(raw)
    pages = [t for t in ifds if 256 in t and 257 in t and not (t.get(254, [0])[0] & 1)]  # skip reduced-resolution thumbnails
    if not pages:
        raise ValueError("TIFF sem imagem")
    t0 = pages[0]
    w, h = t0[256][0], t0[257][0]
    same = [t for t in pages if t[256][0] == w and t[257][0] == h]
    meta = {"format": "TIFF", "bits": t0.get(258, [1])[0], "samples": t0.get(277, [1])[0]}
    for tag, key in ((305, "software"), (306, "date"), (271, "make"), (272, "model"), (315, "artist")):
        if isinstance(t0.get(tag), str) and t0[tag].strip():
            meta[key] = t0[tag].strip()[:200]
    desc = t0.get(270) if isinstance(t0.get(270), str) else ""
    size, unit, frames = None, "", len(same)
    frame_step = frame_unit = None
    load_pages = same
    # ImageJ: XResolution = pixels per unit, unit= and images= in ImageDescription; stacks stored contiguously
    if desc.startswith("ImageJ="):
        kv = dict(ln.split("=", 1) for ln in desc.splitlines() if "=" in ln)
        unit = UNITS_NORM.get(kv.get("unit", "").strip().lower(), kv.get("unit", "").strip())
        if 282 in t0 and t0[282][0] and unit:
            size = 1 / t0[282][0]
        n = int(kv.get("images", "1"))
        if n > 1 and len(same) == 1:
            frames = n
            load_pages = None
        if kv.get("spacing") and n > 1:
            frame_step, frame_unit = float(kv["spacing"]), unit
        if kv.get("finterval") and n > 1:
            frame_step, frame_unit = float(kv["finterval"]), "s"
        meta["software"] = "ImageJ " + kv.get("ImageJ", "")
    # FEI / Thermo Fisher SEM-FIB: INI text in tag 34682 ([Scan] PixelWidth in metres)
    fei = t0.get(34682) or (desc if "[Scan]" in desc else None)
    if isinstance(fei, (bytes, str)):
        txt = fei.decode("latin-1", "replace") if isinstance(fei, bytes) else fei
        m = re.search(r"\[Scan\][^\[]*?PixelWidth=([\d.eE+-]+)", txt)
        if m:
            size, unit = float(m.group(1)), "m"
        for key, pat in (("instrument", r"SystemType=(.*)"), ("hv_V", r"\[Beam\][^\[]*?HV=([\d.eE+-]+)|HV=([\d.eE+-]+)"),
                         ("detector", r"\[Detectors\][^\[]*?Name=(.*)"), ("date", r"Date=(.*)")):
            m = re.search(pat, txt)
            if m:
                meta[key] = next(g for g in m.groups() if g).strip()[:120]
        m = re.search(r"\[Image\][^\[]*?ResolutionY=(\d+)", txt)
        if m and 0 < int(m.group(1)) < h:  # the data bar below the image: cut it off
            meta["databar_rows"] = h - int(m.group(1))
            h = int(m.group(1))
    # Zeiss SEM: tag 34118 text, "Image Pixel Size = 2.5 nm"
    zeiss = t0.get(34118)
    if isinstance(zeiss, (bytes, str)):
        txt = zeiss.decode("latin-1", "replace") if isinstance(zeiss, bytes) else zeiss
        m = re.search(r"Image Pixel Size = ([\d.]+) ?(\w+)", txt)
        if m:
            size, unit = float(m.group(1)), UNITS_NORM.get(m.group(2).lower(), m.group(2))
    # Olympus SIS: tag 33560 → binary header with pixel size in metres (double at +16/+24)
    sis = t0.get(33560)
    if isinstance(sis, list) and sis:
        off = sis[0]
        if off + 80 <= len(raw) and raw[off:off + 4] == b"SIS0":
            sub = struct.unpack_from(bo + "I", raw, off + 64)[0] if off + 68 <= len(raw) else 0
            if sub and sub + 56 <= len(raw):
                px = struct.unpack_from(bo + "d", raw, sub + 16)[0]
                if 0 < px < 1:
                    size, unit = px, "m"
    if size is None and 282 in t0 and t0.get(296, [2])[0] == 3 and t0[282][0]:  # resolution in pixels per cm
        size, unit = 1 / t0[282][0], "cm"
    # DigitalMicrograph-saved TIFF: tag 65009/65012 scale + units string 65022/65023
    if size is None and 65009 in t0:
        sc = t0.get(65009)
        if isinstance(sc, list) and sc and sc[0] > 0:
            size = sc[0]
            u = t0.get(65003)
            unit = UNITS_NORM.get(u.strip().lower(), u.strip()) if isinstance(u, str) else ""

    full_h = t0[257][0]

    def load(i):
        if load_pages is not None:
            px = _tiff_frame(raw, bo, load_pages[i])
            return px[: w * h] if h < full_h else px
        t = dict(t0)
        step = w * h * (t0.get(258, [8])[0] // 8) * t0.get(277, [1])[0]
        t[273] = [t0[273][0] + i * step]
        t[279] = [step]
        return _tiff_frame(raw, bo, t)

    unit = UNITS_NORM.get(unit.lower(), unit) if unit else unit
    return Image(w, h, frames, load, size, unit, meta, frame_step, frame_unit or "")


# ---------------------------------------------------------------- Gatan DigitalMicrograph DM3 / DM4

DM_SIMPLE = {2: ("h", 2), 3: ("i", 4), 4: ("H", 2), 5: ("I", 4), 6: ("f", 4), 7: ("d", 8), 8: ("?", 1), 9: ("c", 1), 10: ("b", 1),
             11: ("q", 8), 12: ("Q", 8)}
DM_DATA = {1: "h", 2: "f", 6: "B", 7: "i", 9: "b", 10: "H", 11: "I", 12: "d", 14: "B", 39: "q", 40: "Q"}


def _dm_text(dm, v) -> str:
    """DM keeps many strings as uint16 arrays."""
    if isinstance(v, tuple) and v[0] == "array" and v[1] in ("H", "h"):
        return dm.b[v[2]:v[2] + 2 * v[3]].decode("utf-16-le" if dm.le else "utf-16-be", "replace").strip("\0 ")
    return v if isinstance(v, str) else ""


class _DM:
    def __init__(self, b: bytes):
        self.b = b
        self.v = struct.unpack_from(">I", b, 0)[0]
        if self.v not in (3, 4):
            raise NotMine
        self.big = self.v == 4
        self.pos = 16 if self.big else 12
        self.le = struct.unpack_from(">I", b, 12 if self.big else 8)[0] == 1

    def u(self):  # header-size integer (big-endian, 4 or 8 bytes)
        f = ">Q" if self.big else ">I"
        v = struct.unpack_from(f, self.b, self.pos)[0]
        self.pos += 8 if self.big else 4
        return v

    def group(self):
        self.pos += 2  # sorted, open
        n = self.u()
        out, idx = {}, 0
        for _ in range(n):
            kind = self.b[self.pos]
            ln = struct.unpack_from(">H", self.b, self.pos + 1)[0]
            label = self.b[self.pos + 3:self.pos + 3 + ln].decode("latin-1") or f"[{idx}]"
            self.pos += 3 + ln
            if self.big:
                self.pos += 8  # total tag size
            if kind == 20:
                val = self.group()
            elif kind == 21:
                val = self.data()
            else:
                raise ValueError("DM: marcador de tag inválido")
            if label.startswith("["):
                idx += 1
            out[label] = val
        return out

    def data(self):
        if self.b[self.pos:self.pos + 4] != b"%%%%":
            raise ValueError("DM: tag de dados inválida")
        self.pos += 4
        n = self.u()
        info = [self.u() for _ in range(n)]
        return self.value(info)

    def simple(self, t):
        fmt, size = DM_SIMPLE[t]
        v = struct.unpack_from(("<" if self.le else ">") + fmt, self.b, self.pos)[0]
        self.pos += size
        return v

    def value(self, info):
        t = info[0]
        if t in DM_SIMPLE:
            return self.simple(t)
        if t == 18:  # string (UTF-16)
            n = info[1]
            s = self.b[self.pos:self.pos + 2 * n].decode("utf-16-le" if self.le else "utf-16-be", "replace")
            self.pos += 2 * n
            return s
        if t == 15:  # struct: [15, namelen, nfields, (0, type)…]
            nf = info[2]
            return [self.simple(info[4 + 2 * k]) for k in range(nf)]
        if t == 20:
            et = info[1]
            if et == 15:  # array of structs
                nf = info[3]
                types = [info[5 + 2 * k] for k in range(nf)]
                count = info[4 + 2 * nf]
                out = []
                for _ in range(count):
                    out.append([self.simple(tt) for tt in types])
                return out
            count = info[2]
            fmt, size = DM_SIMPLE[et]
            start = self.pos
            self.pos += size * count
            return ("array", fmt, start, count)  # read later (pixels) or as text (units, names)
        raise ValueError(f"DM: tipo {t} desconhecido")


def read_dm(raw: bytes, name: str) -> Image:
    if len(raw) < 24:
        raise NotMine
    dm = _DM(raw)
    root = dm.group()
    images = root.get("ImageList", {})
    best = None
    for key, im in images.items():
        d = im.get("ImageData", {}) if isinstance(im, dict) else {}
        if isinstance(d.get("Data"), tuple) and d.get("Dimensions"):
            dims = list(d["Dimensions"].values())
            # the first image is usually the RGB thumbnail that DM saves for previews: take the last real one
            rank = (d.get("DataType") != 23, list(images).index(key))
            if best is None or rank > best[1]:
                best = (im, rank, dims)
    if best is None:
        raise ValueError("DM sem imagem")
    im, _, dims = best
    d = im["ImageData"]
    _, fmt, start, count = d["Data"]
    dtype = d.get("DataType")
    code = DM_DATA.get(dtype)
    if code is None:
        raise ValueError(f"DM com tipo de dado {dtype} (complexo/RGB) ainda não é lido")
    w = dims[0]
    h = dims[1] if len(dims) > 1 else 1
    frames = dims[2] if len(dims) > 2 else 1
    cal = list(d.get("Calibrations", {}).get("Dimension", {}).values())
    size = unit = None
    if cal and isinstance(cal[0], dict):
        size, unit = cal[0].get("Scale"), _dm_text(dm, cal[0].get("Units", ""))
    tags = im.get("ImageTags", {}) if isinstance(im, dict) else {}
    meta = {"format": f"Gatan DM{dm.v}", "data_type": dtype}
    mic = tags.get("Microscope Info", {}) if isinstance(tags, dict) else {}
    for k, key in (("Voltage", "voltage_V"), ("Indicated Magnification", "magnification"), ("Name", "microscope"),
                   ("Operation Mode", "mode"), ("Imaging Mode", "imaging_mode")):
        if isinstance(mic, dict) and k in mic and not isinstance(mic[k], dict):
            v = _dm_text(dm, mic[k]) if isinstance(mic[k], tuple) else mic[k]
            if v not in ("", None):
                meta[key] = v
    acq = tags.get("DataBar", {}) if isinstance(tags, dict) else {}
    if isinstance(acq, dict):
        for k in ("Acquisition Date", "Acquisition Time", "Exposure Time (s)"):
            if k in acq and not isinstance(acq[k], dict):
                v = _dm_text(dm, acq[k]) if isinstance(acq[k], tuple) else acq[k]
                if v not in ("", None):
                    meta[k.lower().replace(" (s)", "_s").replace(" ", "_")] = v
    item = array(code).itemsize
    per = w * h

    def load(i):
        a = array(code)
        a.frombytes(raw[start + i * per * item: start + (i + 1) * per * item])
        if dm.le != (struct.pack("=H", 1) == b"\1\0") and item > 1:
            a.byteswap()
        return array("d", a)

    unit = UNITS_NORM.get(str(unit).strip().lower(), str(unit).strip()) if unit else ""
    if unit == "" and size == 1:
        size = None
    _ = count
    return Image(w, h, frames, load, size if size and size > 0 else None, unit, meta)


# ---------------------------------------------------------------- FITS images

def read_fits_image(raw: bytes, name: str) -> Image:
    from .vendors import FITS_IMG, _fits_hdus

    if raw[:9] != b"SIMPLE  =":
        raise NotMine
    for cards, axes, data in _fits_hdus(raw):
        real = [a for a in axes if a > 1]
        if str(cards.get("XTENSION", "IMAGE")).strip() == "IMAGE" and len(real) >= 2:
            w, h = axes[0], axes[1]
            frames = 1
            for a in axes[2:]:
                frames *= a
            bp = int(cards["BITPIX"])
            code = FITS_IMG[bp]
            bs, bz = float(cards.get("BSCALE", 1)), float(cards.get("BZERO", 0))
            item = abs(bp) // 8
            meta = {"format": "FITS"}
            for k in ("OBJECT", "TELESCOP", "INSTRUME", "DATE-OBS", "EXPTIME", "FILTER", "BUNIT"):
                if k in cards:
                    meta[k.lower()] = cards[k]
            size, unit = None, ""
            if str(cards.get("CTYPE1", "")).startswith(("RA", "GLON")) and cards.get("CDELT1"):
                size, unit = abs(float(cards["CDELT1"])) * 3600, "arcsec"

            def load(i, data=data, w=w, h=h, code=code, item=item, bs=bs, bz=bz):
                a = array(code)
                a.frombytes(raw[data + i * w * h * item: data + (i + 1) * w * h * item])
                if struct.pack("=H", 1) == b"\1\0" and item > 1:
                    a.byteswap()  # FITS is big-endian
                out = array("d", (v * bs + bz for v in a))
                # FITS stores the first row at the bottom
                rows = [out[r * w:(r + 1) * w] for r in range(h)][::-1]
                res = array("d")
                for r in rows:
                    res.extend(r)
                return res

            return Image(w, h, frames, load, size, unit, meta)
    raise NotMine


READERS = [(read_tiff, (".tif", ".tiff")), (read_dm, (".dm3", ".dm4")), (read_fits_image, (".fits", ".fit", ".fts"))]


def own_image(raw: bytes, name: str) -> Image | None:
    """Our own TIFF/DM/FITS readers: the fallback when the libraries refuse a file."""
    low = name.lower()
    for fn, ext in READERS:
        if not low.endswith(ext):
            continue
        try:
            return fn(raw, name)
        except NotMine:
            continue
    return None


def library_images(raw: bytes, name: str) -> list[Image]:
    from . import bridge

    try:
        return bridge.read_any(raw, name).images
    except (NotMine, ValueError):
        return []


_CACHE: dict = {}


def open_image(raw: bytes, name: str, n: int = 0, key: str | None = None, own: bool = False) -> Image | None:
    """The n-th image of a file (libraries first, our readers as fallback). `key` (the file hash) caches the result."""
    if key and (key, n, own) in _CACHE:
        return _CACHE[(key, n, own)]
    imgs = [] if own else library_images(raw, name)
    img = imgs[n] if n < len(imgs) else (own_image(raw, name) if n == 0 else None)
    if key and img is not None:
        if len(_CACHE) > 6:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[(key, n, own)] = img
    return img


def frame(img: Image, i: int) -> np.ndarray:
    """A frame as an array: (h, w) floats, or (h, w, 3) uint8 for colour."""
    px = img.load(i)
    a = np.asarray(px)
    if img.rgb:
        return a.reshape(img.height, img.width, 3)
    return a.astype(float).reshape(img.height, img.width)


# ---------------------------------------------------------------- what the app does with an image


def _gray(a: np.ndarray) -> np.ndarray:
    return a @ np.array([0.299, 0.587, 0.114]) if a.ndim == 3 else a


def parsed(img: Image, source: int = 0, reader: str = "image") -> Parsed:
    """Dataset for an image: histogram as columns, size, pixel size and instrument data as metadata."""
    a = _gray(frame(img, 0).astype(float))
    ok = a[np.isfinite(a)]
    lo, hi = (float(ok.min()), float(ok.max())) if ok.size else (0.0, 1.0)
    nb = 256
    counts, edges = np.histogram(ok, bins=nb, range=(lo, hi if hi > lo else lo + 1))
    meta = {k: v for k, v in img.meta.items() if k != "title" or v}
    meta.update({"width": img.width, "height": img.height, "frames": img.frames, "image_source": source,
                 "min": round(lo, 6), "max": round(hi, 6), "mean": round(float(ok.mean()) if ok.size else 0, 6)})
    if img.rgb:
        meta["colour"] = True
    if img.pixel_size:
        size, unit = nice_length(img.pixel_size, img.unit)
        meta["pixel_size"] = size
        meta["pixel_unit"] = unit
        meta["field_of_view"] = f"{fmt(size * img.width)} × {fmt(size * img.height)} {unit}"
    if img.frame_step:
        meta["frame_step"] = float(img.frame_step)
        meta["frame_unit"] = img.frame_unit
    notes = []
    if not img.pixel_size and not img.meta.get("colour"):
        notes.append("o arquivo não traz o tamanho do pixel: a escala fica em pixels")
    if img.frames > 1:
        notes.append(f"{img.frames} quadros (pilha); escolha o quadro no visualizador")
    if img.meta.get("databar_rows"):
        notes.append(f"a barra de dados do microscópio ({img.meta['databar_rows']} linhas) foi cortada da imagem")
    centers = (edges[:-1] + edges[1:]) / 2
    cols = [Column("Valor", "", [round(float(v), 6) for v in centers]), Column("Pixels", "", [int(c) for c in counts])]
    return Parsed(reader, "image", cols, meta, 0, [1], notes=notes)


LENGTH_M = {"m": 1, "cm": 1e-2, "mm": 1e-3, "µm": 1e-6, "nm": 1e-9, "Å": 1e-10, "pm": 1e-12}


def nice_length(v: float, unit: str) -> tuple[float, str]:
    """Pixel size in a readable unit (2.39e-11 m → 23.9 pm; 3.4e-6 m → 3.4 µm)."""
    if unit not in LENGTH_M:
        return float(v), unit
    m = v * LENGTH_M[unit]
    for u in ("m", "mm", "µm", "nm", "pm"):
        if m >= LENGTH_M[u] * 0.1 or u == "pm":
            return float(f"{m / LENGTH_M[u]:.6g}"), u
    return float(v), unit


def fmt(x: float) -> str:
    return f"{x:.4g}"


def downsample(img: Image, i: int, max_side: int) -> tuple[int, int, np.ndarray]:
    """Block-average to at most max_side pixels on the longest side: float32 (h, w), or uint8 (h, w, 3) for colour."""
    a = frame(img, i)
    h, w = a.shape[:2]
    f = max(1, math.ceil(max(w, h) / max_side))
    if f > 1:
        nh, nw = h // f, w // f
        a = a[: nh * f, : nw * f].reshape(nh, f, nw, f, *a.shape[2:]).astype(float).mean(axis=(1, 3))
    return a.shape[1], a.shape[0], (a.round().clip(0, 255).astype(np.uint8) if img.rgb else a.astype(np.float32))

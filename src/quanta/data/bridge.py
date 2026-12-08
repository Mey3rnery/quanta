"""Bridge to specialised reader libraries.

Each format goes to the library its community maintains; our own readers stay as a fallback when a library
refuses a file. What comes out is the app's own model: curves (Parsed) and images (images.Image).

- RosettaSciIO (GPL-3, HyperSpy): electron microscopy (DM3/DM4, Velox .emd, TIA .ser, Bruker .bcf/.spx, JEOL,
  EDAX, MRC…), TIFF with instrument metadata (via tifffile), Renishaw .wdf (spectra, lines, maps and the white-light
  photo), Horiba/Jobin Yvon .xml, TriVista, DigitalSurf, ordinary pictures (PNG/JPEG…)
- astropy (BSD): FITS images, cubes, tables and 1D spectra, compressed .fz
- fabio (MIT, ESRF): 2D X-ray detector frames (CBF, EDF, Bruker .gfrm/.sfrm, MAR, MarCCD)
- Nanonis .sxm/.dat: read here (nanonispy is unmaintained and breaks with numpy 2)
- gwyfile (MIT): Gwyddion .gwy
- galvani (GPL-3): BioLogic EC-Lab .mpr (electrochemistry)
- brukeropus (MIT): Bruker OPUS (FTIR)
- h5py (BSD): NeXus / HDF5 (NXdata groups)
"""

import contextlib
import io
import logging
import math
import os
import tempfile
import warnings
from dataclasses import dataclass, field

import numpy as np

from .readers import Column, NotMine, Parsed

for _log in ("rsciio", "RosettaSciIO"):
    logging.getLogger(_log).setLevel(logging.ERROR)

MAX_SPECTRA = 8
UNITS = {"angstrom": "Å", "um": "µm", "µm": "µm", "μm": "µm", "micron": "µm", "nm": "nm", "mm": "mm", "m": "m", "pm": "pm", "a": "Å",
         "å": "Å", "angstrom": "Å", "1/cm": "cm⁻¹", "cm-1": "cm⁻¹", "1 / cm": "cm⁻¹", "ev": "eV", "kev": "keV", "s": "s"}
AXIS_PT = {"wavelength": "Comprimento de onda", "raman shift": "Deslocamento Raman", "energy": "Energia",
           "wavenumber": "Número de onda", "time": "Tempo", "energy loss": "Perda de energia"}


@dataclass
class Found:
    """What a library read from a file: curves and images, in file order."""

    curves: list[Parsed] = field(default_factory=list)
    images: list = field(default_factory=list)  # images.Image


@contextlib.contextmanager
def _file(raw: bytes, name: str):
    """Libraries want a path: a temporary copy with the same extension."""
    base = os.path.basename(name.replace("\\", "/"))
    suffix = os.path.splitext(base)[1]
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        yield path
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)


def _unit(u) -> str:
    if u is None or str(u) in ("<undefined>", "Undefined", "t.Undefined", "[]", "None"):
        return ""
    u = str(u).strip()
    return UNITS.get(u.lower(), u)


def _num(x) -> float:
    return float(x) if x is not None else 0.0


def _floats(a: np.ndarray) -> list:
    """Plain floats; float32 values keep their 7 meaningful digits (11.1, not 11.100000381)."""
    a = np.asarray(a)
    if a.dtype.kind == "f" and a.dtype.itemsize == 4:  # any byte order
        return [None if not math.isfinite(v) else float(f"{v:.7g}") for v in a.tolist()]
    return [None if not math.isfinite(v) else float(v) for v in a.astype(float).tolist()]


# ---------------------------------------------------------------- images and curves from labelled arrays


def _image(frames: np.ndarray, *, size=None, unit="", meta=None, step=None, step_unit="", rgb=False):
    """frames: (n, h, w) or (n, h, w, 3) for colour."""
    from .images import Image

    n, h, w = frames.shape[:3]
    return Image(w, h, n, lambda i, f=frames: f[i], size if size and size > 0 and unit else None, unit if size else "",
                 meta or {}, step, step_unit, rgb=rgb)


def _rgb(d: np.ndarray) -> np.ndarray | None:
    if d.dtype.names and all(c in d.dtype.names for c in ("R", "G", "B")):
        out = np.stack([d["R"], d["G"], d["B"]], axis=-1)
        if out.dtype != np.uint8:
            out = (out.astype(float) * 255 / max(1, out.max())).astype(np.uint8)
        return out
    return None


def _curves(x: np.ndarray, ys: np.ndarray, xname: str, xunit: str, yname: str, yunit: str, reader: str, kind: str,
            meta: dict, labels: list[str] | None = None) -> Parsed:
    """x (n,), ys (k, n): one column per curve; with several, the mean first."""
    order = np.argsort(x) if x.size > 1 and x[0] > x[-1] else slice(None)
    cols = [Column(xname, xunit, _floats(x[order]))]
    for k, y in enumerate(ys):
        name = labels[k] if labels else yname
        cols.append(Column(name, yunit, _floats(y[order])))
    return Parsed(reader, kind, cols, meta, 0, list(range(1, min(len(cols), 9))))


def _spectra(data: np.ndarray, x: np.ndarray, xname: str, xunit: str, reader: str, meta: dict, yunit="contagens"):
    """A spectrum, or many (line scan, map): the mean and a few of them, evenly spread."""
    flat = data.reshape(-1, data.shape[-1])
    if len(flat) == 1:
        return _curves(x, flat, xname, xunit, "Intensidade", yunit, reader, "spectrum", meta)
    meta["spectra"] = len(flat)
    pick = np.unique(np.linspace(0, len(flat) - 1, min(MAX_SPECTRA, len(flat))).round().astype(int))
    ys = np.vstack([flat.astype(float).mean(axis=0), flat[pick]]).astype(np.float32 if flat.dtype.kind == "f" and flat.dtype.itemsize == 4 else float)
    labels = ["Média"] + [f"Espectro {i + 1}" for i in pick]
    p = _curves(x, ys, xname, xunit, "Intensidade", yunit, reader, "spectrum", meta, labels)
    p.y = [1]
    p.notes.append(f"{len(flat)} espectros no arquivo: aparecem a média e {len(pick)} deles")
    return p


# ---------------------------------------------------------------- RosettaSciIO


def _rsciio_plugins() -> dict:
    from rsciio import IO_PLUGINS

    # generic or shared extensions (handled below), and pictures (Pillow keeps the colour)
    skip = {"csv", "h5", "hdf5", "nc", "npy", "img", "txt", "xml", "spc", "nxs"} | {e.strip(".") for e in PICTURE_EXT}
    out = {}
    for p in IO_PLUGINS:
        for e in p["file_extensions"]:
            e = e.lower()
            if e not in skip:
                out.setdefault(e, p)
    return out


RSCIIO_EXT: dict | None = None


def _rsciio_plugin(raw: bytes, name: str):
    global RSCIIO_EXT
    if RSCIIO_EXT is None:
        RSCIIO_EXT = _rsciio_plugins()
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    from rsciio import IO_PLUGINS

    by_name = {p["name"]: p for p in IO_PLUGINS}
    if ext == "xml" and b"LSX" in raw[:4000]:  # Horiba LabSpec export
        return by_name.get("JobinYvon")
    if ext == "spc" and len(raw) > 2 and raw[1] not in (0x4B, 0x4C, 0x4D):  # EDAX, not Galactic/GRAMS
        return by_name.get("EDAX")
    return RSCIIO_EXT.get(ext)


def _flat_meta(d: dict, prefix="", out=None, depth=0) -> dict:
    out = {} if out is None else out
    for k, v in d.items():
        if len(out) >= 20:
            break
        key = f"{prefix}{k}".lower().replace(" ", "_")
        if isinstance(v, dict) and depth < 3:
            _flat_meta(v, key + ".", out, depth + 1)
        elif isinstance(v, (int, float, str)) and not isinstance(v, bool) and str(v).strip():
            out[key] = v if not isinstance(v, str) else v[:120]
    return out


def _find(d, names: tuple[str, ...], depth=0):
    """First sub-dict called one of `names` anywhere in the original metadata."""
    if not isinstance(d, dict) or depth > 8:
        return None
    for k, v in d.items():
        if k in names and isinstance(v, dict):
            return v
    for v in d.values():
        got = _find(v, names, depth + 1)
        if got is not None:
            return got
    return None


def _instrument(om: dict) -> dict:
    """Microscope, voltage, magnification… from the instrument's own metadata (DM, FEI/Thermo, Zeiss)."""
    out = {}
    mic = _find(om, ("Microscope_Info", "Microscope Info"))
    if mic:
        for k, key in (("Name", "microscope"), ("Microscope", "microscope"), ("Voltage", "voltage_V"),
                       ("Indicated_Magnification", "magnification"), ("Indicated Magnification", "magnification"),
                       ("Operation_Mode", "mode"), ("Illumination_Mode", "illumination")):
            v = mic.get(k)
            if isinstance(v, (int, float, str)) and str(v).strip() and key not in out:
                out[key] = v
    fei = om.get("fei_metadata") if isinstance(om, dict) else None
    if isinstance(fei, dict):
        for sec, k, key in (("System", "SystemType", "instrument"), ("Beam", "HV", "hv_V"), ("Detectors", "Name", "detector"),
                            ("User", "Date", "date")):
            v = (fei.get(sec) or {}).get(k)
            if v not in (None, ""):
                out[key] = v
    return out


def read_rsciio(raw: bytes, name: str) -> Found:
    import importlib

    plugin = _rsciio_plugin(raw, name)
    if plugin is None:
        raise NotMine
    api = importlib.import_module(plugin["api"])
    with _file(raw, name) as path, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            signals = api.file_reader(path)
        except Exception as e:  # noqa: BLE001 — the library's own reason, in its words
            raise ValueError(f"{plugin['name']}: não consegui ler ({str(e)[:200]})") from None
    found = Found()
    reader = plugin["name"].lower()
    for sig in signals:
        data = np.asarray(sig["data"])
        axes = sig.get("axes", [])
        md = sig.get("metadata", {}) or {}
        title = (md.get("General", {}) or {}).get("title", "")
        meta = {"format": plugin["name"]}
        meta.update(_flat_meta(md.get("Acquisition_instrument", {}) or {}))
        meta.update(_instrument(sig.get("original_metadata", {}) or {}))
        laser = ((md.get("Acquisition_instrument", {}) or {}).get("Laser", {}) or {}).get("wavelength")
        if isinstance(laser, (int, float)):
            meta["laser_nm"] = round(float(laser), 3)
        if title:
            meta["title"] = str(title)[:120]
        rgb = _rgb(data)
        sig_axes = [a for a in axes if not a.get("navigate")]
        nav_axes = [a for a in axes if a.get("navigate")]
        if rgb is not None:  # colour picture (white-light image, optical microscope)
            x = sig_axes[-1] if sig_axes else {}
            found.images.append(_image(rgb.reshape((-1,) + rgb.shape[-3:]), size=_num(x.get("scale")), unit=_unit(x.get("units")),
                                       meta=meta | {"colour": True}, rgb=True))
        elif len(sig_axes) == 2 and data.ndim >= 2:
            h, w = data.shape[-2:]
            frames = data.reshape(-1, h, w)
            x = sig_axes[-1]
            fei = (sig.get("original_metadata", {}) or {}).get("fei_metadata", {}) or {}
            ry = (fei.get("Image", {}) or {}).get("ResolutionY")
            if isinstance(ry, (int, float)) and 0 < ry < h:  # FEI/Thermo data bar under the image
                frames, meta["databar_rows"] = frames[:, : int(ry)], h - int(ry)
            nav = nav_axes[0] if len(nav_axes) == 1 else {}
            found.images.append(_image(frames, size=_num(x.get("scale")), unit=_unit(x.get("units")), meta=meta,
                                       step=nav.get("scale"), step_unit=_unit(nav.get("units"))))
        elif len(sig_axes) == 1 and data.ndim >= 1:
            ax = sig_axes[0]
            n = data.shape[-1]
            xv = np.asarray(ax["axis"]) if ax.get("axis") is not None else _num(ax.get("offset")) + _num(ax.get("scale") or 1) * np.arange(n)
            xname = AXIS_PT.get(str(ax.get("name", "")).lower(), str(ax.get("name") or "x"))
            p = _spectra(data, xv, xname, _unit(ax.get("units")), reader, meta)
            if p.columns[0].unit == "nm" and meta.get("laser_nm") and plugin["name"] in ("Renishaw", "JobinYvon", "TriVista"):
                lam = np.asarray(p.columns[0].values, float)
                shift = 1e7 / float(meta["laser_nm"]) - 1e7 / lam  # Raman shift, cm⁻¹
                p.columns.append(Column("Deslocamento Raman", "cm⁻¹", [round(float(v), 3) for v in shift]))
            found.curves.append(p)
            if len(nav_axes) == 2:  # a map: total intensity per point, as an image
                ny, nx = data.shape[:2]
                total = data.reshape(ny, nx, n).astype(float).sum(axis=-1)
                xa = nav_axes[-1] if nav_axes[-1].get("index_in_array", 1) == 1 else nav_axes[0]
                found.images.append(_image(total[None], size=_num(xa.get("scale")), unit=_unit(xa.get("units")),
                                           meta=meta | {"title": "Mapa de intensidade total", "map": True}))
    if not found.curves and not found.images:
        raise ValueError(f"{plugin['name']}: o arquivo não tem imagem nem espectro que eu saiba mostrar")
    return found


# ---------------------------------------------------------------- astropy (FITS)


def read_fits(raw: bytes, name: str) -> Found:
    if raw[:9] != b"SIMPLE  =":
        raise NotMine
    from astropy.io import fits

    found = Found()
    with warnings.catch_warnings(), fits.open(io.BytesIO(raw), memmap=False) as hdul:
        warnings.simplefilter("ignore")
        for hdu in hdul:
            h = hdu.header
            meta = {"format": "FITS"}
            for k in ("OBJECT", "TELESCOP", "INSTRUME", "DATE-OBS", "EXPTIME", "FILTER", "BUNIT", "EXTNAME"):
                if k in h and str(h[k]).strip():
                    meta[k.lower()] = h[k] if isinstance(h[k], (int, float)) else str(h[k])[:120]
            if isinstance(hdu, (fits.BinTableHDU, fits.TableHDU)) and hdu.data is not None:
                cols = []
                for c in hdu.columns:
                    v = hdu.data[c.name]
                    if v.ndim == 1 and np.issubdtype(v.dtype, np.number):
                        cols.append(Column(c.name, _unit(c.unit), _floats(v)))
                if cols:
                    found.curves.append(Parsed("fits", "table", cols, meta, 0, [1] if len(cols) > 1 else [0]))
                continue
            data = getattr(hdu, "data", None)
            if data is None or not np.issubdtype(np.asarray(data).dtype, np.number):
                continue
            data = np.squeeze(np.asarray(data))
            if data.ndim == 1:
                i = np.arange(data.size)
                x = h.get("CRVAL1", 0) + (i + 1 - h.get("CRPIX1", 1)) * h.get("CDELT1", h.get("CD1_1", 1))
                ctype = str(h.get("CTYPE1", "x")).strip().upper()
                xunit = _unit(h.get("CUNIT1", "")) or ("Å" if "WAV" in ctype else "")
                xname = {"WAVE": "Comprimento de onda", "FREQ": "Frequência", "ENER": "Energia", "VELO": "Velocidade",
                         "AWAV": "Comprimento de onda (ar)"}.get(ctype[:4], ctype or "x")
                found.curves.append(_curves(np.asarray(x, float), data[None], xname, xunit, "Fluxo",
                                            str(h.get("BUNIT", "")), "fits", "spectrum", meta))
                continue
            data = np.asarray(data, float)
            if data.ndim >= 2:
                hgt, w = data.shape[-2:]
                frames = data.reshape(-1, hgt, w)[:, ::-1]  # FITS keeps the first row at the bottom
                size = unit = None
                cd = h.get("CDELT1") or h.get("CD1_1")
                if cd and str(h.get("CTYPE1", "")).startswith(("RA", "GLON")):
                    size, unit = abs(float(cd)) * 3600, "arcsec"
                found.images.append(_image(frames, size=size, unit=unit or "", meta=meta))
    if not found.curves and not found.images:
        raise ValueError("FITS sem imagem, espectro ou tabela numérica")
    return found


# ---------------------------------------------------------------- fabio (X-ray detector frames)

FABIO_EXT = (".cbf", ".edf", ".gfrm", ".sfrm", ".mccd", ".mar2300", ".mar3450", ".mar2560", ".mar3600", ".kcd", ".esperanto")


def read_fabio(raw: bytes, name: str) -> Found:
    if not name.lower().endswith(FABIO_EXT):
        raise NotMine
    import fabio

    with _file(raw, name) as path:
        try:
            im = fabio.open(path)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"fabio: não consegui ler ({str(e)[:200]})") from None
        frames = [np.asarray(im.data, float)]
        for i in range(1, min(getattr(im, "nframes", 1), 200)):
            frames.append(np.asarray(im.getframe(i).data, float))
        header = {k: v for k, v in list(im.header.items())[:15] if isinstance(v, str) and len(v) < 120}
    meta = {"format": type(im).__name__.replace("Image", "")} | header
    meta.pop("title", None)
    return Found(images=[_image(np.stack(frames), meta=meta)])


# ---------------------------------------------------------------- Nanonis, Gwyddion (STM/AFM)


def _sxm_header(text: str) -> dict:
    lines = text.split("\n")
    out, key = {}, None
    for ln in lines:
        if ln.startswith(":") and ln.endswith(":") and len(ln) > 2:
            key = ln.strip(":").lower()
            out[key] = []
        elif key is not None:
            out[key].append(ln)
    return out


def read_nanonis(raw: bytes, name: str) -> Found:
    """Nanonis .sxm images and .dat spectroscopy. Read here (simple text header + numbers): the nanonispy library is
    unmaintained and breaks with current numpy."""
    low = name.lower()
    if low.endswith(".sxm") and raw.startswith(b":NANONIS_VERSION:"):
        end = raw.find(b":SCANIT_END:")
        start = raw.find(b"\x1a\x04", end)
        if end < 0 or start < 0:
            raise ValueError("Nanonis .sxm sem fim de cabeçalho")
        h = _sxm_header(raw[:end].decode("latin-1"))
        nx, ny = (int(v) for v in " ".join(h["scan_pixels"]).split()[:2])
        rx = float(" ".join(h.get("scan_range", ["0"])).split()[0])
        big = "MSBFIRST" in " ".join(h.get("scanit_type", ["MSBFIRST"]))
        rows = [r.split("\t") for r in h.get("data_info", []) if r.startswith("\t")]
        chans = [dict(zip(rows[0][1:], r[1:])) for r in rows[1:]]
        data = np.frombuffer(raw, ">f4" if big else "<f4", offset=start + 2)
        found, pos = Found(), 0
        up = " ".join(h.get("scan_dir", [""])).strip() == "up"
        bias = " ".join(h.get("bias", [""])).strip()
        for ch in chans:
            dirs = ["forward", "backward"] if ch.get("Direction", "both") == "both" else [ch.get("Direction", "forward")]
            for d in dirs:
                img = data[pos:pos + nx * ny].reshape(ny, nx).astype(float)
                pos += nx * ny
                if d == "backward":
                    img = img[:, ::-1]
                if up:
                    img = img[::-1]
                meta = {"format": "Nanonis .sxm", "title": f"{ch.get('Name', '?')} ({'ida' if d == 'forward' else 'volta'})",
                        "unit_z": ch.get("Unit", "")}
                if bias:
                    with contextlib.suppress(ValueError):
                        meta["bias_V"] = float(bias)
                if " ".join(h.get("rec_date", [""])).strip():
                    meta["date"] = " ".join(h["rec_date"]).strip()
                found.images.append(_image(img[None], size=rx / nx if rx else None, unit="m", meta=meta))
        if not found.images:
            raise ValueError("Nanonis .sxm sem canais")
        return found
    if low.endswith(".dat") and raw[:10] == b"Experiment":
        text = raw.decode("latin-1")
        head, _, table = text.partition("[DATA]")
        meta = {"format": "Nanonis"}
        for ln in head.splitlines():
            k, _, v = ln.partition("\t")
            if k in ("Experiment", "Date", "Bias Spectroscopy>Sweep Start (V)", "Bias Spectroscopy>Sweep End (V)") and v.strip():
                meta[k.lower().replace(" ", "_")[:40]] = v.strip().strip("\t")[:120]
        lines = [ln for ln in table.strip().splitlines() if ln.strip()]
        labels = lines[0].split("\t")
        vals = np.array([[float(x) for x in ln.split("\t")] for ln in lines[1:]])
        cols = []
        for i, lab in enumerate(labels):
            n, u = _split(lab)
            cols.append(Column(n, u, _floats(vals[:, i])))
        return Found(curves=[Parsed("nanonis", "spectrum", cols, meta, 0, [1] if len(cols) > 1 else [0])])
    raise NotMine


def _split(label: str) -> tuple[str, str]:
    if label.endswith(")") and "(" in label:
        n, u = label[:-1].rsplit("(", 1)
        return n.strip(), _unit(u)
    return label, ""


def read_gwyddion(raw: bytes, name: str) -> Found:
    if raw[:4] != b"GWYP":
        raise NotMine
    import gwyfile

    obj = gwyfile.load(io.BytesIO(raw)) if hasattr(gwyfile, "load") else None
    if obj is None:
        with _file(raw, name) as path:
            obj = gwyfile.load(path)
    found = Found()
    for title, f in gwyfile.util.get_datafields(obj).items():
        data = np.asarray(f.data, float)
        xreal = f.get("xreal")
        size = float(xreal) / data.shape[1] if xreal else None
        su = f.get("si_unit_xy")
        unit = _unit(su.get("unitstr") if hasattr(su, "get") else None) or "m"
        found.images.append(_image(data[None], size=size, unit=unit, meta={"format": "Gwyddion", "title": str(title)[:120]}))
    if not found.images:
        raise ValueError("Gwyddion sem canais de imagem")
    return found


# ---------------------------------------------------------------- BioLogic, OPUS, NeXus


def read_biologic(raw: bytes, name: str) -> Found:
    if not raw.startswith(b"BIO-LOGIC MODULAR FILE"):
        raise NotMine
    from galvani import BioLogic

    with _file(raw, name) as path, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        mpr = BioLogic.MPRfile(path)
    d = mpr.data
    internal = {"flags", "mode", "ox/red", "error", "control changes", "Ns changes", "counter inc.", "Ns"}
    names = [n for n in d.dtype.names if np.issubdtype(d.dtype[n], np.number) and n not in internal]
    step = max(1, math.ceil(len(d) * len(names) / 380_000))  # long runs: keep every n-th point (the app limit)
    cols = []
    for n in names:
        cname, unit = n.rsplit("/", 1) if "/" in n and not n.startswith("(") or n.startswith("(Q") and "/" in n else (n, "")
        cols.append(Column(cname.strip().strip("<>"), unit.strip(), _floats(d[n][::step])))
    find = lambda pre: next((i for i, n in enumerate(names) if n.startswith(pre)), None)  # noqa: E731
    it, ie, ii = find("time"), find("Ewe"), find("<I>") if find("<I>") is not None else find("I/")
    # voltammetry (the potential goes back and forth): current against potential; otherwise potential against time
    sweeps = 0
    if ie is not None:
        e = np.asarray(d[names[ie]], float)
        de = np.sign(np.diff(e[:: max(1, len(e) // 2000)]))
        sweeps = int(np.count_nonzero(np.diff(de[de != 0])))
    if ie is not None and ii is not None and sweeps >= 2:
        ix, iy = ie, [ii]
    else:
        ix, iy = (it or 0), [ie if ie is not None else (1 if len(names) > 1 else 0)]
    meta = {"format": "BioLogic EC-Lab .mpr", "points": len(d)}
    if step > 1:
        meta["kept_every"] = step
    p = Parsed("biologic", "electrochem", cols, meta, ix, iy)
    if step > 1:
        p.notes.append(f"{len(d)} pontos: guardei 1 a cada {step} para o gráfico (o arquivo original fica completo)")
    return Found(curves=[p])


def read_opus(raw: bytes, name: str) -> Found:
    if raw[:4] != b"\x0a\x0a\xfe\xfe":
        raise NotMine
    from brukeropus import read_opus as _read

    with _file(raw, name) as path, warnings.catch_warnings():
        warnings.simplefilter("ignore")
        f = _read(path)
    order = [("a", "Absorbância", ""), ("t", "Transmitância", ""), ("r", "Refletância", ""), ("sm", "Canal único (amostra)", ""),
             ("rf", "Canal único (referência)", "")]
    for key, label, unit in order:
        b = getattr(f, key, None)
        if b is None or not hasattr(b, "y"):
            continue
        x = np.asarray(b.x, float)
        meta = {"format": "Bruker OPUS"}
        p = f.params if hasattr(f, "params") else None
        for attr, k in (("ins", "instrument"), ("res", "resolution_cm"), ("nss", "scans"), ("snm", "sample")):
            v = getattr(p, attr, None) if p is not None else None
            if v not in (None, ""):
                meta[k] = v if isinstance(v, (int, float)) else str(v)[:120]
        return Found(curves=[_curves(x, np.asarray(b.y, float)[None], "Número de onda", "cm⁻¹", label, unit, "opus", "spectrum", meta)])
    raise ValueError("OPUS sem espectro de absorbância, transmitância ou canal único")


def read_nexus(raw: bytes, name: str) -> Found:
    if raw[:8] != b"\x89HDF\r\n\x1a\n":
        raise NotMine
    import h5py

    found = Found()
    with h5py.File(io.BytesIO(raw), "r") as f:
        groups = []
        f.visititems(lambda n, o: groups.append((n, o)) if isinstance(o, h5py.Group) and _attr(o, "NX_class") == "NXdata" else None)
        for gname, g in groups[:12]:
            sig = _attr(g, "signal")
            if not sig or sig not in g:
                continue
            data = np.asarray(g[sig][()], float)
            axes = _attr(g, "axes")
            axes = [axes] if isinstance(axes, str) else list(axes or [])
            meta = {"format": "NeXus", "title": gname[:120]}
            if data.ndim == 1:
                ax = axes[0] if axes and axes[0] in g else None
                x = np.asarray(g[ax][()], float) if ax else np.arange(data.size, dtype=float)
                found.curves.append(_curves(x, data[None], ax or "índice", _unit(_attr(g[ax], "units")) if ax else "",
                                            sig, _unit(_attr(g[sig], "units")), "nexus", "spectrum", meta))
            elif data.ndim >= 2:
                h, w = data.shape[-2:]
                found.images.append(_image(data.reshape(-1, h, w), meta=meta))
    if not found.curves and not found.images:
        raise ValueError("HDF5 sem grupo NXdata (NeXus) com sinal")
    return found


def _attr(o, key):
    v = o.attrs.get(key)
    if isinstance(v, bytes):
        return v.decode()
    if isinstance(v, np.ndarray):
        return [x.decode() if isinstance(x, bytes) else str(x) for x in v]
    return v


# ---------------------------------------------------------------- ordinary pictures (Pillow)

PICTURE_EXT = (".png", ".jpg", ".jpeg", ".jpe", ".bmp", ".dib", ".gif", ".webp", ".pgm", ".ppm", ".pbm", ".pcx", ".msp", ".xbm", ".spi")


def read_picture(raw: bytes, name: str) -> Found:
    """Photos (sample, set-up, optical microscope): kept in colour; grey pictures as values."""
    if not name.lower().endswith(PICTURE_EXT):
        raise NotMine
    from PIL import Image as Pil

    try:
        im = Pil.open(io.BytesIO(raw))
        im.load()
    except Exception:  # noqa: BLE001 — not a picture after all: let the other readers try
        raise NotMine from None
    meta = {"format": im.format or "imagem"}
    if im.mode in ("L", "I", "I;16", "F"):
        return Found(images=[_image(np.asarray(im, float)[None], meta=meta)])
    rgb = np.asarray(im.convert("RGB"), np.uint8)
    return Found(images=[_image(rgb[None], meta=meta | {"colour": True}, rgb=True)])


# ---------------------------------------------------------------- registry

RSCIIO_DESC = ("Microscopia e espectroscopia (RosettaSciIO): Gatan DM3/DM4, Velox .emd, TIA .ser, Bruker .bcf/.spx, JEOL, "
               "EDAX, MRC, TIFF com metadados (FEI/Thermo, Zeiss, Olympus, ImageJ), Renishaw .wdf (espectros, linhas, mapas e "
               "foto), Horiba LabSpec .xml, TriVista, DigitalSurf, PNG/JPEG")
LIBRARIES = [
    (read_picture, PICTURE_EXT, "Fotos PNG, JPEG, BMP, GIF, WebP (Pillow): em cores"),
    (read_fits, (".fits", ".fit", ".fts", ".fz"), "FITS (astropy): imagens, cubos, tabelas e espectros"),
    (read_fabio, FABIO_EXT, "Imagens de detectores de raios X (fabio): CBF, EDF, Bruker .gfrm/.sfrm, MAR, MarCCD"),
    (read_nanonis, (".sxm", ".dat"), "Nanonis: imagens .sxm e espectroscopia .dat"),
    (read_gwyddion, (".gwy",), "Gwyddion .gwy (gwyfile): canais de AFM/STM"),
    (read_biologic, (".mpr",), "BioLogic EC-Lab .mpr (galvani): eletroquímica"),
    (read_opus, (".0", ".1", ".2", ".3", ".4", ".5", ".6", ".7", ".8", ".9"), "Bruker OPUS (brukeropus): FTIR"),
    (read_nexus, (".nxs", ".h5", ".hdf5", ".hdf", ".nx5"), "NeXus / HDF5 (h5py): grupos NXdata"),
]


def rsciio_extensions() -> tuple[str, ...]:
    global RSCIIO_EXT
    if RSCIIO_EXT is None:
        RSCIIO_EXT = _rsciio_plugins()
    return tuple("." + e for e in RSCIIO_EXT) + (".xml", ".spc")


def read_any(raw: bytes, name: str) -> Found:
    """The first library that takes the file."""
    low = name.lower()
    for fn, ext, _ in LIBRARIES:
        if low.endswith(ext):
            try:
                return fn(raw, name)
            except NotMine:
                continue
    return read_rsciio(raw, name)

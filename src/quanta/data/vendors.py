"""Instrument vendor formats (pure Python): Bruker XRD (.raw, .uxd), XPS (VAMAS, SPECS .xy), Raman/IR/UV-Vis
(Galactic .spc, Renishaw .wdf, Bruker OPUS) and FITS.

Each reader returns one Parsed, or a list of Parsed when the file holds several independent curves (XPS regions,
SPC files with their own x axis): those become one dataset each.
"""

import re
import struct

from .readers import Column, NotMine, Parsed, decode

ANODE_WL = {"Cu": 1.5406, "Co": 1.78897, "Mo": 0.70932, "Fe": 1.93604, "Cr": 2.28970, "Ag": 0.55941, "W": 0.20901}


def _cstr(b: bytes) -> str:
    return b.split(b"\0", 1)[0].decode("latin-1").strip()


# ---------------------------------------------------------------- Bruker XRD


def read_bruker_raw(raw: bytes, name: str) -> Parsed:
    """Bruker DIFFRAC .raw. Version 3 ("RAW1.01", DIFFRAC plus) is read; v1/v2/v4 are reported."""
    if raw[:7] == b"RAW1.01":
        return _raw_v3(raw)
    if raw[:4] in (b"RAW ", b"RAW2") or raw[:4] == b"RAW4":
        raise ValueError(f"Bruker .raw versão {raw[:4].decode('latin-1').strip()} ainda não é lida: exporte em .uxd, "
                         ".brml ou .xy pelo DIFFRAC (ou envie o arquivo para incluirmos o formato)")
    raise NotMine


def _raw_v3(b: bytes) -> Parsed:
    nranges = struct.unpack_from("<I", b, 12)[0]
    meta = {"format": "Bruker RAW v3", "date": _cstr(b[16:26]), "time": _cstr(b[26:36]), "user": _cstr(b[36:108]),
            "sample": _cstr(b[326:386]), "comment": _cstr(b[386:546])}
    anode = _cstr(b[608:612])
    a1, a2, ratio = struct.unpack_from("<d", b, 624)[0], struct.unpack_from("<d", b, 632)[0], struct.unpack_from("<d", b, 648)[0]
    if anode:
        meta["anode"] = anode
    if 0.1 < a1 < 3:
        meta["wavelength_A"] = round(a1, 6)
        meta["wavelength_ka2_A"] = round(a2, 6)
        meta["ka2_ratio"] = round(ratio, 4)
    meta = {k: v for k, v in meta.items() if v not in ("", None)}
    off = 712
    ranges = []
    for r in range(nranges):
        hl, n = struct.unpack_from("<II", b, off)
        if hl != 304 or off + hl > len(b):
            raise ValueError(f"faixa {r + 1} do .raw com cabeçalho inesperado")
        start = struct.unpack_from("<d", b, off + 16)[0]
        step = struct.unpack_from("<d", b, off + 176)[0]
        steptime = struct.unpack_from("<f", b, off + 192)[0]
        sup = struct.unpack_from("<I", b, off + 256)[0]
        d = off + hl + sup
        if d + 4 * n > len(b):
            raise ValueError("arquivo .raw cortado")
        ys = list(struct.unpack_from(f"<{n}f", b, d))
        ranges.append((start, step, steptime, ys))
        off = d + 4 * n
    if not ranges:
        raise ValueError(".raw sem faixas de medida")
    meta["ranges"] = len(ranges)
    meta["step_time_s"] = round(ranges[0][2], 4)
    notes = []
    if len(ranges) == 1:
        start, step, _, ys = ranges[0]
        cols = [Column("2θ", "°", [round(start + i * step, 6) for i in range(len(ys))]), Column("Intensidade", "contagens", ys)]
        return Parsed("bruker_raw", "xrd", cols, meta, 0, [1])
    # several ranges: one 2θ axis with the points of every range, intensity per range (gaps elsewhere)
    xs = sorted({round(s + i * st, 6) for s, st, _, ys in ranges for i in range(len(ys))})
    idx = {x: i for i, x in enumerate(xs)}
    cols = [Column("2θ", "°", xs)]
    for k, (s, st, _, ys) in enumerate(ranges):
        v = [None] * len(xs)
        for i, y in enumerate(ys):
            v[idx[round(s + i * st, 6)]] = y
        cols.append(Column(f"Faixa {k + 1}", "contagens", v))
    notes.append(f"{len(ranges)} faixas de medida (cada uma com seu passo e tempo), uma curva por faixa")
    return Parsed("bruker_raw", "xrd", cols, meta, 0, list(range(1, len(cols))), notes=notes)


def read_uxd(raw: bytes, name: str) -> Parsed:
    """Bruker/Siemens .uxd text export: _KEY=value lines, then the counts (one or two columns) per range."""
    text = decode(raw)
    if not re.search(r"^_(FILEVERSION|START|STEPSIZE|2THETACOUNTS|COUNTS)\b", text, re.M):
        raise NotMine
    meta, ranges, cur = {}, [], None
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        m = re.match(r"_(\w+)\s*=\s*'?(.*?)'?\s*$", s)
        if m:
            k, v = m.group(1).upper(), m.group(2)
            if k == "START":
                cur = {"start": float(v), "step": None, "xs": [], "ys": []}
                ranges.append(cur)
            elif k == "STEPSIZE" and cur is not None:
                cur["step"] = float(v)
            elif k in ("SAMPLE", "ANODE", "DATEMEASURED", "USER", "SITE"):
                meta[k.lower()] = v
            elif k == "WL1":
                meta["wavelength_A"] = float(v)
            continue
        if s.startswith("_"):  # _2THETACOUNTS (2θ and counts) / _COUNTS (counts only, several per line)
            if cur is not None:
                cur["pairs"] = "THETA" in s.upper()
            continue
        nums = s.replace(",", " ").split()
        try:
            vals = [float(x) for x in nums]
        except ValueError:
            continue
        if cur is None:
            continue
        if cur.get("pairs", cur["step"] is None) and len(vals) >= 2:
            cur["xs"].append(vals[0])
            cur["ys"].append(vals[1])
        else:
            for y in vals:
                cur["xs"].append(round(cur["start"] + len(cur["ys"]) * (cur["step"] or 0), 6))
                cur["ys"].append(y)
    ranges = [r for r in ranges if r["ys"]]
    if not ranges:
        raise NotMine
    meta["ranges"] = len(ranges)
    xs = [x for r in ranges for x in r["xs"]]
    ys = [y for r in ranges for y in r["ys"]]
    return Parsed("bruker_uxd", "xrd", [Column("2θ", "°", xs), Column("Intensidade", "contagens", ys)], meta, 0, [1])


# ---------------------------------------------------------------- XPS: VAMAS (ISO 14976)

_SPUTTER_TECH = {"FABMS", "FABMS ENERGY SPEC", "ISS", "SIMS", "SIMS ENERGY SPEC", "SNMS", "SNMS ENERGY SPEC"}


def read_vamas(raw: bytes, name: str) -> list[Parsed]:
    """VAMAS .vms: one dataset per block (region: survey, C 1s, O 1s…), binding energy axis for XPS."""
    text = decode(raw)
    if not text.startswith("VAMAS Surface Chemical Analysis Standard Data Transfer Format"):
        raise NotMine
    lines = [ln.rstrip("\r") for ln in text.split("\n")]
    pos = 0

    def nxt() -> str:
        nonlocal pos
        if pos >= len(lines):
            raise ValueError("arquivo VAMAS terminou antes do esperado")
        pos += 1
        return lines[pos - 1].strip()

    nxt()  # format identifier
    head = {"institution": nxt(), "instrument": nxt(), "operator": nxt(), "experiment": nxt()}
    for _ in range(int(nxt())):
        nxt()
    mode, scan = nxt(), nxt()
    if mode in ("MAP", "MAPDP", "NORM", "SDP"):
        nxt()  # number of spectral regions
    if mode in ("MAP", "MAPDP"):
        nxt(), nxt(), nxt()
    nvar = int(nxt())
    for _ in range(nvar):
        nxt(), nxt()
    incl = int(nxt())
    if incl != 0:
        raise ValueError("VAMAS com lista de inclusão de parâmetros ainda não é lido (raro; envie o arquivo para incluirmos)")
    for _ in range(int(nxt())):  # manually entered items
        nxt()
    fut_exp, fut_blk = int(nxt()), int(nxt())
    for _ in range(fut_exp):
        nxt()
    nblocks = int(nxt())
    out = []
    for _ in range(nblocks):
        blk = {"block": nxt(), "sample": nxt()}
        y, mo, d, hh, mi, ss = (nxt() for _ in range(6))
        nxt()  # hours ahead of GMT
        blk["date"] = f"{int(y):04d}-{int(mo):02d}-{int(d):02d} {int(hh):02d}:{int(mi):02d}:{int(ss):02d}"
        comment = [nxt() for _ in range(int(nxt()))]
        tech = nxt()
        if mode in ("MAP", "MAPDP"):
            nxt(), nxt()
        for _ in range(nvar):
            nxt()
        blk["source"] = nxt()
        if mode in ("MAPDP", "MAPSVDP", "SDP", "SDPSV") or tech.upper() in _SPUTTER_TECH:
            nxt(), nxt(), nxt()
        hv = float(nxt())
        nxt()  # source strength
        nxt(), nxt()  # beam width x, y
        if mode in ("MAP", "MAPDP", "MAPSV", "MAPSVDP", "SEM"):
            nxt(), nxt()
        if mode in ("MAPSV", "MAPSVDP", "SEM"):
            for _ in range(6):
                nxt()
        nxt(), nxt()  # polar angle, azimuth of incidence
        blk["analyser_mode"] = nxt()
        blk["pass_energy"] = float(nxt())
        if tech.upper() == "AES DIFF":
            nxt()
        nxt()  # lens magnification
        wf = float(nxt())
        nxt()  # target bias
        nxt(), nxt(), nxt(), nxt()  # analysis width x, y; take-off polar, azimuth
        species, transition = nxt(), nxt()
        nxt()  # charge of detected particle
        if scan != "REGULAR":
            raise ValueError("VAMAS com eixo irregular ainda não é lido")
        xlabel, xunit, x0, dx = nxt(), nxt(), float(nxt()), float(nxt())
        ncv = int(nxt())
        cvs = [(nxt(), nxt()) for _ in range(ncv)]
        nxt()  # signal mode
        dwell = float(nxt())
        scans = int(float(nxt()))
        nxt()  # signal time correction
        if mode in ("MAPDP", "MAPSVDP", "SDP", "SDPSV"):
            for _ in range(7):
                nxt()
        nxt(), nxt(), nxt()  # sample tilt, tilt azimuth, rotation
        extra = {}
        for _ in range(int(nxt())):
            lab, unit, val = nxt(), nxt(), nxt()
            extra[lab] = f"{val} {unit}".strip()
        for _ in range(fut_blk):
            nxt()
        nord = int(nxt())
        for _ in range(ncv):
            nxt(), nxt()
        vals = [float(nxt()) for _ in range(nord)]
        npts = nord // max(ncv, 1)
        region = f"{species} {transition}".strip() or blk["block"]
        kin = [x0 + i * dx for i in range(npts)]
        cols = []
        meta = {"format": "VAMAS", "technique": tech, "region": region, "block": blk["block"], "sample": blk["sample"],
                "date": blk["date"], "source": blk["source"], "source_energy_eV": hv, "pass_energy_eV": blk["pass_energy"],
                "analyser_mode": blk["analyser_mode"], "work_function_eV": wf, "dwell_s": dwell, "scans": scans,
                "instrument": head["instrument"]}
        meta.update({k: v for k, v in extra.items() if len(meta) < 40})
        if comment:
            meta["comment"] = " ".join(comment)[:500]
        is_ke = "kinetic" in xlabel.lower()
        if tech.upper().startswith("XPS") and is_ke and hv > 0:
            # binding energy = hν − KE: the kinetic energy written by the instrument is already referred to the Fermi
            # level (checked on a Kratos file: Au 4f7/2 at 84.0 eV, C 1s at 284.9 eV; subtracting φ again shifts
            # everything by |φ|)
            cols.append(Column("Energia de ligação", "eV", [round(hv - k, 4) for k in kin]))
            cols.append(Column("Energia cinética", xunit or "eV", [round(k, 4) for k in kin]))
        else:
            cols.append(Column(xlabel or "x", xunit, [round(k, 6) for k in kin]))
        first_y = len(cols)
        for j, (lab, unit) in enumerate(cvs):
            ys = vals[j::ncv][:npts]
            if j == 0 and dwell > 0 and scans > 0 and unit.lower() in ("d", "counts", "c", "count"):
                lab, unit, ys = "Intensidade", "contagens/s", [v / (dwell * scans) for v in ys]
            elif lab.lower() == "transmission":
                lab = "Transmissão"
            cols.append(Column(lab or "Intensidade", "" if unit == "d" else unit, ys))
        ycols = [first_y]
        p = Parsed("vamas", "spectrum", cols, meta, 0, ycols)
        p.meta["title"] = region
        out.append(p)
    if not out:
        raise ValueError("VAMAS sem blocos")
    return out


# ---------------------------------------------------------------- XPS: SPECS SpecsLab .xy export


def read_specs_xy(raw: bytes, name: str) -> list[Parsed]:
    """SpecsLab2/Prodigy .xy: '# Region:' blocks with their own photon energy; one dataset per region (and cycle)."""
    text = decode(raw)
    if "SpecsLab" not in text[:400] and "Prodigy" not in text[:400] and "# Region:" not in text[:4000]:
        raise NotMine
    out, hdr, axis, cur = [], {}, "kinetic", None

    def close():
        if cur and cur["rows"]:
            out.append(_specs_region(cur, len(out)))

    for line in text.splitlines():
        if line.startswith("#"):
            body = line[1:].strip()
            m = re.match(r"values in (\w+) energy", body)
            if m:
                axis = m.group(1).lower()
                continue
            m = re.match(r"([^:]+):\s*(.*)$", body)
            if not m:
                continue
            k, v = m.group(1).strip(), m.group(2).strip()
            if k == "Region":
                close()
                hdr = {"Region": v, "axis": axis}
                cur = None
            elif k.startswith("Cycle"):
                close()
                cur = {"hdr": dict(hdr), "cycle": body, "rows": [], "labels": []}
            elif k == "ColumnLabels" and cur is not None:
                cur["labels"] = v.split()
            elif cur is None and k in ("Group", "Acquisition Date", "Analysis Method", "Analyzer", "Scan Mode", "Number of Scans",
                                       "Dwell Time", "Excitation Energy", "Kinetic Energy", "Pass Energy", "Eff. Workfunction", "Source"):
                hdr[k] = v
            continue
        if cur is None or not line.strip():
            continue
        try:
            cur["rows"].append([float(x) for x in line.split()])
        except ValueError:
            pass
    close()
    if not out:
        raise NotMine
    regions = [p.meta["region"] for p in out]
    for p in out:  # several cycles of one region: tell them apart
        if regions.count(p.meta["region"]) > 1:
            p.meta["title"] = f"{p.meta['region']} ({p.meta['cycle']})"
    return out


def _specs_region(cur, k) -> Parsed:
    h = cur["hdr"]
    rows = [r for r in cur["rows"] if len(r) >= 2]
    x = [r[0] for r in rows]
    hv = float(h.get("Excitation Energy", "0") or 0)
    mode = h.get("Scan Mode", "")
    labels = cur["labels"] or ["energy", "counts/s"]
    meta = {"format": "SPECS .xy", "region": h.get("Region", f"região {k + 1}"), "cycle": cur["cycle"], "scan_mode": mode,
            "technique": h.get("Analysis Method", ""), "source_energy_eV": hv, "pass_energy_eV": h.get("Pass Energy"),
            "date": h.get("Acquisition Date", ""), "group": h.get("Group", ""), "work_function_eV": h.get("Eff. Workfunction")}
    meta = {a: b for a, b in meta.items() if b not in ("", None)}
    cols = []
    if mode in ("ConstantFinalState", "ConstantInitialState") or "XAS" in h.get("Region", "") and h["axis"] == "photon":
        cols.append(Column("Energia do fóton", "eV", x))
    elif h["axis"] == "kinetic" and hv > 0:
        # BE = hν − KE (same convention checked on real files: Si 2p at 99.4 eV)
        cols.append(Column("Energia de ligação", "eV", [round(hv - v, 4) for v in x]))
        cols.append(Column("Energia cinética", "eV", x))
    elif h["axis"] == "binding":
        cols.append(Column("Energia de ligação", "eV", x))
    else:
        cols.append(Column("Energia", "eV", x))
    first = len(cols)
    for j in range(1, max(len(r) for r in rows)):
        lab = labels[j] if j < len(labels) else f"coluna {j + 1}"
        if lab == "scaling" and all(r[j] == 1 for r in rows if len(r) > j):
            continue
        name, unit = ("Intensidade", "contagens/s") if lab == "counts/s" else (lab, "")
        cols.append(Column(name, unit, [r[j] if len(r) > j else None for r in rows]))
    p = Parsed("specs_xy", "spectrum", cols, meta, 0, [first])
    p.meta["title"] = meta["region"]
    return p


# ---------------------------------------------------------------- Galactic/Thermo GRAMS .spc

SPC_X = {0: ("x", ""), 1: ("Número de onda", "cm⁻¹"), 2: ("Comprimento de onda", "µm"), 3: ("Comprimento de onda", "nm"),
         4: ("Tempo", "s"), 5: ("Tempo", "min"), 6: ("Frequência", "Hz"), 7: ("Frequência", "kHz"), 8: ("Frequência", "MHz"),
         9: ("m/z", ""), 10: ("Deslocamento químico", "ppm"), 11: ("Tempo", "dias"), 12: ("Tempo", "anos"),
         13: ("Deslocamento Raman", "cm⁻¹"), 14: ("Energia", "eV"), 16: ("Diodo", ""), 17: ("Canal", ""), 18: ("Ângulo", "°"),
         19: ("Temperatura", "°F"), 20: ("Temperatura", "°C"), 21: ("Temperatura", "K"), 22: ("Ponto", ""), 23: ("Tempo", "ms"),
         24: ("Tempo", "µs"), 25: ("Tempo", "ns"), 26: ("Frequência", "GHz"), 27: ("Comprimento", "cm"), 28: ("Comprimento", "m"),
         29: ("Comprimento", "mm"), 30: ("Tempo", "h")}
SPC_Y = {0: ("Intensidade", ""), 1: ("Interferograma", ""), 2: ("Absorbância", ""), 3: ("Kubelka-Munk", ""), 4: ("Contagens", ""),
         5: ("Tensão", "V"), 6: ("Ângulo", "°"), 7: ("Corrente", "mA"), 8: ("Comprimento", "mm"), 9: ("Tensão", "mV"),
         10: ("log(1/R)", ""), 11: ("Porcentagem", "%"), 12: ("Intensidade", ""), 13: ("Intensidade relativa", ""),
         14: ("Energia", ""), 16: ("Decibel", "dB"), 19: ("Temperatura", "°F"), 20: ("Temperatura", "°C"), 21: ("Temperatura", "K"),
         22: ("Índice de refração", ""), 23: ("Coeficiente de extinção", ""), 24: ("Parte real", ""), 25: ("Parte imaginária", ""),
         128: ("Transmitância", ""), 129: ("Refletância", ""), 130: ("Feixe único", ""), 131: ("Emissão", "")}
SPC_KIND = {1: "spectrum", 2: "spectrum", 3: "spectrum", 13: "spectrum", 14: "spectrum"}
MAX_SUBFILES = 10


def _spc_y(b, off, n, exp, prec16):
    if exp == -128:
        return list(struct.unpack_from(f"<{n}f", b, off)), off + 4 * n
    if prec16:
        v = struct.unpack_from(f"<{n}h", b, off)
        return [x * 2.0 ** (exp - 16) for x in v], off + 2 * n
    v = struct.unpack_from(f"<{n}i", b, off)
    return [x * 2.0 ** (exp - 32) for x in v], off + 4 * n


def read_spc(raw: bytes, name: str):
    b = raw
    if len(b) < 512 or b[1] not in (0x4B, 0x4C, 0x4D):
        raise NotMine
    if b[1] == 0x4D:
        raise ValueError("SPC no formato antigo (anterior a 1996) ainda não é lido: salve de novo no GRAMS/OMNIC")
    if b[1] == 0x4C:
        raise ValueError("SPC big-endian (0x4C) ainda não é lido")
    h = struct.unpack_from("<BBBbIddIBBBBI9s9sH32s130s30sIIBBHf48sfIfB", b, 0)
    flags, exp, npts, first, last, nsub, xt, yt = h[0], h[3], h[4], h[5], h[6], h[7], h[8], h[9]
    prec16, multi, xyxy, xvals, talabs = flags & 1, flags & 4, flags & 64, flags & 128, flags & 32
    xl, xu = SPC_X.get(xt, ("x", ""))
    yl, yu = SPC_Y.get(yt, ("Intensidade", ""))
    if talabs:
        labs = [s.decode("latin-1").strip() for s in h[18].split(b"\0")]
        if labs and labs[0]:
            xl, xu = labs[0], ""
        if len(labs) > 1 and labs[1]:
            yl, yu = labs[1], ""
    meta = {"format": "SPC (Galactic/Thermo GRAMS)", "comment": _cstr(h[17]), "source": _cstr(h[14]),
            "resolution": _cstr(h[13]), "subfiles": max(nsub, 1)}
    if h[25]:
        meta["method"] = _cstr(h[25])
    flog = h[19]
    if flog and flog + 64 < len(b):  # log block: 64-byte header, then text "key=value" lines
        sz, txt_off = struct.unpack_from("<II", b, flog)[0], struct.unpack_from("<I", b, flog + 8)[0]
        txt = b[flog + txt_off: flog + sz].split(b"\0")[0].decode("latin-1", "replace")
        for ln in txt.splitlines()[:30]:
            if "=" in ln:
                k, v = ln.split("=", 1)
                if k.strip() and len(meta) < 40:
                    meta[k.strip()[:40]] = v.strip()[:200]
    meta = {k: v for k, v in meta.items() if v not in ("", None)}
    off = 512
    x = None
    if not xyxy:
        if xvals:
            x = list(struct.unpack_from(f"<{npts}f", b, off))
            off += 4 * npts
        else:
            x = [first + (last - first) * i / (npts - 1) for i in range(npts)] if npts > 1 else [first]
    curves = []
    for k in range(max(nsub, 1)):
        if off + 32 > len(b):
            break
        sh = struct.unpack_from("<BbHfffIIf4s", b, off)
        subexp, z, n = sh[1], sh[3], (sh[6] if xyxy else npts)
        off += 32
        e = subexp if (multi or exp == 0) and subexp != 0 or subexp == -128 else exp
        if xyxy:
            xs = list(struct.unpack_from(f"<{n}f", b, off))
            off += 4 * n
        else:
            xs = x
        ys, off = _spc_y(b, off, n, e, prec16)
        curves.append((z, xs, ys))
    if not curves:
        raise ValueError("SPC sem dados")
    kind = SPC_KIND.get(xt, "spectrum")
    if not xyxy:
        cols = [Column(xl, xu, [round(v, 6) for v in x])]
        for i, (z, _, ys) in enumerate(curves):
            cols.append(Column(yl if len(curves) == 1 else f"{yl} {i + 1}", yu, ys))
        notes = [f"{len(curves)} espectros com o mesmo eixo x"] if len(curves) > 1 else []
        return Parsed("spc", kind, cols, meta, 0, list(range(1, min(len(cols), 9))), notes=notes)
    out = []
    for i, (z, xs, ys) in enumerate(curves[:MAX_SUBFILES]):
        p = Parsed("spc", kind, [Column(xl, xu, xs), Column(yl, yu, ys)], dict(meta), 0, [1])
        p.meta["title"] = f"{i + 1} (z = {z:g})"
        if len(curves) > MAX_SUBFILES and i == 0:
            p.notes.append(f"o arquivo tem {len(curves)} espectros com eixos próprios; só os {MAX_SUBFILES} primeiros foram lidos")
        out.append(p)
    return out


# ---------------------------------------------------------------- Renishaw WiRE .wdf

WDF_UNITS = {0: ("x", ""), 1: ("Deslocamento Raman", "cm⁻¹"), 2: ("Número de onda", "cm⁻¹"), 3: ("Comprimento de onda", "nm"),
             4: ("Energia", "eV"), 5: ("Comprimento de onda", "µm"), 6: ("Contagens", ""), 12: ("Tempo", "s"),
             16: ("Pixel", ""), 19: ("Ângulo", "°"), 21: ("Temperatura", "°C"), 10: ("Temperatura", "K")}
MAX_WDF_CURVES = 8


def read_wdf(raw: bytes, name: str) -> Parsed:
    b = raw
    if b[:4] != b"WDF1":
        raise NotMine
    pps, _, count, accum, _, xlen = struct.unpack_from("<IQQIII", b, 60)
    blocks = {}
    off = 0
    while off + 16 <= len(b):
        nm, sz = b[off:off + 4].decode("latin-1"), struct.unpack_from("<Q", b, off + 8)[0]
        if sz < 16:
            break
        blocks.setdefault(nm, (off, sz))
        off += sz
    if "DATA" not in blocks or "XLST" not in blocks:
        raise ValueError("WDF sem o bloco de dados ou o eixo x")
    d0, dsz = blocks["DATA"]
    n = min(count, (dsz - 16) // (4 * pps)) if pps else 0
    if n < 1:
        raise ValueError("WDF sem espectros")
    x0, _ = blocks["XLST"]
    _, xunit = struct.unpack_from("<II", b, x0 + 16)
    xs = list(struct.unpack_from(f"<{xlen}f", b, x0 + 24))
    spectra = [list(struct.unpack_from(f"<{pps}f", b, d0 + 16 + 4 * pps * i)) for i in range(n)]
    xl, xu = WDF_UNITS.get(xunit, ("x", ""))
    laser = struct.unpack_from("<f", b, 0x9C)[0]
    meta = {"format": "Renishaw WiRE (.wdf)", "spectra": n, "accumulations": accum,
            "application": _cstr(b[96:120]) or None}
    if laser > 0:
        meta["laser_nm"] = round(1e7 / laser, 2)
    if "TEXT" in blocks:
        t0, tsz = blocks["TEXT"]
        meta["text"] = b[t0 + 16: t0 + tsz].split(b"\0")[0].decode("utf-8", "replace").strip()[:500]
    meta = {k: v for k, v in meta.items() if v not in ("", None)}
    cols = [Column(xl, xu, [round(v, 5) for v in xs])]
    notes = []
    if n == 1:
        cols.append(Column("Intensidade", "contagens", spectra[0]))
        y = [1]
    else:
        mean = [sum(s[j] for s in spectra) / n for j in range(pps)]
        cols.append(Column("Média", "contagens", mean))
        for i in range(min(n, MAX_WDF_CURVES)):
            cols.append(Column(f"Espectro {i + 1}", "contagens", spectra[i]))
        y = [1]
        notes.append(f"{n} espectros (mapa, linha ou série): mostrando a média"
                     + (f" e os {MAX_WDF_CURVES} primeiros" if n > MAX_WDF_CURVES else " e cada espectro") +
                     "; o mapa como imagem ainda não é mostrado")
    return Parsed("wdf", "spectrum", cols, meta, 0, y, notes=notes)


# ---------------------------------------------------------------- Bruker OPUS (FTIR)

OPUS_TYPE = {1: "Sc", 2: "Ig", 3: "Ph", 4: "AB", 5: "TR", 6: "KM", 7: "TR", 8: "GC", 10: "RAM", 11: "EMI", 12: "RFL",
             13: "LRF", 14: "ATR", 15: "PAS"}
OPUS_Y = {"AB": ("Absorbância", ""), "TR": ("Transmitância", ""), "KM": ("Kubelka-Munk", ""), "RAM": ("Intensidade Raman", ""),
          "EMI": ("Emissão", ""), "RFL": ("Refletância", ""), "LRF": ("log(1/R)", ""), "ATR": ("ATR", ""), "PAS": ("Fotoacústico", "")}
OPUS_X = {"WN": ("Número de onda", "cm⁻¹"), "MI": ("Comprimento de onda", "µm"), "LGW": ("log(número de onda)", ""),
          "MIN": ("Tempo", "min"), "PNT": ("Ponto", ""), "NM": ("Comprimento de onda", "nm")}


def _opus_params(b, off, end) -> dict:
    out = {}
    while off + 8 <= end:
        name = b[off:off + 3].decode("latin-1")
        if name == "END" or not name.strip("\0"):
            break
        typ, size = struct.unpack_from("<HH", b, off + 4)
        v = b[off + 8: off + 8 + 2 * size]
        if typ == 0:
            val = struct.unpack_from("<i", v)[0] if len(v) >= 4 else None
        elif typ == 1:
            val = struct.unpack_from("<d", v)[0] if len(v) >= 8 else None
        else:
            val = _cstr(v)
        out[name] = val
        off += 8 + 2 * size
    return out


def read_opus(raw: bytes, name: str) -> Parsed:
    b = raw
    if b[:4] != b"\x0a\x0a\xfe\xfe":
        raise NotMine
    blocks = []
    for i in range(24, min(504, len(b)), 12):
        t = b[i:i + 4]
        ln, off = struct.unpack_from("<II", b, i + 4)
        if off == 0:
            break
        blocks.append((t[0], t[1], t[2], 4 * ln, off))
    params, status, data = {}, {}, {}
    for b0, b1, b2, ln, off in blocks:
        if off + ln > len(b) or b2:
            continue
        if b0 & 16 and b1:  # data status block of a data block
            status[(b0 - 16, b1)] = _opus_params(b, off, off + ln)
        elif b0 & 3 == 3 and b1 and not b0 & 32:  # data block (real)
            data[(b0, b1)] = (off, ln)
        elif b0 >= 32:
            params.update({k: v for k, v in _opus_params(b, off, off + ln).items() if k not in params})
    curves = {}
    for key, (off, ln) in data.items():
        st = status.get(key)
        if not st or not st.get("NPT"):
            continue
        n = int(st["NPT"])
        if 4 * n > ln:
            continue
        typ = OPUS_TYPE.get(key[1] >> 2, "?")
        chan = {1: "amostra", 2: "referência"}.get(key[0] >> 2, "")
        ys = [v * (st.get("CSF") or 1.0) for v in struct.unpack_from(f"<{n}f", b, off)]
        f, l = st.get("FXV", 0.0), st.get("LXV", 0.0)
        xs = [f + (l - f) * i / (n - 1) for i in range(n)] if n > 1 else [f]
        curves[(typ, chan)] = (xs, ys, st.get("DXU", "WN"))
    if not curves:
        raise ValueError("OPUS sem espectro legível")
    # main curve: the processed spectrum (absorbance, transmittance…), else the sample single channel
    order = sorted(curves, key=lambda k: (k[0] not in OPUS_Y, k[0] == "Ig", k[0] == "Ph", k[1] != "amostra"))
    main = order[0]
    xs, ys, dxu = curves[main]
    xl, xu = OPUS_X.get(dxu, ("x", dxu))
    yl, yu = OPUS_Y.get(main[0], ("Canal único" + (f" ({main[1]})" if main[1] else ""), ""))
    cols = [Column(xl, xu, [round(v, 5) for v in xs]), Column(yl, yu, ys)]
    for k in order[1:]:  # other spectra on the same axis (sample and reference single channels)
        x2, y2, _ = curves[k]
        if k[0] in ("Ig", "Ph") or len(x2) != len(xs) or abs(x2[0] - xs[0]) > 1e-6:
            continue
        cols.append(Column(OPUS_Y.get(k[0], ("Canal único",))[0] + (f" ({k[1]})" if k[1] else ""), "", y2))
    meta = {"format": "Bruker OPUS", "spectrum": main[0] + (f" {main[1]}" if main[1] else ""),
            "blocks": ", ".join(sorted(f"{t}{' ' + c if c else ''}" for t, c in curves))}
    for k, label in (("SNM", "sample"), ("INS", "instrument"), ("DAT", "date"), ("TIM", "time"), ("RES", "resolution_cm"),
                     ("NSS", "scans"), ("BMS", "beamsplitter"), ("SRC", "source"), ("DTC", "detector"), ("APF", "apodization"),
                     ("LWN", "laser_wavenumber")):
        if params.get(k) not in (None, ""):
            meta[label] = params[k]
    return Parsed("opus", "spectrum", cols, meta, 0, [1])


# ---------------------------------------------------------------- FITS

FITS_BIN = {"L": ("?", 1), "B": ("B", 1), "I": ("h", 2), "J": ("i", 4), "K": ("q", 8), "E": ("f", 4), "D": ("d", 8),
            "A": ("s", 1), "X": (None, 0), "C": (None, 8), "M": (None, 16), "P": (None, 8), "Q": (None, 16)}
FITS_IMG = {8: "B", 16: "h", 32: "i", 64: "q", -32: "f", -64: "d"}


def _fits_hdus(b: bytes):
    off = 0
    while off + 2880 <= len(b):
        cards, i = {}, off
        while i + 80 <= len(b):
            c = b[i:i + 80].decode("ascii", "replace")
            i += 80
            k = c[:8].strip()
            if c[8:10] == "= ":
                v = c[10:]
                if v.lstrip().startswith("'"):
                    s = v.lstrip()[1:]
                    val = s[:s.find("'")] if "'" in s else s
                    val = val.rstrip()
                else:
                    val = v.split("/")[0].strip()
                    try:
                        val = float(val) if any(ch in val for ch in ".EeDd") else int(val)
                    except ValueError:
                        val = {"T": True, "F": False}.get(val, val)
                cards[k] = val
            if k == "END":
                break
        else:
            return
        data = off + ((i - off + 2879) // 2880) * 2880
        axes = [int(cards.get(f"NAXIS{j}", 0)) for j in range(1, int(cards.get("NAXIS", 0)) + 1)]
        n = 1
        for a in axes:
            n *= a
        size = (abs(int(cards.get("BITPIX", 8))) // 8 * n + int(cards.get("PCOUNT", 0))) * int(cards.get("GCOUNT", 1)) if axes else 0
        yield cards, axes, data
        off = data + ((size + 2879) // 2880) * 2880


def read_fits(raw: bytes, name: str):
    if raw[:9] != b"SIMPLE  =":
        raise NotMine
    meta_all = {}
    images = []
    for cards, axes, data in _fits_hdus(raw):
        for k in ("OBJECT", "TELESCOP", "INSTRUME", "DATE-OBS", "OBSERVER", "EXPTIME", "FILTER", "ORIGIN"):
            if k in cards and k.lower() not in meta_all:
                meta_all[k.lower()] = cards[k]
        xt = str(cards.get("XTENSION", "PRIMARY")).strip()
        if xt in ("BINTABLE", "TABLE") and len(axes) == 2 and axes[1] > 0:
            p = _fits_table(raw, cards, axes, data, xt)
            if p:
                p.meta.update(meta_all)
                return p
        elif xt in ("PRIMARY", "IMAGE") and axes and all(axes):
            real = [a for a in axes if a > 1]
            if len(real) == 1:
                return _fits_spectrum(raw, cards, axes, data, meta_all)
            images.append((cards, axes, data))
    if images:
        raise ValueError(f"FITS com imagem ({'×'.join(map(str, images[0][1]))} pixels): a visualização de imagens "
                         "ainda não existe; o arquivo fica guardado para baixar")
    raise ValueError("FITS sem tabela nem espectro legível")


def _fits_spectrum(b, cards, axes, data, meta) -> Parsed:
    n = max(axes)
    bp = int(cards["BITPIX"])
    vals = struct.unpack_from(f">{n}{FITS_IMG[bp]}", b, data)
    bs, bz = float(cards.get("BSCALE", 1)), float(cards.get("BZERO", 0))
    ys = [None if (isinstance(v, float) and v != v) else v * bs + bz for v in vals]
    ax = axes.index(n) + 1
    c0, d, r = cards.get(f"CRVAL{ax}"), cards.get(f"CDELT{ax}", cards.get(f"CD{ax}_{ax}")), cards.get(f"CRPIX{ax}", 1)
    if c0 is not None and d:
        xs = [c0 + (i + 1 - r) * d for i in range(n)]
        xl = str(cards.get(f"CTYPE{ax}", "x")).strip() or "x"
        xu = str(cards.get(f"CUNIT{ax}", "")).strip()
        if cards.get(f"CTYPE{ax}", "").startswith("WAVE") or "LAMBDA" in str(cards.get(f"CTYPE{ax}", "")):
            xl = "Comprimento de onda"
    else:
        xs, xl, xu = list(range(n)), "Pixel", ""
    meta = dict(meta)
    meta["format"] = "FITS"
    return Parsed("fits", "spectrum", [Column(xl, xu, xs), Column("Fluxo" if "flux" in str(cards.get("BUNIT", "")).lower() or not
                                                                   cards.get("BUNIT") else "Intensidade", str(cards.get("BUNIT", "")), ys)],
                  meta, 0, [1])


def _fits_table(b, cards, axes, data, xt) -> Parsed | None:
    width, nrows = axes
    nf = int(cards.get("TFIELDS", 0))
    cols, skipped = [], []
    pos = 0
    for j in range(1, nf + 1):
        name = str(cards.get(f"TTYPE{j}", f"col{j}")).strip()
        form = str(cards.get(f"TFORM{j}", "")).strip()
        unit = str(cards.get(f"TUNIT{j}", "")).strip()
        scale, zero = float(cards.get(f"TSCAL{j}", 1)), float(cards.get(f"TZERO{j}", 0))
        if xt == "TABLE":  # ASCII table: TBCOLn (1-based), Fw.d / Ew.d / Iw / Aw
            start = int(cards.get(f"TBCOL{j}", 1)) - 1
            m = re.match(r"([AIFEGD])(\d+)", form)
            if not m or m.group(1) == "A":
                skipped.append(name)
                continue
            w = int(m.group(2))
            vals = []
            for r in range(nrows):
                s = b[data + r * width + start: data + r * width + start + w].decode("ascii", "replace").strip().replace("D", "E")
                try:
                    vals.append(float(s) * scale + zero)
                except ValueError:
                    vals.append(None)
            cols.append(Column(name, unit, vals))
            continue
        m = re.match(r"(\d*)([LXBIJKAEDCMPQ])", form)
        if not m:
            skipped.append(name)
            continue
        rep = int(m.group(1) or 1)
        code, size = FITS_BIN[m.group(2)]
        if m.group(2) == "X":
            size, rep = 1, (rep + 7) // 8
        if code is None or code == "s" or rep != 1:
            skipped.append(name)
            pos += size * rep
            continue
        vals = []
        for r in range(nrows):
            v = struct.unpack_from(f">{code}", b, data + r * width + pos)[0]
            if isinstance(v, float) and v != v:
                vals.append(None)
            else:
                v = float(v) * scale + zero
                vals.append(float(f"{v:.7g}") if code == "f" else v)
        cols.append(Column(name, unit, vals))
        pos += size * rep
    if not cols:
        return None
    p = Parsed("fits", "table", cols, {"format": f"FITS {xt}", "rows": nrows,
                                        "extname": str(cards.get("EXTNAME", "")).strip() or None}, 0,
               [1] if len(cols) > 1 else [0])
    p.meta = {k: v for k, v in p.meta.items() if v is not None}
    if skipped:
        p.notes.append("colunas de texto ou vetores não lidas: " + ", ".join(skipped[:10]))
    return p

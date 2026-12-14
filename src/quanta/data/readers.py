"""Scientific file readers → one common model: columns (name, unit, values) + metadata + a default plot.

Pure Python on purpose (no numpy/h5py): installs anywhere, including the future desktop app.
Each reader gets the raw bytes and the file name and returns a Parsed, or raises NotMine.
"""

import csv
import io
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


class NotMine(Exception):
    """This reader doesn't handle the file."""


@dataclass
class Column:
    name: str
    unit: str = ""
    values: list = field(default_factory=list)


@dataclass
class Parsed:
    reader: str  # e.g. "xrdml"
    kind: str  # xrd | magnetometry | transport | spectrum | dft | bands | dos | relax | phonons | phonon_dos | optics | fermi_surface | image | electrochem | density | montecarlo | isotherm | table
    columns: list[Column]
    meta: dict = field(default_factory=dict)
    x: int = 0  # default x column
    y: list[int] = field(default_factory=lambda: [1])  # default y columns
    log_y: bool = False
    notes: list[str] = field(default_factory=list)


UNIT_RE = re.compile(r"^(.*?)\s*[\(\[]\s*([^)\]]*)\s*[\)\]]\s*$")


def split_unit(label: str) -> tuple[str, str]:
    """'Temperature (K)' → ('Temperature', 'K'); 'Field [Oe]' → ('Field', 'Oe')."""
    label = label.strip().strip('"')
    m = UNIT_RE.match(label)
    return (m.group(1).strip(), m.group(2).strip()) if m and m.group(1) else (label, "")


def to_float(s: str) -> float | None:
    s = s.strip().strip('"')
    if not s:
        return None
    try:
        v = float(s.replace(",", ".") if s.count(",") == 1 and "." not in s else s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace")


def _numeric_table(rows: list[list[str]], header: list[str] | None) -> list[Column]:
    width = max(len(r) for r in rows)
    cols = []
    for j in range(width):
        name, unit = split_unit(header[j]) if header and j < len(header) and header[j].strip() else (f"col{j + 1}", "")
        cols.append(Column(name, unit, [to_float(r[j]) if j < len(r) else None for r in rows]))
    # drop columns that are entirely empty / non-numeric
    return [c for c in cols if any(v is not None for v in c.values)]


# ---------------------------------------------------------------- generic text tables


def read_text_table(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    if "Program PWSCF" in text[:3000] or "<modeling>" in text[:2000]:  # program outputs, not tables
        raise NotMine
    lines = [ln for ln in text.splitlines()]
    sample = "\n".join(ln for ln in lines[:200] if ln.strip() and not ln.lstrip().startswith(("#", "%", "!")))
    if not sample:
        raise NotMine
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t ")
        delim = dialect.delimiter
    except csv.Error:
        delim = None
    meta, header, rows = {}, None, []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s[0] in "#%!":
            body = s.lstrip("#%! ")
            if ":" in body or "=" in body:
                k, _, v = body.partition(":" if ":" in body else "=")
                if k.strip() and len(meta) < 200:
                    meta[k.strip()[:80]] = v.strip()[:300]
            elif not rows:
                header = _split(body, delim)  # "# T(K)  M(emu)" commented header
            continue
        parts = _split(s, delim)
        nums = [to_float(p) for p in parts]
        if sum(v is not None for v in nums) >= max(1, len(parts) // 2 + (len(parts) % 2)):
            rows.append(parts)
        elif not rows:
            if any(c.isalpha() for c in s):
                header = parts
            if ":" in s and len(parts) <= 3:
                k, _, v = s.partition(":")
                meta[k.strip()[:80]] = v.strip()[:300]
    if len(rows) < 2:
        raise NotMine
    cols = _numeric_table(rows, header)
    if len(cols) < 1:
        raise NotMine
    if len(cols) == 1:  # single column: index as x
        cols.insert(0, Column("índice", "", list(range(len(cols[0].values)))))
    ext = name.lower().rsplit(".", 1)[-1]
    kind = "xrd" if ext in ("xy", "xye") else "table"
    if ext in ("xy", "xye"):
        cols[0].name, cols[0].unit = "2θ", "°"
        cols[1].name = "Intensidade"
        cols[1].unit = cols[1].unit or "contagens"
        if len(cols) > 2:
            cols[2].name = "σ"
    return Parsed("text", kind, cols, meta, 0, [1] if len(cols) < 4 else list(range(1, min(len(cols), 4))))


def _split(s: str, delim: str | None) -> list[str]:
    if delim and delim != " ":
        return next(csv.reader([s], delimiter=delim))
    return s.split()


# ---------------------------------------------------------------- Quantum Design MPMS / PPMS .dat


def read_quantum_design(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    if "[Header]" not in text[:2000] or "[Data]" not in text:
        raise NotMine
    head, _, data = text.partition("[Data]")
    meta = {}
    for ln in head.splitlines():
        parts = next(csv.reader([ln]), [])
        if parts and parts[0] in ("TITLE", "BYAPP", "FILEOPENTIME") and len(parts) > 1:
            meta[parts[0].lower()] = ",".join(parts[1:]).strip()[:200]
        elif parts and parts[0] == "INFO" and len(parts) > 2 and parts[1].strip():
            meta[parts[-1].strip()[:60] or "info"] = parts[1].strip()[:200]
    rows = list(csv.reader(io.StringIO(data.strip())))
    if len(rows) < 2:
        raise NotMine
    header, body = rows[0], [r for r in rows[1:] if any(c.strip() for c in r)]
    cols = _numeric_table(body, header)
    names = [c.name.lower() for c in cols]

    def find(*keys):
        for k in keys:
            for i, n in enumerate(names):
                if n.startswith(k):
                    return i
        return None

    t = find("temperature")
    h = find("magnetic field", "field")
    m = find("dc moment", "moment", "long moment", "m. std")
    r = find("resistance", "bridge 1 resistance", "resistivity")
    app = meta.get("byapp", "")
    if m is not None:
        kind, y = "magnetometry", [m]
        # M(T) if the field barely changes, M(H) otherwise
        hv = [v for v in cols[h].values if v is not None] if h is not None else []
        x = h if hv and (max(hv) - min(hv)) > 50 else (t if t is not None else 0)
    elif r is not None:
        kind, y = "transport", [r]
        x = t if t is not None else 0
    else:
        kind, x, y = "table", (t if t is not None else 0), [1 if (t or 0) == 0 else 0]
    return Parsed("quantum_design", kind, cols, {**meta, "instrument": app or "Quantum Design"}, x, y)


# ---------------------------------------------------------------- XRD: PANalytical .xrdml


def read_xrdml(raw: bytes, name: str) -> Parsed:
    if b"xrdMeasurement" not in raw[:5000]:
        raise NotMine
    root = ET.fromstring(raw)
    ns = {"x": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
    q = (lambda p: "x:" + p.replace("/", "/x:")) if ns else (lambda p: p)
    scan = root.find(".//" + q("scan"), ns)
    if scan is None:
        raise NotMine
    dp = scan.find(q("dataPoints"), ns)
    counts_el = dp.find(q("counts"), ns) if dp.find(q("counts"), ns) is not None else dp.find(q("intensities"), ns)
    counts = [float(v) for v in counts_el.text.split()]
    t_el = dp.find(q("commonCountingTime"), ns)
    pos = None
    for p in dp.findall(q("positions"), ns):
        if p.get("axis") in ("2Theta", "Omega-2Theta", "2Theta-Omega"):
            pos = p
            break
    if pos is None:
        pos = dp.find(q("positions"), ns)
    lst = pos.find(q("listPositions"), ns)
    if lst is not None:
        tt = [float(v) for v in lst.text.split()]
    else:
        a = float(pos.find(q("startPosition"), ns).text)
        b = float(pos.find(q("endPosition"), ns).text)
        n = len(counts)
        tt = [a + (b - a) * i / (n - 1) for i in range(n)] if n > 1 else [a]
    meta = {"axis": pos.get("axis", ""), "scan_mode": scan.get("scanAxis", "")}
    if t_el is not None:
        meta["counting_time_s"] = t_el.text
    for tag, key in (("usedWavelength/kAlpha1", "kalpha1_A"), ("sample/id", "sample"), ("comment/entry", "comment")):
        el = root.find(".//" + q(tag), ns)
        if el is not None and el.text:
            meta[key] = el.text.strip()[:300]
    anode = root.find(".//" + q("xRayTube"), ns)
    if anode is not None and anode.get("anodeMaterial"):
        meta["anode"] = anode.get("anodeMaterial")
    return Parsed("xrdml", "xrd", [Column("2θ", "°", tt), Column("Intensidade", "contagens", counts)], meta, 0, [1])


# ---------------------------------------------------------------- XRD: Rigaku .ras


def read_rigaku_ras(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    if "*RAS_DATA_START" not in text[:200] and "*RAS_INT_START" not in text:
        raise NotMine
    meta, xs, ys = {}, [], []
    inside = False
    for ln in text.splitlines():
        if ln.startswith("*RAS_INT_START"):
            inside = True
            continue
        if ln.startswith("*RAS_INT_END"):
            inside = False
            continue
        if inside:
            p = ln.split()
            if len(p) >= 2 and to_float(p[0]) is not None and to_float(p[1]) is not None:
                xs.append(float(p[0]))
                ys.append(float(p[1]))
        elif ln.startswith("*") and " " in ln:
            k, _, v = ln[1:].partition(" ")
            if k in ("FILE_SAMPLE", "HW_XG_TARGET_NAME", "HW_XG_WAVE_LENGTH_ALPHA1", "MEAS_SCAN_AXIS_X",
                     "MEAS_SCAN_SPEED", "MEAS_SCAN_STEP", "FILE_COMMENT", "MEAS_SCAN_START_TIME"):
                meta[k.lower()] = v.strip().strip('"')[:200]
    if len(xs) < 2:
        raise NotMine
    return Parsed("rigaku_ras", "xrd", [Column("2θ", "°", xs), Column("Intensidade", "contagens", ys)], meta, 0, [1])


# ---------------------------------------------------------------- JCAMP-DX (IR, Raman, UV-Vis, NMR…)

_SQZ = {c: i for i, c in enumerate("@ABCDEFGHI")} | {c: -(i + 1) for i, c in enumerate("abcdefghi")}
_DIF = {c: i for i, c in enumerate("%JKLMNOPQR")} | {c: -(i + 1) for i, c in enumerate("jklmnopqr")}
_DUP = {c: i + 1 for i, c in enumerate("STUVWXYZs")}
_TOK = re.compile(r"[@A-Ia-i%J-Rj-rS-Zs+\-]?[\d.]+(?:[Ee][+-]?\d+)?|[@A-Ia-i%J-Rj-rS-Zs]|\?")


def _asdf_line(line: str) -> list[float]:
    """Decode one ASDF line (AFFN, PAC, SQZ, DIF, DUP) → [x, y1, y2, …]."""
    vals: list[float] = []
    last_mode = None
    for tok in _TOK.findall(line):
        c, rest = tok[0], tok[1:]
        if c in _SQZ and c not in "+-":
            vals.append(float(f"{_SQZ[c]}{rest}") if _SQZ[c] >= 0 else -float(f"{-_SQZ[c]}{rest}"))
            last_mode = "abs"
        elif c in _DIF:
            d = float(f"{_DIF[c]}{rest}") if _DIF[c] >= 0 else -float(f"{-_DIF[c]}{rest}")
            vals.append(vals[-1] + d)
            last_mode = ("dif", d)
        elif c in _DUP:
            n = int(f"{_DUP[c]}{rest}")
            for _ in range(n - 1):
                vals.append(vals[-1] + last_mode[1] if isinstance(last_mode, tuple) else vals[-1])
        elif tok == "?":
            vals.append(float("nan"))
        else:
            vals.append(float(tok))
            last_mode = "abs"
    return vals


def read_jcamp(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    if "##JCAMP" not in text[:300].upper() and "##TITLE" not in text[:300].upper():
        raise NotMine
    meta, xs, ys = {}, [], []
    lab: dict[str, str] = {}
    data_mode = None
    prev_dif, dx, pairs_only = False, 0.0, False
    for ln in text.splitlines():
        if ln.startswith("##"):
            key, _, val = ln[2:].partition("=")
            key = key.strip().upper().replace(" ", "").replace("-", "")
            val = val.split("$$")[0].strip()
            data_mode = None
            if key == "XYDATA":
                data_mode = "xpp"
                prev_dif = False
                dx = float(lab.get("DELTAX", "0") or 0) or (
                    (float(lab.get("LASTX", 0)) - float(lab.get("FIRSTX", 0))) / max(1, float(lab.get("NPOINTS", 2)) - 1))
            elif key in ("XYPOINTS", "PEAKTABLE"):
                data_mode = "pairs"
                pairs_only = True
            elif key == "END":
                break
            else:
                lab[key] = val
            continue
        ln = ln.split("$$")[0]
        if data_mode == "xpp" and ln.strip():
            v = _asdf_line(ln)
            if len(v) < 2:
                continue
            x0, yv = v[0] * float(lab.get("XFACTOR", 1) or 1), v[1:]
            # in DIF form, each line starts by repeating the last y of the previous line (a checksum)
            if prev_dif and ys and yv and math.isclose(yv[0], ys[-1], rel_tol=1e-9, abs_tol=1e-9):
                yv = yv[1:]
                x0 += dx
            prev_dif = any(ch in _DIF for ch in ln.split(None, 1)[-1])
            for i, y in enumerate(yv):
                xs.append(x0 + i * dx)
                ys.append(y)
        elif data_mode == "pairs":
            for pair in ln.replace(";", " ").split():
                p = pair.split(",")
                if len(p) >= 2 and to_float(p[0]) is not None and to_float(p[1]) is not None:
                    xs.append(float(p[0]))
                    ys.append(float(p[1]))
    if len(xs) < 2:
        raise NotMine
    xf, yf = float(lab.get("XFACTOR", 1) or 1), float(lab.get("YFACTOR", 1) or 1)
    if pairs_only:
        xs = [x * xf for x in xs]
    ys = [y * yf for y in ys]
    xu, yu = lab.get("XUNITS", ""), lab.get("YUNITS", "")
    for k in ("TITLE", "DATATYPE", "ORIGIN", "OWNER", "DATE", "SPECTROMETER/DATASYSTEM", "MOLFORM", "CASREGISTRYNO"):
        if lab.get(k):
            meta[k.lower()] = lab[k][:200]
    xname = {"1/CM": "Número de onda", "NANOMETERS": "Comprimento de onda", "HZ": "Frequência", "PPM": "Deslocamento químico"}.get(xu.upper(), "x")
    xunit = {"1/CM": "cm⁻¹", "NANOMETERS": "nm", "MICROMETERS": "µm"}.get(xu.upper(), xu.lower())
    return Parsed("jcamp", "spectrum", [Column(xname, xunit, xs), Column(yu.title() or "y", "", ys)], meta, 0, [1])


# ---------------------------------------------------------------- Quantum ESPRESSO pw.x output


def read_qe_out(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    if "Program PWSCF" not in text[:3000]:
        raise NotMine
    from .electronic import read_qe_relax

    relax = read_qe_relax(text)
    if relax is not None:
        return relax
    ry_ev = 13.605693122994
    scf = [float(m) for m in re.findall(r"^\s+total energy\s+=\s+(-?\d+\.\d+)\s+Ry", text, re.M)]  # not the final "!" line
    acc = [float(m) for m in re.findall(r"estimated scf accuracy\s+<\s+([\d.Ee+-]+)\s+Ry", text)]
    final = re.findall(r"!\s+total energy\s+=\s+(-?\d+\.\d+)\s+Ry", text)
    meta = {}
    for pat, key in [(r"number of atoms/cell\s+=\s+(\d+)", "atoms"), (r"kinetic-energy cutoff\s+=\s+([\d.]+)\s+Ry", "ecutwfc_Ry"),
                     (r"number of k points=\s+(\d+)", "k_points"), (r"the Fermi energy is\s+(-?[\d.]+)\s+ev", "fermi_eV"),
                     (r"highest occupied, lowest unoccupied level \(ev\):\s+(-?[\d.]+)\s+(-?[\d.]+)", "homo_lumo_eV"),
                     (r"Total force =\s+([\d.]+)", "total_force_Ry_bohr"), (r"total magnetization\s+=\s+(-?[\d.]+)", "total_magnetization_muB"),
                     (r"convergence has been achieved in\s+(\d+)", "scf_iterations"), (r"Program PWSCF (v\.\S+)", "version")]:
        found = re.findall(pat, text)
        if found:
            v = found[-1]
            meta[key] = " ".join(v) if isinstance(v, tuple) else v
    if final:
        meta["final_energy_Ry"] = final[-1]
        meta["final_energy_eV"] = f"{float(final[-1]) * ry_ev:.6f}"
    meta["job_done"] = "JOB DONE" in text
    if "convergence NOT achieved" in text:
        meta["warning"] = "SCF não convergiu"
    if not scf:
        raise NotMine
    n = len(scf)
    cols = [Column("Iteração SCF", "", list(range(1, n + 1))), Column("Energia total", "Ry", scf)]
    y = [1]
    if len(acc) == n:
        cols.append(Column("Precisão SCF estimada", "Ry", acc))
    # spin-polarized: magnetization along the SCF and the moment of each atom at the end
    tot = [float(v) for v in re.findall(r"total magnetization\s+=\s+(-?[\d.]+)", text)]
    ab = [float(v) for v in re.findall(r"absolute magnetization\s+=\s+(-?[\d.]+)", text)]
    if len(tot) >= n and len(ab) >= n:
        cols += [Column("Magnetização total", "µB/célula", tot[:n]), Column("Magnetização absoluta", "µB/célula", ab[:n])]
    sites = qe_site_moments(text)
    if sites:
        meta["site_moments"] = sites
    return Parsed("qe_pw_out", "dft", cols, meta, 0, y)


def qe_site_moments(text: str) -> list[dict]:
    """Last 'Magnetic moment per site' table of a pw.x output, with each atom's label (Fe1, Fe2…) from the input."""
    labels = re.findall(r"^\s+\d+\s+(\S+)\s+tau\(\s*\d+\)", text, re.M)
    blocks = text.split("Magnetic moment per site")
    if len(blocks) < 2:
        return []
    rows = re.findall(r"atom\s+(\d+)\s+\(R=\s*([\d.]+)\)\s+charge=\s*(-?[\d.]+)\s+magn=\s*(-?[\d.]+)", blocks[-1].split("\n\n")[0])
    return [{"atom": int(a), "label": labels[int(a) - 1] if int(a) <= len(labels) else "", "charge": float(c), "moment": float(m)}
            for a, _, c, m in rows]


# ---------------------------------------------------------------- VASP OUTCAR


def read_outcar(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    if "vasp." not in text[:300] or "POTCAR:" not in text[:20000]:
        raise NotMine
    en = [float(v) for v in re.findall(r"energy\(sigma->0\) =\s+(-?[\d.]+)", text)]
    if not en:
        raise NotMine
    # one energy per electronic step; the ionic steps are the "FREE ENERGIE OF THE ION-ELECTRON SYSTEM" blocks
    ionic = [float(v) for v in re.findall(r"FREE ENERGIE OF THE ION-ELECTRON SYSTEM.*?energy\(sigma->0\) =\s+(-?[\d.]+)", text, re.S)]
    steps = ionic or en[-1:]
    cols = [Column("Passo iônico", "", list(range(1, len(steps) + 1))), Column("E0", "eV", steps)]
    meta = {"code": "VASP", "ionic_steps": len(steps), "final_E0_eV": steps[-1]}
    v = re.search(r"vasp\.(\S+)", text[:300])
    if v:
        meta["version"] = v.group(1)
    ef = re.findall(r"E-fermi :\s+(-?[\d.]+)", text)
    if ef:
        meta["fermi_eV"] = float(ef[-1])
    mag = re.findall(r"number of electron\s+[\d.]+\s+magnetization\s+(-?[\d.]+)", text)
    if mag:
        meta["total_magnetization_muB"] = float(mag[-1])
    # element of each ion from the POTCAR titles and "ions per type"
    types = re.findall(r"POTCAR:\s+\S+\s+([A-Z][a-z]?)", text)
    types = list(dict.fromkeys(types))
    per = re.search(r"ions per type =\s+([\d ]+)", text)
    labels = []
    if per:
        for el, k in zip(types, per.group(1).split()):
            labels += [el] * int(k)
    blocks = text.split("magnetization (x)")
    if len(blocks) > 1:
        sites = []
        for m in re.finditer(r"^[ \t]+(\d+)[ \t]+((?:-?[\d.]+[ \t]*)+)$", blocks[-1].split("\ntot")[0], re.M):
            vals = [float(x) for x in m.group(2).split()]
            i = int(m.group(1))
            sites.append({"atom": i, "label": labels[i - 1] if i <= len(labels) else "", "moment": vals[-1],
                          "orbitals": dict(zip(["s", "p", "d", "f"], vals[:-1]))})
        if sites:
            meta["site_moments"] = sites
    return Parsed("vasp_outcar", "dft", cols, meta, 0, [1])


# ---------------------------------------------------------------- VASP OSZICAR


def read_oszicar(raw: bytes, name: str) -> Parsed:
    text = decode(raw)
    steps = re.findall(r"^\s*(\d+)\s+F=\s*([-\d.E+]+)\s+E0=\s*([-\d.E+]+)(?:.*?mag=\s*([-\d.E+]+))?", text, re.M)
    if not steps:
        raise NotMine
    cols = [Column("Passo iônico", "", [int(s[0]) for s in steps]), Column("F", "eV", [float(s[1]) for s in steps]),
            Column("E0", "eV", [float(s[2]) for s in steps])]
    if all(s[3] for s in steps):
        cols.append(Column("Magnetização", "µB", [float(s[3]) for s in steps]))
    meta = {"ionic_steps": len(steps), "final_E0_eV": steps[-1][2]}
    return Parsed("vasp_oszicar", "dft", cols, meta, 0, [2])


# ---------------------------------------------------------------- Excel


def read_xlsx(raw: bytes, name: str) -> Parsed:
    if raw[:2] != b"PK" or not name.lower().endswith((".xlsx", ".xlsm")):
        raise NotMine
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True, max_row=200_000)]
    rows = [r for r in rows if any(c.strip() for c in r)]
    header = None
    while rows and sum(to_float(c) is not None for c in rows[0]) < max(1, len([c for c in rows[0] if c]) // 2):
        header = rows.pop(0)
    if len(rows) < 2:
        raise NotMine
    cols = _numeric_table(rows, header)
    if not cols:
        raise NotMine
    meta = {"sheet": ws.title, "sheets": len(wb.worksheets)}
    return Parsed("xlsx", "table", cols, meta, 0, [1] if len(cols) > 1 else [0])


# ---------------------------------------------------------------- bands and DOS (electronic.py)


def read_qe_bands(raw: bytes, name: str) -> Parsed:
    from .electronic import read_qe_bands as f

    return f(raw, name)


def read_qe_dos(raw: bytes, name: str) -> Parsed:
    from .electronic import read_qe_dos as f

    return f(raw, name)


def read_vasprun(raw: bytes, name: str) -> Parsed:
    from .electronic import read_vasprun as f

    return f(raw, name)


def read_epsilon_x(raw: bytes, name: str) -> Parsed:
    from .electronic import eps_prefix, merge_epsilon

    if eps_prefix(name) is None:
        raise NotMine
    return merge_epsilon([(name, raw)])


def read_bxsf(raw: bytes, name: str) -> Parsed:
    from .fermi import parsed_bxsf

    return parsed_bxsf(raw, name)


def _vendor(fn_name):
    def reader(raw: bytes, name: str):
        from . import vendors

        return getattr(vendors, fn_name)(raw, name)

    reader.__name__ = fn_name
    return reader


read_bruker_raw = _vendor("read_bruker_raw")
read_uxd = _vendor("read_uxd")
read_vamas = _vendor("read_vamas")
read_specs_xy = _vendor("read_specs_xy")
read_spc = _vendor("read_spc")
read_wdf = _vendor("read_wdf")
read_opus = _vendor("read_opus")
read_fits = _vendor("read_fits")


def read_image(raw: bytes, name: str) -> Parsed:
    """Our own TIFF/DM reader, used when the libraries refuse the file."""
    from . import images

    if not name.lower().endswith((".tif", ".tiff", ".dm3", ".dm4")):
        raise NotMine
    im = images.open_image(raw, name, own=True)
    if im is None:
        raise NotMine
    p = images.parsed(im)
    p.meta["image_reader"] = "own"
    return p


# extensions the libraries of bridge.py take (RosettaSciIO's list without the generic ones, plus the others)
LIBRARY_EXT = (
    ".dm3", ".dm4", ".emd", ".de5", ".ser", ".emi", ".bcf", ".spx", ".msa", ".ems", ".mas", ".emsa", ".tif", ".tiff",
    ".prz", ".tvips", ".asw", ".map", ".pts", ".eds", ".unf", ".blo", ".sur", ".pro", ".elid", ".tvf", ".app5", ".spd",
    ".lsd", ".zspy", ".rpl", ".wdf", ".mib", ".hspy", ".mrc", ".mrcz", ".ali", ".dens", ".xpoints", ".sac", ".sbc",
    ".png", ".bmp", ".gif", ".jpeg", ".jpg", ".webp", ".pgm", ".ppm", ".xml", ".spc",
    ".fits", ".fit", ".fts", ".fz", ".cbf", ".edf", ".gfrm", ".sfrm", ".mccd", ".mar2300", ".mar3450", ".mar2560",
    ".mar3600", ".kcd", ".esperanto", ".sxm", ".dat", ".gwy", ".mpr", ".nxs", ".h5", ".hdf5", ".hdf", ".nx5",
    ".0", ".1", ".2", ".3", ".4", ".5", ".6", ".7", ".8", ".9",
)


def read_density(raw: bytes, name: str) -> Parsed:
    from .density import read_density as _read

    return _read(raw, name)


def read_vampire(raw: bytes, name: str) -> Parsed:
    from ..tools.montecarlo import read_vampire as _read

    return _read(raw, name)


def read_library(raw: bytes, name: str) -> list[Parsed]:
    """Specialised libraries first (bridge.py): curves and images of the file, in order."""
    from . import bridge, images

    found = bridge.read_any(raw, name)
    out = list(found.curves)
    for k, img in enumerate(found.images):
        p = images.parsed(img, source=k, reader=(img.meta.get("format") or "image").lower().split()[0])
        if len(found.images) > 1 and not p.meta.get("title"):
            p.meta["title"] = f"imagem {k + 1}"
        out.append(p)
    if len(out) > 1:
        for k, p in enumerate(out):
            p.meta.setdefault("title", f"parte {k + 1}")
    return out


def read_matdyn_freq(raw: bytes, name: str) -> Parsed:
    from .electronic import read_matdyn_freq as f

    return f(decode(raw))


def read_matdyn_dos(raw: bytes, name: str) -> Parsed:
    from .electronic import read_matdyn_dos as f

    return f(decode(raw))


def read_phonopy_band(raw: bytes, name: str) -> Parsed:
    from .electronic import read_phonopy_band as f

    return f(decode(raw))


def read_doscar(raw: bytes, name: str) -> Parsed:
    from .electronic import read_doscar as f

    return f(raw, name)


# ---------------------------------------------------------------- registry

READERS = [
    (read_library, LIBRARY_EXT, "Bibliotecas especializadas: microscopia, Raman Renishaw/Horiba, EDS, FITS, detectores de raios X, Nanonis, Gwyddion, BioLogic, OPUS, NeXus/HDF5"),
    # (reader, extensions it's tried first for, description)
    (read_xrdml, (".xrdml",), "PANalytical XRDML (difração de raios X)"),
    (read_rigaku_ras, (".ras",), "Rigaku RAS (difração)"),
    (read_bruker_raw, (".raw",), "Bruker DIFFRAC .raw (difração; versão 3)"),
    (read_uxd, (".uxd",), "Bruker/Siemens .uxd (difração)"),
    (read_vamas, (".vms", ".vamas"), "VAMAS (XPS, AES): uma região por dado, em energia de ligação"),
    (read_specs_xy, (".xy",), "SPECS SpecsLab/Prodigy .xy (XPS, XAS): uma região por dado"),
    (read_spc, (".spc",), "Galactic/Thermo GRAMS .spc (IR, Raman, NIR, UV-Vis, massa)"),
    (read_wdf, (".wdf",), "Renishaw WiRE .wdf (Raman)"),
    (read_opus, (".0", ".1", ".2", ".3", ".4", ".5", ".6", ".7", ".8", ".9"), "Bruker OPUS (FTIR): absorbância, transmitância ou canal único"),
    (read_image, (".tif", ".tiff", ".dm3", ".dm4"), "Imagens: TIFF (ImageJ, FEI/Thermo, Zeiss, DM), Gatan DM3/DM4"),
    (read_fits, (".fits", ".fit", ".fts"), "FITS (imagens, tabelas e espectros 1D)"),
    (read_quantum_design, (".dat",), "Quantum Design MPMS/PPMS/SQUID (.dat)"),
    (read_jcamp, (".jdx", ".dx", ".jcamp"), "JCAMP-DX (IR, Raman, UV-Vis, RMN)"),
    (read_vampire, ("output",), "VAMPIRE: arquivo output (magnetização, χ e calor específico × T, com T_c estimada)"),
    (read_density, (".cube", ".cub", "chgcar", "parchg", "aeccar", "elfcar", "locpot"), "Densidade de carga, orbitais e potencial: .cube (QE pp.x, Gaussian) e VASP CHGCAR/PARCHG/ELFCAR/LOCPOT (3D com isosuperfície e média planar)"),
    (read_qe_bands, (".out", ".log", ".txt"), "Quantum ESPRESSO pw.x bands/nscf (estrutura de bandas)"),
    (read_qe_out, (".out", ".log", ".txt"), "Quantum ESPRESSO pw.x (saída)"),
    (read_qe_dos, (".dos", ".pdos", ".txt", ".dat"), "Quantum ESPRESSO dos.x e projwfc.x (DOS e PDOS: envie todos os .pdos_* juntos, ou num .zip, e eles viram uma PDOS por elemento e orbital)"),
    (read_vasprun, (".xml",), "VASP vasprun.xml (bandas ou DOS)"),
    (read_bxsf, (".bxsf",), "Grade de bandas XCrySDen .bxsf (fs.x do QE e outros): superfície de Fermi em 3D"),
    (read_epsilon_x, ("epsr_", "epsi_"), "Quantum ESPRESSO epsilon.x (função dielétrica; envie epsr_ e epsi_ juntos)"),
    (read_matdyn_freq, (".freq",), "Quantum ESPRESSO matdyn.x (dispersão de fônons; envie junto a saída do scf ou do ph.x para os rótulos Γ, X…)"),
    (read_matdyn_dos, (".dos", ".phdos", ".dat"), "Quantum ESPRESSO matdyn.x (DOS de fônons)"),
    (read_phonopy_band, (".yaml",), "phonopy band.yaml (dispersão de fônons)"),
    (read_doscar, ("doscar",), "VASP DOSCAR (DOS)"),
    (read_oszicar, ("oszicar",), "VASP OSZICAR"),
    (read_outcar, ("outcar",), "VASP OUTCAR (energia por passo, momentos magnéticos por átomo)"),
    (read_xlsx, (".xlsx", ".xlsm"), "Excel (.xlsx)"),
    (read_text_table, (".csv", ".tsv", ".txt", ".dat", ".xy", ".xye", ".asc", ".prn"), "Texto: CSV/TSV/colunas, .xy/.xye"),
]
MAX_POINTS = 400_000  # numbers kept per dataset (everything beyond is rejected with a clear error)


def parse(raw: bytes, name: str) -> Parsed:
    return parse_all(raw, name)[0]


def parse_all(raw: bytes, name: str) -> list[Parsed]:
    """Every curve of a file: most formats give one, some (XPS regions, SPC with several x axes) give many."""
    low = name.lower()
    matches = lambda r: any(low.endswith(e) or low.split("/")[-1].startswith(e) for e in r[1])  # noqa: E731
    ordered = sorted(READERS, key=lambda r: not matches(r))
    reason = None
    for fn, ext, desc in ordered:
        try:
            got = fn(raw, name)
        except NotMine:
            continue
        except Exception as e:  # a broken file for this reader → try the next one, but keep the reader's explanation
            if reason is None and matches((fn, ext, desc)) and isinstance(e, ValueError):
                reason = str(e)
            continue
        ps = got if isinstance(got, list) else [got]
        for p in ps:
            total = sum(len(c.values) for c in p.columns)
            if total > MAX_POINTS:
                raise ValueError(f"arquivo grande demais para o gráfico ({total} valores; limite {MAX_POINTS})")
            n = len(p.columns)
            p.x = min(p.x, n - 1)
            p.y = [i for i in p.y if i < n and i != p.x] or [i for i in range(n) if i != p.x][:1]
        return ps
    raise ValueError(reason or "formato não reconhecido")


def formats() -> list[dict]:
    return [{"reader": fn.__name__.removeprefix("read_"), "extensions": list(ext), "description": desc} for fn, ext, desc in READERS]

"""Handwriting (frontend/src/ink) → PDF drawings, as vectors, to go inside the exported document.

The line is computed as in ink.ts (`smooth`), so the paper shows what the screen shows. A small PDF is written by hand:
lines of changing width are all it takes, and no drawing library is needed."""

import base64
import io
import json
import math
import zlib

import numpy as np
from PIL import Image

WIDTH, GAP = 800, 34  # sheet.ts
SHEET_HEIGHT = 1131
PIECE = 15 * GAP  # a tall drawing is cut in pieces up to this high, so that it flows over the pages


def read(ink: str) -> list[dict]:
    """The strokes as saved by sheet.ts: whole numbers, each one relative to the one before."""
    out = []
    try:
        for s in json.loads(ink or "[]"):
            n = np.array([int(v) for v in s["d"].split()], float)
            pts = n[: len(n) // 3 * 3].reshape(-1, 3).cumsum(axis=0) / (10, 10, 100)
            if len(pts):
                out.append({"pts": pts, "color": str(s["c"]), "size": float(s["s"]), "assist": float(s["a"]), "marker": bool(s.get("m"))})
    except (ValueError, KeyError, TypeError, AttributeError):
        return []
    return out


def _resample(pts: np.ndarray, step: float = 2) -> np.ndarray:
    """A curve through the samples (centripetal Catmull-Rom), in equal steps."""
    keep = np.r_[True, np.hypot(*np.diff(pts[:, :2], axis=0).T) > 0.3]
    pts = pts[keep]
    if len(pts) < 3:
        return pts
    ext = np.vstack([2 * pts[0] - pts[1], pts, 2 * pts[-1] - pts[-2]])
    gap = np.maximum(np.sqrt(np.hypot(*np.diff(ext[:, :2], axis=0).T)), 1e-3)
    t1, t2, t3 = gap[:-2], gap[:-2] + gap[1:-1], gap[:-2] + gap[1:-1] + gap[2:]
    n = np.maximum(1, np.ceil(np.hypot(*np.diff(pts[:, :2], axis=0).T) / 1.5)).astype(int)
    seg = np.repeat(np.arange(len(n)), n)  # every step of every segment at once
    f = ((np.arange(len(seg)) - np.repeat(n.cumsum() - n, n) + 1) / n[seg])[:, None]
    a, b, c, d = (ext[seg + k] for k in range(4))
    t1, t2, t3 = (v[seg][:, None] for v in (t1, t2, t3))
    t = t1 + (t2 - t1) * f
    A, B, C = a + (b - a) * t / t1, b + (c - b) * (t - t1) / (t2 - t1), c + (d - c) * (t - t2) / (t3 - t2)
    P, Q = A + (B - A) * t / t2, B + (C - B) * (t - t1) / (t3 - t1)
    line = P + (Q - P) * (t - t1) / (t2 - t1)
    line[:, 2] = (b + (c - b) * f)[:, 2]
    line = np.vstack([pts[:1], line])
    s = np.r_[0, np.hypot(*np.diff(line[:, :2], axis=0).T).cumsum()]
    at = np.r_[np.arange(0, s[-1], step), s[-1]]
    return np.column_stack([np.interp(at, s, line[:, j]) for j in range(3)])


def _soften(line: np.ndarray, sigma: float, cols: slice) -> np.ndarray:
    """Averages each point with the same number of neighbours on both sides; the ends stay put."""
    if sigma <= 0 or len(line) < 3:
        return line
    n, reach, out = len(line), math.ceil(sigma * 2.5), line.copy()
    total = np.ones(n)
    for k in range(1, min(reach, (n - 1) // 2) + 1):
        w, mid = math.exp(-k * k / (2 * sigma * sigma)), np.arange(k, n - k)
        out[mid, cols] += w * (line[mid - k, cols] + line[mid + k, cols])
        total[mid] += 2 * w
    out[:, cols] /= total[:, None]
    return out


def smooth(pts: np.ndarray, assist: float) -> np.ndarray:
    length = np.hypot(*np.diff(pts[:, :2], axis=0).T).sum()
    px = 0.8 + 5 * assist ** 1.6 + 0.8 * assist * min(30, length / max(1, len(pts) - 1))
    base = _soften(_resample(pts), 5, slice(2, 3))
    once = _soften(base, px / 2, slice(0, 2))
    out = 2 * once - _soften(once, px / 2, slice(0, 2))
    out[:, 2] = base[:, 2]
    return out


def _rgb(color: str) -> str:
    h = color.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    try:
        return " ".join(f"{int(h[i:i + 2], 16) / 255:.3f}" for i in (0, 2, 4))
    except ValueError:
        return "0 0 0"


def _runs(s: dict) -> list[tuple[float, np.ndarray]]:
    """A stroke as lines of one width each."""
    size, pts = s["size"], s["pts"]
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    if math.hypot(*(hi - lo)[:2]) < max(3, size * 0.8):  # a dot: a line without length, with round ends
        return [(2 * size * (0.72 + 0.35 * hi[2]), np.array([(lo + hi)[:2] / 2] * 2))]
    line = smooth(pts, s["assist"])
    press = 0.2 + 0.8 * np.clip(line[:, 2], 0, 1) ** 0.7
    width = size * 1.2 * (0.4 + 1.2 * press)
    out, i = [], 0
    while i < len(line) - 1:
        start = i
        i += 1
        while i < len(line) - 1 and abs(width[i] - width[start]) < 0.1:
            i += 1
        out.append((width[start], line[start:i + 1, :2]))
    return out


def _stroke(s: dict) -> str:
    ops = [f"{_rgb(s['color'])} RG", "/M gs" if s["marker"] else "/N gs"]
    for w, line in _runs(s):
        ops.append(f"{w:.2f} w " + " ".join(f"{x:.2f} {y:.2f} {'l' if k else 'm'}" for k, (x, y) in enumerate(line)) + " S")
    return " ".join(ops)


def _used(strokes: list[dict], height: float, picture: bytes | None) -> float:
    """The bottom of the sheet that nobody used is left out."""
    if height != SHEET_HEIGHT and strokes and not picture:
        return min(height, max(s["pts"][:, 1].max() for s in strokes) + 30)
    return height


def svg(ink: str, height: float, paper: str, picture: bytes | None = None) -> str:
    """The same drawing as one picture that any browser opens, for the formats that don't go through LaTeX."""
    strokes = read(ink)
    height = _used(strokes, height, picture)
    under = _picture(picture, height) if picture else None
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height:.0f}" width="{WIDTH}" height="{height:.0f}">',
           f'<rect width="{WIDTH}" height="{height:.0f}" fill="#fff"/>']
    if under:
        data = base64.b64encode(under[0]).decode()
        out.append(f'<image width="{WIDTH}" height="{height:.0f}" preserveAspectRatio="xMidYMin meet" href="data:image/jpeg;base64,{data}"/>')
    elif paper != "plain":
        rows = range(GAP, math.ceil(height), GAP)
        if paper == "dots":
            d = "".join(f"M{x} {y}h0" for y in rows for x in range(GAP // 2, WIDTH, GAP))
            out.append(f'<path d="{d}" stroke="#b9c2dd" stroke-width="1.8" stroke-linecap="round"/>')
        else:
            d = "".join(f"M0 {y}H{WIDTH}" for y in rows) + ("".join(f"M{x} 0V{height:.0f}" for x in range(GAP // 2, WIDTH, GAP)) if paper == "grid" else "")
            out.append(f'<path d="{d}" stroke="#e1e6f5"/>')
    for s in strokes:
        color = "#" + "".join(f"{round(float(c) * 255):02x}" for c in _rgb(s["color"]).split())
        blend = ' style="mix-blend-mode:darken"' if s["marker"] else ""
        out.append(f'<g fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round"{blend}>' + "".join(
            f'<path stroke-width="{w:.1f}" d="M' + "L".join(f"{x:.1f} {y:.1f}" for x, y in line) + '"/>' for w, line in _runs(s)) + "</g>")
    return "".join(out) + "</svg>"


def _paper(kind: str, height: float) -> str:
    if kind == "plain":
        return ""
    ops = ["/N gs", f"{_rgb('#b9c2dd' if kind == 'dots' else '#e1e6f5')} RG"]
    if kind == "dots":
        ops.append("1.8 w")
        ops += [f"{x} {y} m {x} {y} l" for y in range(GAP, math.ceil(height), GAP) for x in range(GAP // 2, WIDTH, GAP)]
    else:
        ops.append("1 w")
        ops += [f"0 {y} m {WIDTH} {y} l" for y in range(GAP, math.ceil(height), GAP)]
        if kind == "grid":
            ops += [f"{x} 0 m {x} {height:.1f} l" for x in range(GAP // 2, WIDTH, GAP)]
    return " ".join([*ops, "S"])


def _picture(data: bytes, height: float) -> tuple[bytes, str, str] | None:
    """What is under the writing (a photo, a page of a PDF): its object, and how to put it on the sheet."""
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    if im.mode != "RGB":
        rgba = im.convert("RGBA")
        im = Image.new("RGB", im.size, "white")
        im.paste(rgba, mask=rgba.getchannel("A"))
    im.thumbnail((2400, 3600))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    w, h = im.size
    k = min(WIDTH / w, height / h)
    head = f"/Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode"
    # the sheet is drawn upside down (y grows downwards), so the picture is turned back
    return buf.getvalue(), head, f"q {w * k:.2f} 0 0 {-h * k:.2f} {(WIDTH - w * k) / 2:.2f} {h * k:.2f} cm /Im Do Q"


def drawing(ink: str, height: float, paper: str, picture: bytes | None = None) -> list[bytes]:
    """PDF files, one per piece, with the drawing from top to bottom."""
    strokes = read(ink)
    height = _used(strokes, height, picture)
    under = _picture(picture, height) if picture else None
    content = " ".join(["1 J 1 j", under[2] if under else _paper(paper, height), *map(_stroke, strokes)])
    data = zlib.compress(content.encode())
    tops = [0.0] if height <= PIECE * 1.4 or height == SHEET_HEIGHT or under else _cuts(strokes, height)
    out = []
    for top, end in zip(tops, [*tops[1:], height]):
        tall = end - top
        form = (f"/Type /XObject /Subtype /Form /BBox [0 0 {WIDTH} {height:.1f}] /Filter /FlateDecode /Resources "
                f"<< /ExtGState << /N << /BM /Normal >> /M << /BM /Darken >> >> {'/XObject << /Im 6 0 R >>' if under else ''} >>")
        page = f"1 0 0 -1 0 {tall + top:.1f} cm /F Do".encode()
        objs = [(b"<< /Type /Catalog /Pages 2 0 R >>", None), (b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", None),
                (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {WIDTH} {tall:.1f}] /Contents 4 0 R "
                 f"/Resources << /XObject << /F 5 0 R >> >> >>".encode(), None), ("", page), (form, data)]
        if under:
            objs.append((under[1], under[0]))
        out.append(_pdf(objs))
    return out


def _cuts(strokes: list[dict], height: float) -> list[float]:
    """Where to cut: on a line of the paper, preferably one that no writing crosses."""
    spans = [(s["pts"][:, 1].min() - 3, s["pts"][:, 1].max() + 3) for s in strokes]
    tops = [0.0]
    while height - tops[-1] > PIECE:
        rows = np.arange(tops[-1] + PIECE, tops[-1] + PIECE / 2, -GAP)
        tops.append(float(min(rows, key=lambda y: sum(a < y < b for a, b in spans))))
    return tops


def _pdf(objs: list) -> bytes:
    buf, at = io.BytesIO(), []
    buf.write(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
    for i, (head, stream) in enumerate(objs, 1):
        at.append(buf.tell())
        buf.write(f"{i} 0 obj\n".encode())
        buf.write(head if stream is None else f"<< {head} /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream")
        buf.write(b"\nendobj\n")
    start = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010d} 00000 n \n".encode() for a in at))
    buf.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return buf.getvalue()

"""Handwriting for the pictures: a single-line font (EMS Tech, SIL OFL) with the small flaws of a hand, as pen samples for frontend/src/ink."""

import json
import math
import random
import re
import xml.etree.ElementTree as ET
from pathlib import Path

NS = "{http://www.w3.org/2000/svg}"
GLYPHS = {g.get("unicode"): (float(g.get("horiz-adv-x") or 378), g.get("d") or "") for g in ET.parse(Path(__file__).with_name("EMSTech.svg")).getroot().iter(NS + "glyph")}
DRAWN = {  # letters the font does not have, in its units
    "θ": (430, [[(215 + 130 * math.sin(a / 12 * 2 * math.pi), 330 + 330 * math.cos(a / 12 * 2 * math.pi)) for a in range(13)], [(95, 330), (335, 330)]]),
    "→": (620, [[(60, 260), (540, 270)], [(400, 380), (550, 268), (410, 150)]]),
    "≈": (520, [[(70, 330), (160, 390), (300, 300), (410, 370)], [(70, 190), (160, 250), (300, 160), (410, 230)]]),
    "µ": (420, [[(90, 420), (80, 160), (60, -190)], [(80, 120), (150, 10), (260, 40), (320, 150), (325, 420), (330, 60), (380, 0)]]),
    "Δ": (560, [[(270, 640), (70, 10), (490, 5), (270, 640)]]),
}
NAVY, RED, GREEN, BLACK, YELLOW = "#1d3a8a", "#c92a2a", "#2b8a3e", "#22262b", "#ffd43b"


def lines_of(ch: str) -> tuple[float, list[list[tuple[float, float]]]]:
    if ch in DRAWN:
        return DRAWN[ch]
    adv, d = GLYPHS.get(ch) or GLYPHS[" "]
    out, t, i = [], re.findall(r"[ML]|-?[\d.]+", d), 0
    while i < len(t):
        if t[i] in "ML":
            if t[i] == "M":
                out.append([])
            i += 1
        out[-1].append((float(t[i]), float(t[i + 1])))
        i += 2
    return adv, out


class Hand:
    def __init__(self, seed: int = 7):
        self.r, self.strokes = random.Random(seed), []

    def stroke(self, pts, color=NAVY, size=2.2, marker=False, shake=0.35, close=2.5):
        """Walks along the points as a pen would: light at both ends, firm in the middle."""
        walk = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            n = max(1, round(math.dist(a, b) / close))
            walk += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
        phase, n, samples = self.r.uniform(0, 6), len(walk), []
        for i, (x, y) in enumerate(walk):
            ends = min(1.0, 0.45 + min(i, n - 1 - i) / 4)
            samples.append((x + shake * math.sin(i / 5 + phase), y + shake * math.cos(i / 6 + phase), 0.5 if marker else max(0.12, (0.5 + 0.09 * math.sin(i / 7 + phase)) * ends)))
        x = y = p = 0
        d = []
        for q in samples:
            a, b, c = round(q[0] * 10), round(q[1] * 10), round(q[2] * 100)
            d += [a - x, b - y, c - p]
            x, y, p = a, b, c
        self.strokes.append({"c": color, "s": size, "a": 0.35, **({"m": 1} if marker else {}), "d": " ".join(map(str, d))})

    def write(self, x, y, text, size=24, color=NAVY, pen=2.2) -> float:
        """`_2` and `^2` go below and above the line. Returns where it ended."""
        tilt, i = self.r.uniform(-0.006, 0.004), 0
        x0 = x
        while i < len(text):
            ch, s, up = text[i], size, 0.0
            if ch in "_^" and i + 1 < len(text):
                s, up, i, ch = size * 0.62, (-0.22 if ch == "_" else 0.42) * size, i + 1, text[i + 1]
            k, dy, grow = s / 700, self.r.gauss(0, size * 0.018), 1 + self.r.gauss(0, 0.025)
            adv, lines = lines_of(ch)
            for ln in lines:
                pts = [(x + px * k * grow, y + dy - up - py * k * grow + (x - x0) * tilt) for px, py in ln]
                self.stroke(pts, color, pen, shake=0.22, close=1.8)
            x += adv * k * self.r.uniform(0.96, 1.05) * (0.8 if ch == " " else 1)
            i += 1
        return x

    def line(self, a, b, color=NAVY, pen=2.2):
        self.stroke([a, ((a[0] + b[0]) / 2 + self.r.uniform(-1, 1), (a[1] + b[1]) / 2 + self.r.uniform(-1, 1)), b], color, pen)

    def arrow(self, a, b, color=NAVY, pen=2.2, head=11):
        self.line(a, b, color, pen)
        t = math.atan2(b[1] - a[1], b[0] - a[0])
        self.stroke([(b[0] - head * math.cos(t - 0.45), b[1] - head * math.sin(t - 0.45)), b, (b[0] - head * math.cos(t + 0.45), b[1] - head * math.sin(t + 0.45))], color, pen)

    def curve(self, f, u0, u1, color=NAVY, pen=2.4, n=70):
        self.stroke([f(u0 + (u1 - u0) * i / n) for i in range(n + 1)], color, pen)

    def circle(self, x, y, r, color=NAVY, pen=2.2):
        self.curve(lambda a: (x + r * math.cos(a) * 1.02, y + r * math.sin(a)), -1.8, 4.7, color, pen, 28)

    def box(self, x, y, w, h, color=RED, pen=2.4):
        self.stroke([(x, y + 2), (x + w, y - 1), (x + w + 2, y + h), (x - 1, y + h + 2), (x, y - 3)], color, pen)

    def mark(self, x, y, w, color=YELLOW, size=20):
        self.stroke([(x, y), (x + w, y - 2)], color, size, marker=True, shake=0.6, close=8)

    @property
    def ink(self) -> str:
        return json.dumps(self.strokes, separators=(",", ":"), ensure_ascii=False)

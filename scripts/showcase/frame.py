"""Turns the raw pictures into the ones of the README: rounded windows with a shadow, and the cover with a window, a tablet and a phone.

    uv run python scripts/showcase/frame.py /tmp/pictures-en docs/images/en"""

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

RAW, OUT = Path(sys.argv[1]), Path(sys.argv[2])
SINGLE = ["home", "home-lab", "page", "page-table", "page-chart", "page-dark", "handwriting-2", "bookings", "bands", "fermi", "density", "phonons", "xrd", "tools", "montecarlo", "pert", "gantt", "chat", "inventory", "sample", "gas", "gases", "budget", "calendar"]


def rounded(size, r):
    m = Image.new("L", (size[0] * 2, size[1] * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size[0] * 2 - 1, size[1] * 2 - 1), r * 2, fill=255)
    return m.resize(size, Image.LANCZOS)


def window(img, bar=True, r=16):
    """A window with its three dots."""
    h = 40 if bar else 0
    w = Image.new("RGBA", (img.width, img.height + h), (232, 235, 241, 255))
    if bar:
        g = ImageDraw.Draw(w)
        for k, c in enumerate(("#ff5f57", "#febc2e", "#28c840")):
            g.ellipse((20 + 26 * k, 13, 34 + 26 * k, 27), fill=c)
    w.paste(img, (0, h))
    edge = rounded(w.size, r)
    w.putalpha(edge)
    ring = ImageChops.subtract(edge, Image.new("L", w.size, 0))
    ImageDraw.Draw(w).rounded_rectangle((0, 0, w.width - 1, w.height - 1), r, outline=(120, 130, 150, 120), width=1)
    w.putalpha(ring)
    return w


def device(img, border, r, screen):
    w = Image.new("RGBA", (img.width + 2 * border, img.height + 2 * border), (24, 26, 32, 255))
    w.putalpha(rounded(w.size, r))
    pic = img.convert("RGBA")
    pic.putalpha(rounded(pic.size, screen))
    w.alpha_composite(pic, (border, border))
    return w


def put(canvas, img, at, blur=30, drop=18, dark=110):
    s = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    s.paste(Image.new("RGBA", img.size, (15, 20, 50, dark)), (at[0], at[1] + drop), img.getchannel("A"))
    canvas.alpha_composite(s.filter(ImageFilter.GaussianBlur(blur)))
    canvas.alpha_composite(img, at)


def load(name, width):
    i = Image.open(RAW / f"{name}.png").convert("RGB")
    return i.resize((width, round(i.height * width / i.width)), Image.LANCZOS)


def gradient(size):
    small = Image.new("RGB", (64, 36))
    for y in range(36):
        for x in range(64):
            a, b = x / 63, y / 35
            t = (a * 0.65 + b * 0.35)
            c = [round(p + (q - p) * t) for p, q in zip((59, 91, 219), (112, 72, 232))]
            glow = max(0, 1 - ((a - 0.15) ** 2 + (b - 0.1) ** 2) ** 0.5 / 0.7)
            small.putpixel((x, y), tuple(min(255, round(v + 60 * glow)) for v in c))
    return small.resize(size, Image.BICUBIC).convert("RGBA")


def save(img, name):
    OUT.mkdir(parents=True, exist_ok=True)
    img.save(OUT / f"{name}.webp", quality=88, method=6)
    print(name, (OUT / f"{name}.webp").stat().st_size // 1024, "kB", img.size)


cover = gradient((2400, 1380))
put(cover, window(load("page-chart", 1640)), (110, 110))
put(cover, device(load("handwriting-2", 900), 22, 44, 24), (1210, 330))
put(cover, device(load("phone-page", 330), 12, 52, 42), (2010, 600))
save(cover, "cover")

for n in SINGLE:
    if (RAW / f"{n}.png").exists():
        pic = window(load(n, 1600), bar=True)
        c = Image.new("RGBA", (pic.width + 80, pic.height + 90), (0, 0, 0, 0))
        put(c, pic, (40, 30), 18, 12, 80)
        save(c, n)

row = [device(load(n, 420), 14, 60, 48) for n in ("phone-home", "phone-chat", "phone-booking", "phone-dark")]
c = Image.new("RGBA", (sum(p.width for p in row) + 60 * 5, row[0].height + 110), (0, 0, 0, 0))
for k, p in enumerate(row):
    put(c, p, (60 + k * (p.width + 60), 40), 18, 12, 80)
save(c, "phones")

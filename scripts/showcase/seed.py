"""A made-up laboratory for the pictures of the README: the demo (scripts/demo.py), translated, plus a fuller notebook, week and budget.

    uv run --with matplotlib python scripts/showcase/seed.py en /tmp/show-en 8731     # fills /tmp/show-en and leaves the server on

Nobody here exists, and the shops, prices and licence numbers are invented."""

import io
import json
import math
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import demo  # noqa: E402
from hand import BLACK, GREEN, NAVY, RED, Hand  # noqa: E402
from words import Words  # noqa: E402

EN = sys.argv[1] == "en"
SAMPLES = demo.ROOT / "tests/data"
W = Words(EN)


def L(pt, en):
    return en if EN else pt


class Client(httpx.Client):
    def request(self, method, url, **kw):
        if kw.get("json") is not None:
            kw["json"] = W.say(kw["json"])
        if kw.get("data"):
            kw["data"] = {k: json.dumps(W.say(json.loads(v)), ensure_ascii=False) if k == "meta" else W.say(v) for k, v in kw["data"].items()}
        if EN and kw.get("files") and isinstance(kw["files"], list):  # the name of the sample inside the measurement file
            kw["files"] = [(k, (n, b.replace(b"Filme Fe3O4", b"Film Fe3O4") if isinstance(b, bytes) and n.endswith(".xrdml") else b, *t)) for k, (n, b, *t) in kw["files"]]
        return super().request(method, url, **kw)


def client(base, username=None):
    c = Client(base_url=base + "/api", timeout=60)
    if username:
        c.post("/auth/login", json={"username": username, "password": demo.PW}).raise_for_status()
        c.patch("/auth/me", json={"locale": "en" if EN else "pt-BR"}).raise_for_status()
    return c


plain_ok = demo.ok
demo.client = client
demo.ok = lambda r: W.unsay(plain_ok(r))
ok = plain_ok


def figure(draw, size=(7.2, 4.4)) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})
    f, ax = plt.subplots(figsize=size, dpi=150, layout="constrained")
    draw(ax)
    out = io.BytesIO()
    f.savefig(out, format="png")
    plt.close(f)
    return out.getvalue()


def diffractogram(*_) -> bytes:
    def draw(ax):
        rnd = random.Random(3)
        peaks = [(18.3, 8, "111"), (30.1, 30, "220"), (35.45, 100, "311"), (43.1, 20, "400"), (53.4, 10, "422"), (57.0, 30, "511"), (62.6, 40, "440")]
        xs = [15 + 0.03 * i for i in range(1800)]
        ax.plot(xs, [60 + 300 * math.exp(-(x - 15) / 8) + sum(11 * h * math.exp(-((x - p) / 0.22) ** 2) for p, h, _ in peaks) + rnd.gauss(0, 7) for x in xs], lw=1, color="#3b5bdb")
        for p, h, n in peaks:
            ax.text(p, 11 * h + 130, f"({n})", ha="center", fontsize=9, color="#495057")
        ax.set(xlabel="2θ (°)", ylabel=L("Intensidade (contagens)", "Intensity (counts)"), xlim=(15, 69), ylim=(0, 1350), title=L("Fe₃O₄ / Si(100) #12, Cu Kα", "Fe₃O₄ / Si(100) #12, Cu Kα"))
    return figure(draw)


demo.tiny_png = diffractogram


# ---------------------------------------------------------------- blocks of a page


def text(s: str) -> list:
    """`**bold**` and `$formula$` inside a sentence."""
    out = []
    for i, part in enumerate(s.split("$")):
        if i % 2:
            out.append({"type": "mathInline", "props": {"latex": part}})
            continue
        out += [{"type": "text", "text": t, "styles": {"bold": True} if j % 2 else {}} for j, t in enumerate(part.split("**")) if t]
    return out


n_block = 0


def block(kind, content=None, **props):
    global n_block
    n_block += 1
    return {"id": f"b{n_block}", "type": kind, "props": props, **({"content": content if isinstance(content, (list, dict)) else text(content)} if content is not None else {}), "children": []}


def h(s, level=2): return block("heading", s, level=level)
def p(s): return block("paragraph", s)
def todo(s, done=False): return block("checkListItem", s, checked=done)
def bullet(s): return block("bulletListItem", s)
def ref(kind, i, label, used=""): return {"type": "ref", "props": {"kind": kind, "id": i, "label": label, "used": used}}


def film_drawing() -> str:
    """The stack of layers and the sample in the magnetometer, by hand."""
    d = Hand(11)
    d.write(30, 42, L("montagem da amostra", "how the sample is mounted"), 25, BLACK)
    for k, (name, color, hgt) in enumerate([("Fe_3O_4  (24 nm)", RED, 34), ("SiO_2", GREEN, 22), ("Si(100)", NAVY, 62)]):
        y = 90 + [0, 34, 56][k]
        d.box(60, y, 230, hgt, color, 2.2)
        d.arrow((372, y + hgt / 2), (306, y + hgt / 2), color)
        d.write(380, y + hgt / 2 + 7, name, 20, color)
    for x in range(72, 285, 15):
        d.line((x, 120), (x + 9, 95), RED, 1.3)
    d.arrow((90, 270), (260, 270), BLACK)
    d.write(130, 306, "H = 1 kOe", 23, BLACK)
    d.circle(655, 160, 62, NAVY)
    d.circle(655, 160, 44, NAVY)
    d.box(642, 138, 26, 44, RED, 2)
    d.write(L(572, 594), 262, L("bobinas do SQUID", "SQUID coils"), 19, NAVY)
    d.arrow((655, 246), (655, 228), NAVY)
    return d.ink


def book_one() -> str:
    d = Hand(5)
    end = d.write(60, 70, L("12/12   Filme #12: M(T) no SQUID", "12 Dec   Film #12: M(T) on the SQUID"), 30, BLACK, 2.8)
    d.mark(58, 60, end - 56)
    for i, s in enumerate(L(["resfriar sem campo até 5 K  (ZFC)", "ligar 1 kOe e medir subindo até 300 K", "voltar a 5 K com campo ligado  (FC)"],
                            ["cool down to 5 K with no field  (ZFC)", "turn on 1 kOe, measure up to 300 K", "back to 5 K with the field on  (FC)"])):
        d.write(84, 138 + 34 * i, f"{i + 1}. {s}", 25)
    d.write(60, 242, L("abaixo de ~125 K a curva despenca:", "below ~125 K the curve drops:"), 25)
    end = d.write(60, 278, L("é a transição de Verwey!", "this is the Verwey transition!"), 28, RED, 2.6)
    d.line((60, 290), (end, 287), RED, 2.6)
    # M(T), drawn by hand
    ox, oy = 110, 640
    d.arrow((ox, oy + 10), (ox, oy - 280), BLACK)
    d.arrow((ox - 10, oy), (ox + 470, oy), BLACK)
    d.write(ox - 58, oy - 262, "M", 28, BLACK)
    d.write(ox + 448, oy + 38, "T (K)", 25, BLACK)

    def m(t, low):
        return 215 * (1 - (t / 860) ** 1.5) * (1 - low / (1 + math.exp((t - 122) / 4)))
    d.curve(lambda t: (ox + t * 1.45, oy - m(t, 0.42)), 5, 300, NAVY)
    d.curve(lambda t: (ox + t * 1.45, oy - m(t, 0.2)), 5, 300, RED)
    for y in range(int(oy - 235), oy, 18):
        d.line((ox + 178, y), (ox + 178, y + 8), GREEN, 1.8)
    d.write(ox + 140, oy + 40, "T_V ≈ 125 K", 25, GREEN)
    d.write(ox + 26, oy - 128, "ZFC", 23, NAVY)
    d.write(ox + 40, oy - 196, "FC", 23, RED)
    d.arrow((ox + 455, oy - 210), (ox + 395, oy - 182), BLACK, 1.8)
    d.write(ox + 462, oy - 232, L("ferrimagneto", "ferrimagnet"), 22, BLACK)
    d.write(ox + 462, oy - 200, "T_C = 858 K", 22, BLACK)
    d.write(60, 750, L("ajuste, T > T_V:", "fit above T_V:"), 25)
    end = d.write(350, 750, "M = M_0 [ 1 - (T/T_C)^3^/^2 ]", 27, RED, 2.5)
    d.box(332, 710, end - 312, 58)
    d.write(60, 818, L("M_0 = 471 ± 6  emu/cm^3", "M_0 = 471 ± 6  emu/cm^3"), 26)
    d.write(450, 818, L("(bulk: 480, ok!)", "(bulk: 480, good!)"), 24, GREEN)
    d.write(60, 886, L("Amanhã:", "Tomorrow:"), 27, BLACK, 2.6)
    for i, s in enumerate(L(["repetir com 100 Oe", "medir M(H) a 5 K e a 300 K", "ver o campo coercivo com a Carla"], ["repeat at 100 Oe", "measure M(H) at 5 K and 300 K", "ask Clara about the coercive field"])):
        d.box(76, 903 + 34 * i, 17, 17, NAVY, 1.9)
        d.write(108, 920 + 34 * i, s, 24)
    d.stroke([(78, 911), (84, 919), (101, 895)], GREEN, 2.8)
    return d.ink


def book_two() -> str:
    d = Hand(23)
    end = d.write(60, 74, L("Estrutura: espinélio inverso", "Structure: inverse spinel"), 32, BLACK, 2.8)
    d.mark(58, 64, end - 56)
    ox, oy, a, s = 110, 400, 210, (92, -70)
    c = [(ox, oy), (ox + a, oy), (ox + a, oy - a), (ox, oy - a)]
    b = [(x + s[0], y + s[1]) for x, y in c]
    for q in (c, b):
        for i in range(4):
            d.line(q[i], q[(i + 1) % 4])
    for u, v in zip(c, b):
        d.line(u, v)
    for x, y in c + b:
        d.circle(x, y, 10, RED, 2.6)
    for x, y in ((ox + a / 2, oy - a / 2), (ox + a / 2 + s[0], oy - a / 2 + s[1]), (ox + a / 2 + s[0] / 2, oy + s[1] / 2), (ox + a / 2 + s[0] / 2, oy - a + s[1] / 2)):
        d.circle(x, y, 8, GREEN, 2.4)
    d.write(ox + 62, oy + 42, "a = 8.396 Å", 25) if EN else d.write(ox + 62, oy + 42, "a = 8,396 Å", 25)
    d.circle(500, 190, 9, RED, 2.6)
    d.write(524, 198, "Fe^3^+  (A)", 25, RED)
    d.circle(500, 236, 8, GREEN, 2.4)
    d.write(524, 244, "Fe^2^+ / Fe^3^+  (B)", 25, GREEN)
    d.write(490, 302, L("spins de A e B", "A and B spins are"), 24)
    d.write(490, 334, L("são opostos:", "opposite:"), 24)
    for k, x in enumerate((508, 544, 580, 616)):
        d.arrow((x, 356), (x, 412), GREEN, 2.6) if k % 2 else d.arrow((x, 412), (x, 356), RED, 2.6)
    d.write(60, 516, L("Tamanho do cristalito (Scherrer):", "Crystallite size (Scherrer):"), 27, BLACK, 2.6)
    d.write(84, 576, "D =", 29)
    d.write(150, 556, "0.9 · 1.5406" if EN else "0,9 · 1,5406", 25)
    d.line((146, 570), (330, 569))
    d.write(152, 600, "0.0061 · cos 17.7°" if EN else "0,0061 · cos 17,7°", 24)
    d.write(392, 576, "≈ 239 Å", 29)
    end = d.write(560, 577, "D ≈ 24 nm", 26, RED, 2.6)
    d.box(542, 538, end - 524, 58)
    d.write(60, 682, L("Confere com o AFM?  grãos de ~30 nm  →  ok", "Agrees with AFM?  ~30 nm grains  →  ok"), 25)
    d.write(60, 754, L("Próximos filmes", "Next films"), 27, BLACK, 2.6)
    for i, row in enumerate([("#13", "10 nm", "400 °C"), ("#14", "40 nm", "400 °C"), ("#15", "40 nm", "600 °C")]):
        for x, s in zip((84, 190, 320), row):
            d.write(x, 806 + 40 * i, s, 25)
    d.line((70, 772), (440, 770), NAVY, 1.8)
    for x in (172, 300):
        d.line((x, 776), (x, 900), NAVY, 1.6)
    return d.ink


def sheet(i, ink, paper="ruled", title=""):
    return {"id": f"f{i:011d}", "type": "sheet", "props": {"paper": paper, **({"ink": ink} if ink else {}), **({"title": title} if title else {})}, "children": []}


def films_base(day) -> str:
    """A table inside the page: the films of this series."""
    stages = [("grow", L("Crescendo", "Growing"), "yellow"), ("xrd", L("No difratômetro", "At the XRD"), "blue"), ("squid", L("No SQUID", "At the SQUID"), "violet"), ("done", L("Pronto", "Done"), "green")]
    fields = [{"id": "n", "name": L("Filme", "Film"), "type": "text"}, {"id": "s", "name": L("Etapa", "Stage"), "type": "select", "options": [{"id": a, "name": b, "color": c} for a, b, c in stages]},
              {"id": "e", "name": L("Espessura", "Thickness"), "type": "number", "unit": "nm"}, {"id": "t", "name": L("Recozimento", "Annealing"), "type": "number", "unit": "°C"},
              {"id": "v", "name": "T_V", "type": "number", "unit": "K", "total": "mean"}, {"id": "d", "name": L("Data", "Date"), "type": "date"}]
    rows = [("#10", "done", "10", "400", "118±2", -20), ("#11", "done", "20", "400", "121±2", -15), ("#12", "squid", "24±1", "400", "125±1", -9), ("#13", "xrd", "40", "400", "", -4), ("#14", "xrd", "80", "400", "", -2), ("#15", "grow", "160", "600", "", 0)]
    return json.dumps({"title": L("Filmes desta série", "Films in this series"), "view": "table", "fields": fields,
                       "rows": [{"id": f"r{i}", "cells": {"n": L("Filme ", "Film ") + a, "s": s, "e": e, "t": t, "v": v, "d": day(x)}} for i, (a, s, e, t, v, x) in enumerate(rows)]}, ensure_ascii=False)


# ---------------------------------------------------------------- what goes beyond the demo


def more(A: str) -> None:
    admin, marcos, carla, joao = client(A), client(A, "marcos"), client(A, "carla"), client(A, "joao")
    admin.post("/auth/login", json={"username": "admin", "password": demo.PW}).raise_for_status()
    day = lambda n: (date.today() + timedelta(days=n)).isoformat()  # noqa: E731
    lab = next(x for x in ok(marcos.get("/labs")))["id"]
    ids = {u["username"]: u["id"] for u in ok(admin.get("/users"))}
    new = {}
    for u, name in (("ana", "Ana Ribeiro"), ("rafael", "Rafael Costa"), ("bia", "Beatriz Nunes")):
        ids[u] = ok(admin.post("/users", json={"username": u, "password": demo.PW, "full_name": name}))["id"]
        ok(admin.put(f"/labs/{lab}/members", json={"user_id": ids[u], "role": "member"}))
        new[u] = client(A, u)
    ana, rafael, bia = new.values()

    # ---- data: real outputs of Quantum ESPRESSO, as the programs write them
    files = lambda *ps: [("files", (q.name, q.read_bytes(), "application/octet-stream")) for q in ps]  # noqa: E731
    ok(joao.post("/data", params={"lab_id": lab}, files=files(SAMPLES / "si_fine.bands.out", SAMPLES / "si_fine.projwfc.out", *sorted((SAMPLES / "pdos_si").iterdir()))))
    ok(joao.post("/data", params={"lab_id": lab}, files=files(SAMPLES / "pb_fs.bxsf")))
    ok(joao.post("/data", params={"lab_id": lab}, files=files(SAMPLES / "si.rho.cube")))
    ok(joao.post("/data", params={"lab_id": lab}, files=files(*(SAMPLES / "phonon_si" / n for n in ("si.freq", "scf.out", "si.phdos")))))
    head = "[Header]\nTITLE,M(T) #12\nBYAPP,MPMS3, 1.2\n[Data]\nTime Stamp (sec),Temperature (K),Magnetic Field (Oe),DC Moment Free Ctr (emu)\n"
    rnd = random.Random(4)
    curve = head + "".join(f"{i},{t},1000,{4.2e-4 * (1 - (t / 858) ** 1.5) * (1 - 0.22 / (1 + math.exp((t - 122) / 3))) + rnd.gauss(0, 4e-7):.6e}\n" for i, t in enumerate(range(5, 301, 2)))
    ok(joao.post("/data", params={"lab_id": lab}, files=[("files", ("M_T_filme12.dat", curve.encode(), "text/plain"))]))
    data = {f"{d['title']} {d.get('filename', '')}".replace(" ", "_"): d["id"] for d in ok(joao.get("/data"))}
    mt = next(i for t, i in data.items() if "M_T_filme12" in t)
    xrd_data = next(i for t, i in data.items() if "XRD" in t)

    # ---- notebook
    tree = ok(joao.get("/notebook/tree"))["pages"]
    films = next(x["id"] for x in tree if x["title"] == W.say("Filmes finos de Fe3O4"))
    items = {i["name"]: i["id"] for i in ok(joao.get("/inventory/items"))}
    item = lambda pt: (items[W.say(pt)], W.say(pt))  # noqa: E731
    nitrate, film = item("Nitrato de ferro(III) nonaidratado"), item("Filme Fe3O4 / Si(100) #12")

    def page(who, title, blocks, parent=None, icon="", cover="", tags=(), body=""):
        e = ok(who.post("/entries", json={"title": title, "body": body or title, "blocks": json.dumps(blocks, ensure_ascii=False) if blocks else "", "parent_id": parent, "tags": list(tags)}))["id"]
        who.put(f"/entries/{e}/look", json={"icon": icon, "cover": cover}).raise_for_status()
        return e

    main = page(joao, L("Filme #12: da síntese à transição de Verwey", "Film #12: from synthesis to the Verwey transition"), [
        block("callout", L("**Objetivo:** ver se a tensão do substrato muda a temperatura da transição de Verwey ($T_V$) em filmes de magnetita.",
                           "**Goal:** find out whether substrate strain changes the Verwey transition temperature ($T_V$) of magnetite films."), icon="🎯", color="blue"),
        h(L("Síntese", "Synthesis")),
        block("paragraph", [*text(L("Dissolvi 8,08 g de ", "Dissolved 8.08 g of ")), ref("item", *nitrate), *text(L(" em etanol e depositei três camadas por spin coating (3000 rpm, 30 s). A amostra é o ", " in ethanol and spin-coated three layers (3000 rpm, 30 s). The sample is ")),
                            ref("item", *film), *text(".")]),
        todo(L("Limpar os substratos (acetona → isopropanol → N₂)", "Clean the substrates (acetone → isopropanol → N₂)"), True),
        todo(L("Recozer a 400 °C por 2 h em argônio", "Anneal at 400 °C for 2 h in argon"), True),
        todo(L("Medir a espessura por refletividade", "Measure the thickness by reflectivity")),
        block("base", data=films_base(day)),
        h(L("Magnetização", "Magnetization")),
        p(L("A queda perto de **125 K** é a transição de Verwey. Acima dela, os pontos seguem a lei de Bloch, com $T_C = 858$ K:", "The drop near **125 K** is the Verwey transition. Above it, the points follow Bloch's law, with $T_C = 858$ K:")),
        block("math", latex=r"M(T) = M_0\left[1 - \left(\frac{T}{T_C}\right)^{3/2}\right]"),
        block("chart", dataset=mt, title="M(T)"),
        h(L("Como a amostra foi montada", "How the sample was mounted")),
        block("sketch", ink=film_drawing(), height=330, paper="dots"),
        h(L("Raios X", "X-rays")),
        block("chart", dataset=xrd_data, title="XRD"),
        bullet(L("Todos os picos são do espinélio: nenhuma fase extra.", "All peaks belong to the spinel: no extra phase.")),
        bullet(L("Cristalitos de 24 nm pela equação de Scherrer.", "24 nm crystallites from the Scherrer equation.")),
    ], films, "🔬", "c2", ["Fe3O4", "SQUID", "XRD"], body=L("Filme #12: síntese, magnetização e raios X", "Film #12: synthesis, magnetization and X-rays") + f"\n\n[@{nitrate[1]}](/inventory/{nitrate[0]}) [@{film[1]}](/inventory/{film[0]})")
    book = page(joao, L("Caderno da bancada", "Bench notebook"), [sheet(1, book_one(), "ruled", "M(T)"), sheet(2, book_two(), "grid", L("Estrutura", "Structure")), sheet(3, "")], None, "✍️", "c4", [L("bancada", "bench")])
    page(joao, L("Protocolo: limpeza de substratos", "Protocol: substrate cleaning"), [h(L("Passos", "Steps")), *[block("numberedListItem", s) for s in L(["Acetona, 5 min no ultrassom", "Isopropanol, 5 min no ultrassom", "Secar com N₂"], ["Acetone, 5 min in the ultrasonic bath", "Isopropanol, 5 min in the ultrasonic bath", "Dry with N₂"])]], films, "🧼", "", [L("protocolo", "protocol")])
    page(joao, L("Artigo: ideias de figuras", "Paper: ideas for figures"), [bullet(L("Fig. 1: XRD das cinco espessuras", "Fig. 1: XRD of the five thicknesses")), bullet(L("Fig. 2: $T_V$ em função da espessura", "Fig. 2: $T_V$ against thickness"))], films, "📝", "c6")
    page(joao, L("Reuniões com a Carla", "Meetings with Clara"), [h(day(-6)), bullet(L("Crescer um filme de 160 nm", "Grow a 160 nm film"))], None, "🗓️", "c7")
    page(joao, L("Leituras", "Reading list"), [todo("Verwey, 1939", True), todo("Walz, 2002")], None, "📚", "c8")
    for e in (main, book):
        joao.put(f"/entries/{e}/favorite", json={"on": True}).raise_for_status()
    for e in (book, main, films):
        joao.post(f"/entries/{e}/seen").raise_for_status()

    # ---- a full week on the instruments (the next one, so that every time is still ahead)
    eq = {x["name"]: x["id"] for x in ok(marcos.get("/equipment"))}
    xrd = eq[W.say("Difratômetro de raios X")]
    for u in ("carla", "ana", "rafael", "bia"):
        ok(marcos.put(f"/equipment/{xrd}/training/{ids[u]}"))
    monday = 7 - date.today().weekday()
    who = {"joao": joao, "carla": carla, "ana": ana, "rafael": rafael, "bia": bia}
    for d, a, b, u, why, fine in [
        (0, 8, 10, "ana", L("Pós de ferrita de cobalto", "Cobalt ferrite powders"), 1), (0, 10, 13, "joao", L("Filmes #13 e #14", "Films #13 and #14"), 1), (0, 14, 17, "rafael", L("Ligas de Heusler", "Heusler alloys"), 1),
        (1, 9, 12, "bia", L("Nanopartículas, série B", "Nanoparticles, series B"), 1), (1, 13, 15, "carla", L("Padrão de silício", "Silicon standard"), 1), (1, 15, 18, "joao", L("Refletividade do #12", "Reflectivity of #12"), 0),
        (2, 8, 11, "rafael", L("Heusler recozidas", "Annealed Heusler"), 1), (2, 13, 16, "ana", L("Ferrita a 500 °C", "Ferrite at 500 °C"), 1),
        (3, 9, 11, "joao", L("Filme #15", "Film #15"), 0), (3, 11, 14, "bia", L("Nanopartículas, série C", "Nanoparticles, series C"), 1), (3, 15, 17, "carla", L("Aula prática", "Hands-on class"), 1),
        (4, 8, 12, "ana", L("Textura dos filmes", "Film texture"), 0), (4, 13, 16, "rafael", L("Última rodada", "Last round"), 1),
    ]:
        r = ok(who[u].post("/bookings", json={"equipment_id": xrd, "start": demo.at(monday + d, a), "end": demo.at(monday + d, b), "purpose": why}))
        if fine and r["status"] == "pending":
            ok(marcos.post(f"/bookings/{r['id']}/approve", json={"note": ""}))

    # ---- chat: people answering, reactions, something pinned
    group = next(c["id"] for c in ok(carla.get("/chat/conversations")) if c.get("title") == W.say("Grupo LMM"))
    ok(carla.post(f"/chat/conversations/{group}/members", json={"user_ids": [ids["ana"], ids["rafael"], ids["bia"]]}))

    def say(c, body):
        return ok(c.post(f"/chat/conversations/{group}/messages", data={"body": body}))
    def moment(ax):
        ts = [5 + 2.5 * i for i in range(119)]
        for low, color, name in ((0.42, "#1d4ed8", "ZFC"), (0.2, "#e8590c", "FC")):
            ax.plot(ts, [480 * (1 - (t / 858) ** 1.5) * (1 - low / (1 + math.exp((t - 122) / 3.5))) for t in ts], "o-", ms=3, lw=1, color=color, label=name)
        ax.axvline(125, color="#868e96", ls="--", lw=1)
        ax.text(129, 290, "$T_V$ = 125 K", color="#495057")
        ax.set(xlabel="T (K)", ylabel="M (emu/cm³)", title=L("Filme #12, 1 kOe", "Film #12, 1 kOe"))
        ax.legend(frameon=False, loc="lower right")
    ok(joao.post(f"/chat/conversations/{group}/messages", data={"body": L("Terminou a medida no SQUID:", "The SQUID run is done:")}, files=[("files", ("M_T_12.png", figure(moment, (6.4, 4)), "image/png"))]))
    a = say(joao, L("Pessoal, a transição apareceu! Queda nítida em $T_V \\approx 125$ K no filme #12 🎉", "Everyone, the transition is there! A clear drop at $T_V \\approx 125$ K in film #12 🎉"))
    b = say(carla, L("Que beleza! Coloca a curva no caderno e repete com 100 Oe, para ver se $T_V$ não muda com o campo.", "Beautiful! Put the curve in the notebook and repeat it at 100 Oe, to check that $T_V$ doesn't move with the field."))
    c = say(ana, L("Posso te passar meu horário de terça no SQUID, só preciso dele na quinta.", "You can have my Tuesday slot on the SQUID, I only need it on Thursday."))
    helium = say(marcos, L("O hélio chega amanhã às 9h. Quem for medir abaixo de 77 K, fala comigo antes 🙏", "Helium arrives tomorrow at 9. If you are measuring below 77 K, talk to me first 🙏"))
    for m, people in ((a, [(carla, "🎉"), (marcos, "🔥"), (bia, "🎉"), (ana, "🎉")]), (b, [(joao, "👍")]), (c, [(joao, "❤️")])):
        for x, emoji in people:
            ok(x.post(f"/chat/messages/{m['id']}/react", json={"emoji": emoji}))
    ok(carla.put(f"/chat/messages/{helium['id']}/pin", json={"pinned": True}))
    ok(joao.put("/chat/settings", json={"wallpaper": "dots", "accent": "indigo"}))
    d = ok(joao.post("/chat/direct", json={"user_id": ids["carla"]}))["id"]
    ok(carla.post(f"/chat/conversations/{d}/messages", data={"body": L("Li a introdução, ficou ótima. Deixei dois comentários.", "I read the introduction, it's great. I left two comments.")}))
    d = ok(joao.post("/chat/direct", json={"user_id": ids["ana"]}))["id"]
    ok(ana.post(f"/chat/conversations/{d}/messages", data={"body": L("Almoço ao meio-dia?", "Lunch at noon?")}))

    # ---- a budget with three prices for each thing
    shops = L(["QuimLab", "Reagentes do Vale", "Cristal Química", "Norte Química"], ["ChemHouse", "Valley Reagents", "Crystal Chemicals", "Northern Chemicals"])
    def cnpj(n):
        c = [9, 9, 9, 9, 9, 9, 9, n, 0, 0, 0, 1]
        for w in ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]):
            k = sum(a * b for a, b in zip(c, w)) % 11
            c.append(0 if k < 2 else 11 - k)
        return "".join(map(str, c))
    numbers = {s: cnpj(i + 1) for i, s in enumerate(shops)}
    for s in shops:
        ok(joao.post("/suppliers", json={"name": s, "cnpj": numbers[s], "email": f"{s.split()[0].lower()}@example.org", "sells": L("Reagentes e vidraria", "Reagents and glassware")}))
    bud = ok(joao.post("/budgets", json={"lab_id": lab, "title": L("Reagentes e substratos do semestre", "Reagents and substrates for the term")}))["id"]
    wanted = [(L("Etanol absoluto 99,8%", "Ethanol, absolute 99.8%"), 4, "L", (62.0, 71.5, 58.9)), (L("Nitrato de ferro(III) nonaidratado 98%", "Iron(III) nitrate nonahydrate 98%"), 500, "g", (0.84, 0.79, 0.92)),
              (L("Substrato Si(100) 10×10 mm", "Si(100) substrate 10×10 mm"), 25, "un" if not EN else "pc", (38.0, 41.0, 36.5)), (L("Cadinho de alumina 10 mL", "Alumina crucible 10 mL"), 6, "un" if not EN else "pc", (54.0, 49.9, 61.0)),
              (L("Luvas nitrílicas M, caixa com 100", "Nitrile gloves M, box of 100"), 10, L("cx", "box"), (39.9, 44.0, 42.5))]
    made = ok(joao.post(f"/budgets/{bud}/items", json={"text": "\n".join(f"{n}\t{q}\t{u}" for n, q, u, _ in wanted)}))["items"]
    for k, (it, (name, q, u, prices)) in enumerate(zip(made, wanted)):
        ok(joao.put(f"/budgets/items/{it['id']}", json={"name": name, "quantity": q, "unit": u, "why": L("Fornecedores que atendem a universidade", "Suppliers that already serve the university")}))
        for j, v in enumerate(prices):
            ok(joao.post(f"/budgets/items/{it['id']}/prices", data={"kind": "supplier", "supplier": shops[(j + k) % 4], "price": str(v), "day": day(-3 - j), "freight": str(15 + 5 * j), "cnpj": numbers[shops[(j + k) % 4]], "reason": L("Já atende o laboratório", "Already serves the laboratory")},
                          files={"file": ("proposta.pdf", demo.tiny_pdf("Proposta", [name]), "application/pdf")}))
    for c in (joao, marcos, carla):
        c.post("/notifications/read", json={}).raise_for_status()


def main() -> None:
    out, port = sys.argv[2], int(sys.argv[3])
    seeded = demo.seed

    def seed():
        seeded()
        more(demo.A)
        if W.missing:
            print("sem tradução:", *sorted(W.missing), sep="\n  ")
        (Path(out) / "ready").write_text("ok")
    demo.seed = seed
    sys.argv = ["demo", "--dir", out, "--ports", f"{port},{port + 1}"]
    demo.main()


if __name__ == "__main__":
    main()

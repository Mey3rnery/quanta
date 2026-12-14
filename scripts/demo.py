"""Two demo Quanta servers (two labs on different servers), already paired, with sample data.

    uv run python scripts/demo.py            # fresh demo
    uv run python scripts/demo.py --keep     # reuse the previous demo data

Server A (UFX): http://localhost:8701      Server B (UFY): http://127.0.0.1:8702
They use different host names on purpose: browsers share cookies between ports of the same
host, so this lets you stay logged in to both at the same time.

Data lives in ./demo-data (git-ignored). Ctrl+C stops both servers.
"""

import argparse
import os
import socket
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from quanta.core.tls import lan_ip

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "demo-data"
PORT_A, PORT_B = 8701, 8702
A = f"http://localhost:{PORT_A}"
B = f"http://127.0.0.1:{PORT_B}"


def port_in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0
PW = "demo1234"
TZ = ZoneInfo("America/Sao_Paulo")


def firewall_hint(port: str, ip: str) -> str:
    """Linux firewalls block phones by default; say how to open the port (needs the admin password)."""
    net = ip.rsplit(".", 1)[0] + ".0/24"

    def active(*cmd: str) -> bool:
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout.strip() in ("active", "running")
        except (OSError, subprocess.SubprocessError):
            return False

    if active("systemctl", "is-active", "ufw"):
        cmd = f"sudo ufw allow from {net} to any port {port} proto tcp"
    elif active("systemctl", "is-active", "firewalld"):
        cmd = f"sudo firewall-cmd --add-port={port.replace(':', '-')}/tcp"
    else:
        return ""
    return f"""
     ⚠ O firewall deste PC está ligado e bloqueia o celular. Libere a porta
       (só para a sua rede local; pede a senha de administrador uma vez):
         {cmd}"""


def start(name: str, url: str, port: int, host: str = "127.0.0.1", https: int | None = None) -> subprocess.Popen:
    env = {**os.environ, "QUANTA_PUBLIC_URL": url}
    env.pop("QUANTA_DATABASE_URL", None)
    log = open(DATA / f"{name}.log", "a")
    return subprocess.Popen(
        [sys.executable, "-m", "quanta.cli", "--data-dir", str(DATA / name), "serve", "--host", host, "--port", str(port),
         *(["--https-port", str(https)] if https else [])],
        env=env, stdout=log, stderr=log,
    )


def wait(url: str) -> None:
    for _ in range(80):
        try:
            if httpx.get(url + "/api/health", timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    sys.exit(f"server at {url} did not start; see {DATA}/*.log")


def client(base: str, username: str | None = None) -> httpx.Client:
    c = httpx.Client(base_url=base + "/api", timeout=20)
    if username:
        c.post("/auth/login", json={"username": username, "password": PW}).raise_for_status()
    return c


def ok(r: httpx.Response):
    if r.status_code >= 400:
        sys.exit(f"{r.request.method} {r.request.url}: {r.status_code} {r.text}")
    return r.json() if r.content else None


def at(days: int, hour: int) -> str:
    d = datetime.now(TZ).replace(hour=hour, minute=0, second=0, microsecond=0) + timedelta(days=days)
    return d.isoformat()


def tiny_png(w: int = 240, h: int = 160) -> bytes:
    """A small diffraction-like image, made without extra libraries."""
    import struct
    import zlib

    rows = []
    for y in range(h):
        row = bytearray([0])
        for x in range(w):
            r = ((x - w / 2) ** 2 + (y - h / 2) ** 2) ** 0.5
            v = int(255 * (0.5 + 0.5 * __import__("math").cos(r / 6)) * max(0.0, 1 - r / (w / 1.6)))
            row += bytes((v // 3, v // 2, v))
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def sticker_png(hue: int, label_bars: int) -> bytes:
    """Colorful 128×128 'sticker': a disc with stripes (no extra libraries)."""
    import colorsys
    import struct
    import zlib

    r, g, b = (int(255 * c) for c in colorsys.hsv_to_rgb(hue / 360, 0.65, 0.95))
    rows = []
    for y in range(128):
        row = bytearray([0])
        for x in range(128):
            d = ((x - 64) ** 2 + (y - 64) ** 2) ** 0.5
            if d < 56:
                stripe = (y // (128 // (label_bars * 2))) % 2 == 0
                row += bytes((r, g, b, 255)) if stripe else bytes((255, 255, 255, 255))
            elif d < 60:
                row += bytes((40, 40, 60, 255))
            else:
                row += bytes((0, 0, 0, 0))
        rows.append(bytes(row))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 128, 128, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def tiny_pdf(title: str, lines: list[str]) -> bytes:
    """One-page PDF with some text (no extra libraries)."""
    text = "BT /F1 18 Tf 60 760 Td (" + title + ") Tj ET\n" + "".join(
        f"BT /F1 11 Tf 60 {730 - 18 * i} Td ({ln}) Tj ET\n" for i, ln in enumerate(lines))
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}endstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out.encode("latin-1")))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out.encode("latin-1"))
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def seed_research(lab: int, ids: dict[str, int]) -> None:
    """A project with its plan half way through, advising, trainings, notices, safety and funds."""
    carla, joao, marcos = client(A, "carla"), client(A, "joao"), client(A, "marcos")
    day = lambda n: (datetime.now() + timedelta(days=n)).strftime("%Y-%m-%d")  # noqa: E731
    p = ok(carla.post("/research/projects", json={
        "name": "Transição de Verwey em filmes de Fe₃O₄", "goal": "Como a tensão do substrato muda a temperatura de transição dos filmes finos.",
        "lab_id": lab, "start": day(-40), "due": day(95), "team": [{"user_id": ids["joao"]}, {"user_id": ids["marcos"], "role": "viewer"}]}))
    rows = [
        ("F1", "Preparação", "phase", None, "", ""), ("A", "Revisão da literatura", "task", (8, 10, 15), "", "F1"),
        ("B", "Comprar alvo e substratos", "task", (10, 15, 40), "A SS+2", "F1"), ("C", "Treinamento no SQUID", "task", (1, 2, 5), "", "F1"),
        ("F2", "Amostras", "phase", None, "", ""), ("D", "Crescer os filmes (5 espessuras)", "task", (8, 12, 25), "B", "F2"),
        ("E", "Difração de raios X", "task", (3, 5, 10), "D SS+4", "F2"), ("M1", "Amostras aprovadas", "milestone", None, "D, E", ""),
        ("F3", "Medidas e análise", "phase", None, "", ""), ("G", "Magnetização × temperatura", "task", (8, 15, 30), "M1, C", "F3"),
        ("H", "Resistência × temperatura", "task", (5, 8, 15), "M1", "F3"), ("I", "Cálculo DFT+U da tensão", "task", (10, 20, 45), "A", "F3"),
        ("J", "Análise conjunta", "task", (5, 8, 15), "G, H, I", "F3"), ("K", "Escrever o artigo", "task", (12, 18, 40), "J SS+3", ""),
        ("M2", "Artigo submetido", "milestone", None, "J, K", ""),
    ]
    plan = ok(joao.post(f"/research/projects/{p['id']}/import", json=[
        {"key": k, "title": t, "kind": kind, "phase": phase, "after": [x.strip() for x in after.split(",") if x.strip()],
         **({"best": est[0], "days": est[1], "worst": est[2]} if est else {})} for k, t, kind, est, after, phase in rows]))
    ok(carla.put(f"/research/projects/{p['id']}/baseline"))
    year = datetime.now().year
    off = [d for y in (year, year + 1) for d in ok(carla.get(f"/research/holidays/{y}"))]
    ok(carla.put(f"/research/projects/{p['id']}/settings", json={**plan["settings"], "holidays": off, "push": True}))
    t = {x["title"]: x["id"] for x in plan["tasks"]}

    def up(title, **kw):
        ok(joao.patch(f"/research/tasks/{t[title]}", json=kw))

    me, boss = ids["joao"], ids["carla"]
    page = ok(joao.post("/entries", json={"title": "Crescimento dos filmes #8 a #12", "parent_id": p["page_id"], "body": "Magnetron sputtering a 400 °C. Espessuras: 10, 20, 40, 80 e 160 nm."}))["id"]
    up("Revisão da literatura", people=[me], status="done", started=day(-40), finished=day(-27))
    up("Comprar alvo e substratos", people=[me], status="done", started=day(-36), finished=day(-12), cost=4200)
    up("Treinamento no SQUID", people=[me])
    up("Crescer os filmes (5 espessuras)", people=[me], status="doing", started=day(-11), progress=60, pages=[page], checklist=[{"text": f"{n} nm", "done": n < 80} for n in (10, 20, 40, 80, 160)])
    up("Difração de raios X", people=[me], status="doing", started=day(-4), progress=20)
    up("Cálculo DFT+U da tensão", people=[boss], status="doing", started=day(-20), progress=40)
    for title, who in (("Magnetização × temperatura", [me]), ("Resistência × temperatura", [me]), ("Análise conjunta", [me, boss]), ("Escrever o artigo", [me, boss])):
        up(title, people=who)

    m = ok(carla.post("/research/mentorships", json={"person_id": me, "level": "masters", "topic": "Óxidos de ferro em filmes finos", "scholarship": "CNPq", "start": day(-300), "end": day(430)}))["id"]
    ok(carla.post("/research/deadlines", json={"student_id": me, "kind": "qualifying", "title": "", "date": day(48)}))
    ok(carla.post("/research/deadlines", json={"student_id": me, "kind": "report", "title": "relatório CNPq", "date": day(24)}))
    meet = ok(carla.post(f"/research/mentorships/{m}/meetings", json={"at": at(-6, 14), "notes": "Os filmes de 10 e 20 nm ficaram bons.\nFalta confirmar a espessura por refletividade."}))["id"]
    ok(carla.post(f"/research/mentorships/{m}/meetings", json={"at": at(2, 14)}))
    for title, due in (("Medir a espessura por refletividade", day(-1)), ("Mandar a Fig. 1 refeita", day(5))):
        ok(carla.post("/research/tasks", json={"title": title, "due": due, "mentorship_id": m, "meeting_id": meet, "people": [me]}))
    draft = ok(joao.post("/entries", json={"title": "Qualificação: introdução", "body": "## A transição de Verwey\n\nA magnetita muda de condutora para isolante perto de $T_V \\approx 120$ K."}))["id"]
    ok(joao.post(f"/research/pages/{draft}/review", json={"reviewer_id": boss, "message": "Primeira versão da introdução. Está no caminho certo?"}))

    ok(marcos.post("/team/notices", json={"lab_id": lab, "title": "Sem hélio líquido até sexta-feira", "level": "warn", "until": day(5), "body": "A entrega atrasou. As medidas no **SQUID** abaixo de 77 K ficam para a semana que vem."}))
    radio = ok(marcos.post(f"/team/courses?lab_id={lab}", json={"name": "Radioproteção", "valid_months": 12, "everyone": True}))["id"]
    safe = ok(marcos.post(f"/team/courses?lab_id={lab}", json={"name": "Segurança química", "valid_months": 24, "everyone": True}))["id"]
    for c, who, date in ((radio, me, day(-350)), (radio, boss, day(-100)), (safe, me, day(-200)), (safe, ids["marcos"], day(-800))):
        ok(marcos.put(f"/team/trainings/c{c}/{who}", data={"date": date}))
    eq = {x["name"]: x["id"] for x in ok(joao.get("/equipment"))}
    squid = next(i for n, i in eq.items() if "SQUID" in n.upper())
    ok(joao.post(f"/team/trainings/e{squid}/ask", json={"note": "para medir os filmes de Fe₃O₄"}))
    ok(marcos.post("/team/loans", json={"lab_id": lab, "what": "Multímetro Keithley 2000", "person_id": me, "taken": day(-20), "due": day(3)}))
    ok(marcos.post("/team/loans", json={"lab_id": lab, "what": "Garrafa de LN₂ de 25 L", "outside": "Laboratório de Óptica (UFY)", "contact": "ramal 4021", "taken": day(-30), "due": day(-2)}))
    doc = ok(marcos.post("/team/documents", json={"lab_id": lab, "kind": "pop", "title": "Uso do forno tubular", "number": "POP-07", "must_read": True}))["id"]
    ok(marcos.post(f"/team/documents/{doc}/file", files={"file": ("pop-07.pdf", tiny_pdf("POP-07", ["1. Verifique o fluxo de argônio.", "2. Suba a no máximo 10 °C/min."]), "application/pdf")}))
    ok(marcos.post("/team/documents", json={"lab_id": lab, "kind": "license", "title": "Licença de fontes seladas", "number": "CNEN 00000", "expires": day(21)}))
    ok(joao.post("/team/incidents", json={"lab_id": lab, "kind": "near_miss", "at": at(-3, 16), "place": "capela 2", "description": "Frasco de acetona aberto perto da placa de aquecimento ligada.", "action": "Placa desligada. Sugestão: placa só na capela 1."}))
    for month, dose in ((1, 0.2), (2, 0.1), (3, 0.3)):
        ok(marcos.put(f"/team/doses?lab_id={lab}", json={"user_id": me, "month": f"{year}-{month:02d}-01", "body": dose, "hands": dose * 4}))
    ok(marcos.post(f"/team/ppe?lab_id={lab}", json={"user_id": me, "item": "Óculos de segurança", "ca": "00000", "date": day(-290)}))
    grant = ok(marcos.post("/team/grants", json={"lab_id": lab, "name": "Universal: óxidos magnéticos", "agency": "CNPq", "number": "000000/2025-0", "holder_id": boss, "project_id": p["id"],
                                                 "budgets": {"material": 30000, "equipment": 45000, "travel": 8000}, "start": day(-200), "end": day(50)}))["id"]
    ok(carla.post(f"/team/grants/{grant}/expenses", data={"date": day(-60), "description": "Passagem para o encontro da SBF", "value": "1850", "category": "travel"}))
    for i, o in enumerate(ok(marcos.get("/inventory/orders"))):
        if i < 2:
            ok(marcos.put(f"/team/orders/{o['id']}/grant", json={"grant_id": grant, "category": "material"}))


def seed() -> None:
    # ---------------- server A: Física – UFX
    a = client(A)
    ok(a.post("/auth/setup", json={"username": "admin", "password": PW, "full_name": "Admin UFX"}))
    ok(a.put("/federation/instance", json={"name": "Física – UFX"}))
    ids = {}
    for u, name in [("carla", "Carla Mendes"), ("marcos", "Marcos Lima"), ("joao", "João Souza")]:
        ids[u] = ok(a.post("/users", json={"username": u, "password": PW, "full_name": name}))["id"]
    lmm = ok(a.post("/labs", json={"name": "Laboratório de Materiais Magnéticos", "code": "LMM", "location": "Bloco C, sala 104"}))
    for u, role in [("carla", "head"), ("marcos", "technician"), ("joao", "member")]:
        ok(a.put(f"/labs/{lmm['id']}/members", json={"user_id": ids[u], "role": role}))

    marcos = client(A, "marcos")
    xrd = ok(marcos.post("/equipment", json={
        "lab_id": lmm["id"], "name": "Difratômetro de raios X", "category": "Difração", "manufacturer": "Bruker",
        "model": "D8 Advance", "location": "Sala 104", "responsible_id": ids["marcos"], "requires_training": True,
        "max_booking_hours": 4, "shared_with_partners": True, "description": "Cu Kα, Bragg-Brentano."}))
    squid = ok(marcos.post("/equipment", json={
        "lab_id": lmm["id"], "name": "Magnetômetro SQUID-VSM", "category": "Magnetometria",
        "manufacturer": "Quantum Design", "model": "MPMS3", "max_booking_hours": 48, "shared_with_partners": True}))
    ok(marcos.post("/equipment", json={
        "lab_id": lmm["id"], "name": "PPMS DynaCool", "category": "Transporte", "manufacturer": "Quantum Design",
        "status": "maintenance", "status_note": "Troca do compressor de hélio", "shared_with_partners": True}))
    ok(marcos.post("/equipment", json={"lab_id": lmm["id"], "name": "Forno tubular (uso interno)", "approval_policy": "none"}))
    ok(marcos.put(f"/equipment/{xrd['id']}/training/{ids['joao']}"))
    ok(marcos.post("/inventory/orders", json={"lab_id": lmm["id"], "name": "Alvo de Fe₃O₄ 99,9% (2 pol)", "kind": "material", "quantity": 1, "unit": "un", "price": 4200}))
    seed_research(lmm["id"], ids)

    joao = client(A, "joao")
    b1 = ok(joao.post("/bookings", json={"equipment_id": xrd["id"], "start": at(1, 9), "end": at(1, 12),
                                        "purpose": "XRD da amostra LMM-042"}))
    ok(marcos.post(f"/bookings/{b1['id']}/approve", json={"note": "Porta-amostra na bancada."}))
    ok(joao.post("/bookings", json={"equipment_id": squid["id"], "start": at(2, 14), "end": at(3, 10),
                                   "purpose": "M(T) ZFC/FC 5–300 K"}))

    # ---------------- maintenance on server A
    ok(marcos.post(f"/equipment/{xrd['id']}/plans", json={
        "title": "Limpeza e alinhamento do goniômetro", "interval_days": 90, "warn_days": 14,
        "last_done_at": (datetime.now(TZ) - timedelta(days=97)).isoformat(),
        "checklist": ["Limpar trilhos", "Verificar zero do goniômetro", "Medir padrão de Si"]}))
    ok(marcos.post(f"/equipment/{xrd['id']}/plans", json={
        "kind": "calibration", "title": "Calibração com padrão NIST LaB6", "interval_days": 365,
        "last_done_at": (datetime.now(TZ) - timedelta(days=200)).isoformat()}))
    ok(marcos.post(f"/equipment/{squid['id']}/plans", json={
        "title": "Troca do óleo do compressor", "interval_hours": 2000, "interval_days": 365}))
    ok(joao.post(f"/equipment/{xrd['id']}/tickets", json={
        "title": "Ruído estranho no shutter", "severity": "medium",
        "description": "Desde ontem o shutter faz um clique alto ao abrir."}))
    import math
    import random

    rnd = random.Random(42)
    he = ok(marcos.post(f"/equipment/{squid['id']}/sensors", json={
        "name": "Nível de hélio líquido", "unit": "%", "warn_low": 30, "alarm_low": 20}))
    vac = ok(marcos.post(f"/equipment/{xrd['id']}/sensors", json={
        "name": "Pressão do tubo", "unit": "mbar", "warn_high": 1e-5, "alarm_high": 1e-4, "log_scale": True}))
    now = datetime.now(TZ)
    he_pts = [{"at": (now - timedelta(hours=h)).isoformat(),
               "value": round(45 + 3.6 * h / 24 + rnd.gauss(0, 0.4), 2)} for h in range(7 * 24, -1, -1)]
    vac_pts = [{"at": (now - timedelta(hours=h)).isoformat(),
                "value": 2e-7 * 10 ** ((7 * 24 - h) / (7 * 24) * 0.9) * (1 + rnd.gauss(0, 0.05))} for h in range(7 * 24, -1, -1)]
    for ch, pts in ((he, he_pts), (vac, vac_pts)):
        r = httpx.post(A + "/api/sensors/ingest", json={"readings": pts}, headers={"Authorization": f"Bearer {ch['token']}"})
        ok(r)
    assert math.isfinite(vac_pts[-1]["value"])

    # ---------------- inventory on server A
    from datetime import date

    today = date.today()
    sala = ok(marcos.post("/inventory/locations", json={"lab_id": lmm["id"], "name": "Sala 104", "kind": "room"}))
    loc = {name: ok(marcos.post("/inventory/locations", json={"lab_id": lmm["id"], "name": name, "kind": kind,
                                                             "parent_id": sala["id"]}))["id"]
           for name, kind in [("Armário de inflamáveis", "cabinet"), ("Armário de ácidos", "cabinet"),
                              ("Geladeira", "fridge"), ("Dessecador", "desiccator"), ("Gaveta de consumíveis", "drawer")]}
    chem = [
        ("Acetona P.A.", "67-64-1", "C3H6O", 2500, "mL", 500, 600, "Armário de inflamáveis", ["GHS02", "GHS07"], "H225 H319 H336", True),
        ("Etanol absoluto", "64-17-5", "C2H6O", 300, "mL", 500, 400, "Armário de inflamáveis", ["GHS02", "GHS07"], "H225 H319", False),
        ("Ácido nítrico 65%", "7697-37-2", "HNO3", 900, "mL", 200, -5, "Armário de ácidos", ["GHS03", "GHS05"], "H272 H290 H314", True),
        ("Nitrato de ferro(III) nonaidratado", "7782-61-8", "Fe(NO3)3·9H2O", 180, "g", 50, 20, "Dessecador", ["GHS03", "GHS07"], "H272 H315 H319", False),
        ("Hexaboreto de lantânio (padrão NIST 660c)", "12008-21-8", "LaB6", 4.2, "g", 1, None, "Dessecador", [], "", False),
        ("Ácido oleico", "112-80-1", "C18H34O2", 450, "mL", 100, 300, "Geladeira", [], "", False),
    ]
    made = {}
    for name, cas, formula, qty, unit, mn, exp, where, ghs, h, controlled in chem:
        made[name] = ok(marcos.post("/inventory/items", json={
            "lab_id": lmm["id"], "kind": "chemical", "name": name, "cas": cas, "formula": formula, "quantity": qty,
            "unit": unit, "min_quantity": mn, "expiry_date": str(today + timedelta(days=exp)) if exp is not None else None,
            "location_id": loc[where], "hazards": ghs, "hazard_statements": h, "controlled": controlled,
            "supplier": "Sigma-Aldrich" if "NIST" not in name else "NIST", "lot": f"L{abs(hash(name)) % 90000 + 10000}"}))
    ok(joao.post(f"/inventory/items/{made['Acetona P.A.']['id']}/movements", json={"kind": "use", "amount": 150, "note": "limpeza de substratos"}))
    ok(joao.post(f"/inventory/items/{made['Nitrato de ferro(III) nonaidratado']['id']}/movements", json={"kind": "use", "amount": 8.08, "note": "síntese sol-gel Fe3O4, lote 12"}))
    for name, qty, unit, mn in [("Luvas nitrílicas M (caixa)", 3, "cx", 2), ("Substratos Si(100) 1×1 cm", 40, "un", 10),
                                ("Porta-amostras de quartzo para SQUID", 1, "un", 2)]:
        ok(marcos.post("/inventory/items", json={"lab_id": lmm["id"], "kind": "consumable", "name": name, "quantity": qty,
                                                "unit": unit, "min_quantity": mn, "location_id": loc["Gaveta de consumíveis"]}))
    film = ok(joao.post("/inventory/items", json={"lab_id": lmm["id"], "kind": "sample", "name": "Filme Fe3O4 / Si(100) #12",
                                          "quantity": 1, "unit": "un", "location_id": loc["Dessecador"],
                                          "parent_id": made["Nitrato de ferro(III) nonaidratado"]["id"],
                                          "notes": "Sol-gel, 3 camadas, recozido 400 °C / 2 h em Ar. XRD agendado."}))
    # the family of the film: cut in two, one of them annealed again
    piece, _ = ok(joao.post(f"/inventory/items/{film['id']}/derive", json={
        "names": ["Filme #12-a", "Filme #12-b"], "step": "Corte", "details": "serra de diamante, 5×5 mm", "date": datetime.now().date().isoformat()}))
    ok(joao.post(f"/inventory/items/{piece['id']}/derive", json={
        "names": ["Filme #12-a (600 °C)"], "step": "Recozimento", "details": "600 °C por 1 h em Ar", "date": datetime.now().date().isoformat()}))
    # a common storage mistake, so the incompatibility warning shows up
    ok(marcos.post("/inventory/items", json={"lab_id": lmm["id"], "kind": "chemical", "name": "Hidróxido de sódio (lentilhas)",
                                            "cas": "1310-73-2", "formula": "NaOH", "quantity": 500, "unit": "g",
                                            "location_id": loc["Armário de ácidos"], "hazards": ["GHS05"],
                                            "hazard_statements": "H290 H314", "supplier": "Synth"}))
    # purchase orders: one received (gives the acetone a price), one bought, one waiting for approval
    o = ok(joao.post("/inventory/orders", json={"lab_id": lmm["id"], "item_id": made["Acetona P.A."]["id"], "name": "Acetona P.A.",
                                               "cas": "67-64-1", "quantity": 1000, "unit": "mL", "packages": 2,
                                               "reason": "limpeza de substratos e síntese"}))
    for sup, price in [("Synth", 96.0), ("Dinâmica", 88.5), ("Sigma-Aldrich", 310.0)]:
        o = ok(joao.post(f"/inventory/orders/{o['id']}/quotes", data={"supplier": sup, "price": str(price)}))
    ok(marcos.post(f"/inventory/orders/{o['id']}/step", json={"action": "approve", "quote_id": o["quotes"][1]["id"]}))
    ok(marcos.post(f"/inventory/orders/{o['id']}/step", json={"action": "ordered", "reference": "NF 20931"}))
    ok(marcos.post(f"/inventory/orders/{o['id']}/step", json={"action": "receive", "lot": "D7731",
                                                             "expiry_date": str(today + timedelta(days=700))}))
    ok(joao.post(f"/inventory/items/{made['Acetona P.A.']['id']}/movements", json={"kind": "use", "amount": 400, "note": "limpeza de substratos"}))
    o = ok(marcos.post("/inventory/orders", json={"lab_id": lmm["id"], "item_id": made["Etanol absoluto"]["id"], "name": "Etanol absoluto",
                                                 "cas": "64-17-5", "quantity": 1000, "unit": "mL", "supplier": "Synth", "price": 72.0,
                                                 "reason": "estoque abaixo do mínimo"}))
    ok(marcos.post(f"/inventory/orders/{o['id']}/step", json={"action": "ordered", "reference": "empenho 2026NE000412"}))
    o = ok(joao.post("/inventory/orders", json={"lab_id": lmm["id"], "name": "Óxido de gálio 99,99%", "cas": "12024-21-4",
                                               "kind": "chemical", "quantity": 25, "unit": "g", "price": 1450.0,
                                               "reason": "substrato para filmes de Ga2O3 (projeto de óxidos)"}))
    for sup, price in [("Sigma-Aldrich", 1480.0), ("Alfa Aesar", 1390.0)]:
        ok(joao.post(f"/inventory/orders/{o['id']}/quotes", data={"supplier": sup, "price": str(price), "notes": "prazo 45 dias" if "Alfa" in sup else ""}))

    cofre = ok(marcos.post("/inventory/locations", json={"lab_id": lmm["id"], "name": "Cofre de fontes (blindado)", "kind": "safe",
                                                        "parent_id": sala["id"]}))["id"]
    for name, iso, act, unit, ref, serial, leak in [
        ("Fonte de calibração Am-241 (alfa)", "Am-241", 37, "kBq", "2016-05-10", "AMR-33/0912", 200),
        ("Fonte gama Cs-137", "Cs-137", 10, "µCi", "2009-03-02", "CDR-4471", 12),
        ("Fonte Co-57 para Mössbauer (matriz de Rh)", "Co-57", 50, "mCi", "2026-01-15", "MCo7.114", 90),
    ]:
        ok(marcos.post("/inventory/items", json={
            "lab_id": lmm["id"], "kind": "radioactive", "name": name, "quantity": 1, "unit": "un", "location_id": cofre,
            "supplier": "Eckert & Ziegler" if "Mössbauer" not in name else "Ritverc",
            "extra": {"isotope": iso, "activity": act, "activity_unit": unit, "activity_date": ref, "sealed": True,
                      "serial": serial, "license": "CNEN AP-0187/2024", "leak_test_due": str(today + timedelta(days=leak))}}))
    for name, comp, form, qty, unit, purity, dims in [
        ("Gadolínio metálico", "Gd", "ingot", 25, "g", "99,9 % (REO)", ""),
        ("Óxido de neodímio", "Nd2O3", "powder", 100, "g", "99,99 %", ""),
        ("Alvo de sputtering Ni80Fe20 (permalloy)", "Ni80Fe20", "target", 1, "un", "99,95 %", "Ø 2″ × 3 mm, colado em Cu"),
        ("Substrato SrTiO3", "SrTiO3", "substrate", 12, "un", "", "10×10×0,5 mm, uma face polida"),
    ]:
        ok(marcos.post("/inventory/items", json={
            "lab_id": lmm["id"], "kind": "material", "name": name, "quantity": qty, "unit": unit, "purity": purity,
            "location_id": loc["Dessecador"], "extra": {"composition": comp, "form": form, "dimensions": dims,
                                                       **({"orientation": "(100)"} if form == "substrate" else {})}}))
    for name, ver, seats, exp, server in [("VASP", "6.4.3", 4, 400, ""), ("Mathematica", "14.1", 10, 21, "licencas.fis.ufx.br")]:
        ok(marcos.post("/inventory/items", json={
            "lab_id": lmm["id"], "kind": "software", "name": name, "quantity": seats, "unit": "un",
            "expiry_date": str(today + timedelta(days=exp)),
            "extra": {"version": ver, "seats": seats, "license_server": server, "holders": "grupo de teoria e simulação"}}))

    # ---------------- computing on server A
    carla = client(A, "carla")
    dirac = ok(marcos.post("/compute/resources", json={
        "lab_id": lmm["id"], "name": "Cluster Dirac", "kind": "cluster", "hostname": "dirac.fis.ufx.br", "scheduler": "slurm",
        "cores": 768, "gpus": 8, "gpu_model": "A100 40GB", "memory_gb": 6144, "monthly_core_hours": 250000,
        "description": "12 nós × 64 núcleos + 2 nós com 4 GPUs. Fila 'long' até 7 dias."}))
    ctoken = ok(marcos.post(f"/compute/resources/{dirac['id']}/token"))["token"]
    lines, n = [], 5000
    now_l = datetime.now(TZ).replace(tzinfo=None)
    for who, acct, names, scale in [("joao.s", "fis-dft", ["relax_Fe3O4", "scf_NiO_U5", "bands_Fe3O4", "phonons_CoFe2O4"], 1.0),
                                    ("carla.m", "fis-mc", ["ising3d_L64", "heisenberg_L48", "wl_dos"], 0.6),
                                    ("lucas_ext", "visitante", ["test_mpi"], 0.1)]:
        for k in range(int(140 * scale)):
            end = now_l - timedelta(hours=rnd.uniform(1, 24 * 150))
            dur = timedelta(hours=rnd.choice([0.5, 2, 6, 12, 24, 48, 72]))
            cores = rnd.choice([16, 32, 64, 128])
            gpu = "gres/gpu=2," if rnd.random() < 0.12 else ""
            state = rnd.choices(["COMPLETED", "FAILED", "TIMEOUT", "CANCELLED by 1001"], [85, 6, 5, 4])[0]
            n += 1
            lines.append(f"{n}|{who}|{rnd.choice(names)}|{acct}|{(end - dur).isoformat(timespec='seconds')}|"
                         f"{end.isoformat(timespec='seconds')}|{cores}|billing={cores},cpu={cores},{gpu}node=1|{state}")
    lines.append(f"{n + 1}|joao.s|md_long|fis-dft|{(now_l - timedelta(hours=5)).isoformat(timespec='seconds')}|Unknown|256|cpu=256|RUNNING")
    ok(httpx.post(A + "/api/compute/ingest/sacct", content="\n".join(lines),
                  headers={"Authorization": f"Bearer {ctoken}", "Content-Type": "text/plain"}))
    ok(joao.post(f"/compute/resources/{dirac['id']}/accounts", json={"remote_username": "joao.s"}))
    ok(marcos.post(f"/compute/resources/{dirac['id']}/accounts", json={"remote_username": "carla.m", "user_id": ids["carla"]}))
    ok(marcos.put(f"/compute/resources/{dirac['id']}/quotas", json={"user_id": ids["joao"], "core_hours": 60000}))
    ok(marcos.put(f"/compute/resources/{dirac['id']}/quotas", json={"user_id": ids["carla"], "core_hours": 40000}))
    ws = ok(marcos.post("/compute/resources", json={
        "lab_id": lmm["id"], "name": "Workstation do grupo (RTX 4090)", "kind": "workstation", "scheduler": "none",
        "cores": 32, "gpus": 1, "gpu_model": "RTX 4090", "memory_gb": 256}))
    ok(joao.post(f"/compute/resources/{ws['id']}/jobs", json={"name": "ajuste de curvas M(T) (Python)", "cores": 8, "hours": 3}))
    ok(carla.post(f"/compute/resources/{ws['id']}/jobs", json={"name": "Monte Carlo GPU (Ising 2D, L=4096)", "cores": 2, "gpus": 1, "hours": 20}))
    ok(marcos.post("/compute/resources", json={
        "lab_id": lmm["id"], "name": "SDumont — projeto magnetismo", "kind": "external", "scheduler": "none",
        "monthly_core_hours": 80000, "allocation_ends": (datetime.now(TZ) + timedelta(days=210)).isoformat(),
        "description": "Alocação no LNCC até o fim do edital; registre aqui o uso de cada mês."}))

    # ---------------- gases and cryogenics on server A
    lhe = ok(marcos.post("/gases/containers", json={
        "lab_id": lmm["id"], "kind": "dewar", "gas": "LHe", "capacity": 100, "capacity_unit": "L", "supplier": "Air Liquide",
        "serial_number": "DW-100-0381", "equipment_id": squid["id"],
        "notes": "Dewar de transferência do SQUID. Medir com a vareta toda manhã."}))
    lhe_ch = ok(marcos.post(f"/gases/containers/{lhe['id']}/sensors", json={
        "name": "Nível de He líquido", "unit": "%", "axis_label": "Nível", "y_min": 0, "y_max": 100,
        "warn_low": 30, "alarm_low": 15, "read_every_hours": 24}))
    lhe_pts = [{"value": round(92 - 6.5 * d + rnd.gauss(0, 1), 1),
                "at": (datetime.now(TZ).replace(hour=8, minute=30 + d) - timedelta(days=9 - d)).isoformat(),
                "note": "vareta" if d % 3 else ""} for d in range(0, 9)]
    ok(joao.post(f"/maintenance/sensors/{lhe_ch['id']}/readings", json={"readings": lhe_pts[:5]}))
    ok(marcos.post(f"/maintenance/sensors/{lhe_ch['id']}/readings", json={"readings": lhe_pts[5:]}))
    tank = ok(marcos.post("/gases/containers", json={
        "lab_id": lmm["id"], "kind": "tank", "gas": "LN2", "capacity": 180, "capacity_unit": "L", "supplier": "White Martins",
        "status": "in_use", "notes": "Tanque do corredor, abastece os dewars pequenos."}))
    tank_ch = ok(marcos.post(f"/gases/containers/{tank['id']}/sensors", json={
        "name": "Nível (sensor capacitivo)", "unit": "%", "y_min": 0, "y_max": 100, "warn_low": 25, "alarm_low": 10}))
    tank_pts = [{"at": (datetime.now(TZ) - timedelta(hours=h)).isoformat(),
                 "value": round(max(5, 88 - (120 - h) * 0.42 + (35 if h < 40 else 0) + rnd.gauss(0, 0.3)), 2)} for h in range(120, -1, -2)]
    ok(httpx.post(A + "/api/sensors/ingest", json={"readings": tank_pts}, headers={"Authorization": f"Bearer {tank_ch['token']}"}))
    ok(marcos.post(f"/gases/containers/{tank['id']}/events", json={
        "kind": "refill", "amount": 70, "unit": "L", "cost": 315.0, "note": "caminhão White Martins",
        "at": (datetime.now(TZ) - timedelta(hours=40)).isoformat()}))
    ar = ok(marcos.post("/gases/containers", json={
        "lab_id": lmm["id"], "gas": "Ar", "purity": "5.0", "capacity": 10, "capacity_unit": "m³", "supplier": "White Martins",
        "serial_number": "WM-77310", "rented": True, "return_by": str(today + timedelta(days=5)),
        "test_due": str(today + timedelta(days=400)), "hazards": ["GHS04"],
        "notes": "Forno tubular (recozimento em atmosfera inerte)."}))
    ar_ch = ok(marcos.post(f"/gases/containers/{ar['id']}/sensors", json={
        "name": "Pressão no manômetro", "unit": "bar", "y_min": 0, "y_max": 200, "warn_low": 30, "alarm_low": 10, "read_every_hours": 168}))
    ok(joao.post(f"/maintenance/sensors/{ar_ch['id']}/readings", json={"readings": [
        {"value": v, "at": (datetime.now(TZ) - timedelta(days=d)).isoformat()} for v, d in [(198, 28), (171, 21), (150, 14), (122, 7), (101, 0.2)]]}))
    ok(marcos.post("/gases/containers", json={
        "lab_id": lmm["id"], "gas": "Ar/H2 5%", "purity": "", "capacity": 7, "capacity_unit": "m³", "status": "full",
        "hazards": ["GHS02", "GHS04"], "test_due": str(today - timedelta(days=12)), "notes": "Reserva para redução de óxidos."}))
    ok(joao.post("/gases/requests", json={"lab_id": lmm["id"], "gas": "LN2", "amount": 15, "unit": "L",
                                         "needed_by": at(1, 8), "purpose": "armadilha fria da evaporadora"}))

    # ---------------- data files on server A
    import math as _m

    def g(x, x0, w, a):
        sd = w / 2.3548
        return a * _m.exp(-((x - x0) ** 2) / (2 * sd * sd))

    tt = [15 + 0.02 * i for i in range(3251)]
    fe3o4 = [(18.3, 8), (30.1, 30), (35.45, 100), (37.1, 8), (43.1, 20), (53.4, 10), (57.0, 30), (62.6, 40)]
    counts = [80 + 400 * _m.exp(-(x - 15) / 8) + sum(g(x, p0, 0.28 + 0.002 * p0, 12 * h) for p0, h in fe3o4) + rnd.gauss(0, 6) for x in tt]
    xrdml = ('<?xml version="1.0" encoding="UTF-8"?>\n<xrdMeasurements xmlns="http://www.xrdml.com/XRDMeasurement/2.1">'
             '<sample><id>Filme Fe3O4 / Si(100) #12</id></sample><xrdMeasurement measurementType="Scan">'
             '<usedWavelength><kAlpha1 unit="Angstrom">1.5405980</kAlpha1></usedWavelength>'
             '<incidentBeamPath><xRayTube anodeMaterial="Cu"/></incidentBeamPath><scan scanAxis="Gonio"><dataPoints>'
             '<positions axis="2Theta" unit="deg"><startPosition>15</startPosition><endPosition>80</endPosition></positions>'
             '<commonCountingTime unit="seconds">1.0</commonCountingTime>'
             f'<counts unit="counts">{" ".join(f"{max(c, 0):.0f}" for c in counts)}</counts></dataPoints></scan></xrdMeasurement></xrdMeasurements>')
    head = "[Header]\nTITLE,Fe3O4 #12\nBYAPP,MPMS3, 1.2\n[Data]\nTime Stamp (sec),Temperature (K),Magnetic Field (Oe),DC Moment Free Ctr (emu)\n"
    mt = head + "".join(f"{i},{t},1000,{4.2e-4 * (1 - (t / 858) ** 1.5) * (1 - 0.18 * (t < 125)) + rnd.gauss(0, 1e-7):.6e}\n"
                        for i, t in enumerate(range(5, 301, 2)))
    mh = head + "".join(f"{i},300,{h},{4.0e-4 * _m.tanh((h + (150 if i < 101 else -150)) / 1800) + rnd.gauss(0, 1e-7):.6e}\n"
                        for i, h in enumerate(list(range(-20000, 20001, 400)) + list(range(20000, -20001, -400))))
    chi = "# amostra: Gd2O3 (paramagneto)\n# campo: 1 kOe\nT (K),chi (emu/mol Oe)\n" + "".join(
        f"{t},{7.8 / (t + 17) * (1 + rnd.gauss(0, 0.004)):.6e}\n" for t in range(4, 301, 3))
    qe = ("     Program PWSCF v.7.3 starts on  7Dec2026\n     number of atoms/cell      =           14\n"
          "     kinetic-energy cutoff     =      60.0000  Ry\n     number of k points=    40\n"
          + "".join(f"     total energy              =    {-2984.5 - 0.6 * (1 - _m.exp(-k / 2.2)):.8f} Ry\n"
                    f"     estimated scf accuracy    <       {0.5 * _m.exp(-1.4 * k):.8f} Ry\n" for k in range(1, 15))
          + "     the Fermi energy is    10.1043 ev\n     total magnetization       =    32.00 Bohr mag/cell\n"
          "!    total energy              =   -2985.09969271 Ry\n     convergence has been achieved in  14 iterations\n     JOB DONE.\n")
    ok(joao.post("/data", params={"lab_id": lmm["id"]}, files=[
        ("files", ("Fe3O4_12_XRD.xrdml", xrdml.encode(), "application/xml")),
        ("files", ("Fe3O4_12_MT_1kOe.dat", mt.encode(), "text/plain")),
        ("files", ("Fe3O4_12_MH_300K.dat", mh.encode(), "text/plain")),
        ("files", ("Gd2O3_chi_T.csv", chi.encode(), "text/csv")),
        ("files", ("Fe3O4_bulk_scf.out", qe.encode(), "text/plain")),
    ]))

    # ---------------- notebook on server A
    entry_body = r"""## Síntese (lote 12)

Precursor: Fe(NO₃)₃·9H₂O (8,08 g, 20 mmol) em etanol, ácido oleico como surfactante. Três camadas por
*spin coating* (3000 rpm, 30 s) sobre Si(100), recozimento a 400 °C por 2 h em Ar/H₂ 5 %.

- [x] limpar substratos (acetona → isopropanol → N₂)
- [x] depositar 3 camadas
- [ ] medir espessura no perfilômetro

## XRD

Picos de espinélio indexados; o (311) em $2\theta = 35{,}45^\circ$ com FWHM de 0,35°. Pelo Scherrer,

$$D = \frac{K\lambda}{\beta\cos\theta} \approx 24\ \text{nm}$$

| pico | 2θ (°) | d (Å) |
|---|---|---|
| (220) | 30,12 | 2,965 |
| (311) | 35,46 | 2,530 |
| (400) | 43,10 | 2,097 |

## Magnetometria

Transição de Verwey em $T_V \approx 125$ K. Acima dela, $M(T) = M_0\left[1 - (T/T_C)^{3/2}\right]$ ajusta bem com
$T_C = 858$ K. Próximo passo: medir $\expval{S_z}$ por XMCD.
"""
    # pages inside pages: open to everyone, shared with one person, and private (the default)
    def page(who, title, body="", parent=None, icon="", cover="", tags=(), scope="private"):
        e = ok(who.post("/entries", json={"title": title, "body": body, "parent_id": parent, "tags": list(tags), "scope": scope}))["id"]
        if icon or cover:
            who.put(f"/entries/{e}/look", json={"icon": icon, "cover": cover}).raise_for_status()
        return e

    films = page(joao, "Filmes finos de Fe3O4", "Síntese sol-gel, XRD e magnetometria de filmes de magnetita.", icon="🧲", cover="c1", scope="server")
    joao.put(f"/entries/{films}/project", json={"on": True}).raise_for_status()
    e = page(joao, "Fe3O4 #12: síntese, XRD e M(T)", entry_body, films, "🧪", "c2", ["Fe3O4", "sol-gel", "XRD"])
    page(joao, "SQUID: plano de medidas", "Medir $M(T)$ de 5 a 300 K em 1 kOe, com e sem campo no resfriamento (ZFC/FC).", films, "📈", tags=["SQUID"])
    dft = page(joao, "DFT de óxidos", "Fe3O4 e Ga2O3 no Quantum ESPRESSO.", icon="💻", cover="c5")
    page(joao, "Convergência de ecutwfc", "Testar de 40 a 100 Ry.", dft, tags=["DFT"])
    joao.put(f"/entries/{dft}/access", json={"scope": "private", "people": [{"user_id": ids["carla"], "role": "edit"}]}).raise_for_status()
    page(joao, "Rascunhos da tese", "Só eu vejo esta página.", icon="📓")
    joao.put(f"/entries/{e}/favorite", json={"on": True}).raise_for_status()

    # ---------------- seminars on server A
    def sem_at(days, hour, minute=0):
        return (datetime.now(TZ) + timedelta(days=days)).replace(hour=hour, minute=minute, second=0, microsecond=0)

    for who, days, title in [("joao", -35, "Kitaev em redes de favo de mel (PRL 2025)"),
                             ("carla", -21, "Revisão: DFT+U e a escolha de U"),
                             ("marcos", -7, "Novo protocolo de calibração do SQUID")]:
        st = sem_at(days, 14)
        ok(carla.post("/seminars", json={"lab_id": lmm["id"], "kind": "journal_club", "title": title, "speaker_id": ids[who],
                                         "start": st.isoformat(), "end": (st + timedelta(hours=1)).isoformat(),
                                         "location": "Sala 104"}))
    st = sem_at(1, 10)
    ok(joao.post("/seminars", json={
        "lab_id": lmm["id"], "kind": "seminar", "title": "Magnetita em filmes finos: da síntese sol-gel ao XRD",
        "speaker_id": ids["joao"], "start": st.isoformat(), "end": (st + timedelta(minutes=45)).isoformat(),
        "location": "Sala 210", "online_url": "https://meet.example.org/lmm-seminario",
        "abstract": "Apresento a síntese de filmes de $\\mathrm{Fe_3O_4}$ por sol-gel e a caracterização por XRD.\n\n"
                    "A largura dos picos dá o tamanho de cristalito pela equação de Scherrer:\n\n"
                    "$$D = \\frac{K\\lambda}{\\beta\\cos\\theta}$$\n\n"
                    "e a magnetização segue $M(T) = M_0\\left[1 - (T/T_C)^{3/2}\\right]$ a baixas temperaturas."}))
    st = sem_at(6, 16)
    ok(carla.post("/seminars", json={
        "lab_id": lmm["id"], "kind": "colloquium", "title": "Spintrônica com materiais 2D", "open": True,
        "speaker_name": "Profa. Helena Duarte", "speaker_affiliation": "UFY", "start": st.isoformat(),
        "end": (st + timedelta(hours=1)).isoformat(), "location": "Auditório do Instituto de Física"}))
    st = sem_at(3, 9)
    ok(carla.post("/seminars", json={
        "lab_id": lmm["id"], "kind": "group_meeting", "title": "Reunião do grupo — andamento das amostras",
        "speaker_id": ids["carla"], "start": st.isoformat(), "end": (st + timedelta(hours=1)).isoformat(), "location": "Sala 104"}))

    # ---------------- chat on server A
    carla = client(A, "carla")
    grp = ok(carla.post("/chat/groups", json={
        "title": "Grupo LMM", "member_ids": [ids["marcos"], ids["joao"]]}))
    def say(c, body="", **form):
        files = form.pop("files", None)
        return ok(c.post(f"/chat/conversations/{grp['id']}/messages", data={"body": body, **form}, files=files))
    say(carla, "Bom dia! Reunião de grupo **quinta às 10h**. Tragam os resultados de XRD e de $M(T)$.")
    say(joao, "Saiu o difratograma da LMM-042 :)", files=[("files", ("difratograma-LMM042.png", tiny_png(), "image/png"))])
    code = ("import numpy as np\nfrom scipy.optimize import curve_fit\n\n"
            "def curie_weiss(T, C, theta):\n    return C / (T - theta)\n\n"
            "T, chi = np.loadtxt('MT_ZFC.dat', unpack=True)\n"
            "p, cov = curve_fit(curie_weiss, T, chi, p0=[1.0, 10.0])\n"
            "print(f'theta = {p[1]:.1f} K')\n")
    m = say(joao, code, kind="code", code_language="python", code_filename="ajuste_curie_weiss.py")
    ok(marcos.post(f"/chat/messages/{m['id']}/comments", json={
        "line": 9, "body": "Ajuste só acima de ~100 K: perto de T_C a lei de Curie-Weiss não vale."}))
    qe = ("&control\n  calculation = 'scf'\n  prefix = 'fe3o4'\n/\n&system\n  ibrav = 2, celldm(1) = 15.86\n"
          "  nat = 14, ntyp = 3\n  ecutwfc = 40, ecutrho = 320\n  nspin = 2\n/\n&electrons\n  conv_thr = 1e-8\n/\n")
    m = say(carla, "Input do cálculo DFT para comparar com a medida:", files=[
        ("files", ("fe3o4.scf.in", qe.encode(), "application/octet-stream")),
        ("files", ("rascunho-artigo.pdf", tiny_pdf("Rascunho - Fe3O4 filmes finos", [
            "1. Introducao", "2. Metodos: XRD, SQUID-VSM, DFT+U", "3. Resultados"]), "application/pdf"))])
    att = next(a for a in m["attachments"] if a["filename"].endswith(".in"))
    ok(joao.post(f"/chat/messages/{m['id']}/comments", json={
        "line": 8, "body": "ecutwfc = 40 Ry está convergido? Testei 60 e mudou 2 meV/átomo.", "attachment_id": att["id"]}))
    say(marcos, "Lembrete: o goniômetro está com manutenção vencida, vou fazer amanhã cedo.")
    import io
    import json
    import struct
    import wave

    poll = say(carla, kind="poll", meta=json.dumps({
        "question": "Qual dia para o seminário de dezembro?", "options": ["Terça 15h", "Quinta 10h", "Sexta 14h"]}))
    ok(joao.post(f"/chat/messages/{poll['id']}/vote", json={"option_ids": [poll["poll"]["options"][1]["id"]]}))
    ok(marcos.post(f"/chat/messages/{poll['id']}/vote", json={"option_ids": [poll["poll"]["options"][1]["id"]]}))
    start = (datetime.now(TZ) + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    ev = say(carla, kind="event", meta=json.dumps({
        "title": "Seminário: magnetismo em filmes finos de Fe₃O₄", "start": start.isoformat(),
        "end": (start + timedelta(hours=1, minutes=30)).isoformat(), "location": "Auditório do Instituto de Física",
        "url": "https://meet.jit.si/quanta-demo-seminario", "description": "Apresentação dos resultados de XRD, SQUID e DFT+U."}))
    ok(joao.post(f"/chat/messages/{ev['id']}/rsvp", json={"status": "yes"}))
    ok(marcos.post(f"/chat/messages/{ev['id']}/rsvp", json={"status": "maybe"}))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:  # 2.5 s of a soft two-tone beep
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(6000 * __import__("math").sin(2 * 3.14159 * (440 if i < 20000 else 660) * i / 16000)))
                               for i in range(40000)))
    say(joao, kind="voice", meta=json.dumps({"duration": 2.5}),
        files=[("files", ("voz-joao.wav", buf.getvalue(), "audio/wav"))])

    # a shared sticker pack (images + an audio sticker)
    pack = ok(carla.post("/stickers/packs", json={"name": "Física & memes", "shared": True}))
    ok(carla.post(f"/stickers/packs/{pack['id']}/import", files=[
        ("files", ("eureka.png", sticker_png(40, 2), "image/png")),
        ("files", ("ondas.png", sticker_png(200, 4), "image/png")),
        ("files", ("quantico.png", sticker_png(280, 3), "image/png")),
        ("files", ("tadaa.wav", buf.getvalue(), "audio/wav"))]))
    pack = next(p for p in ok(joao.get("/stickers/packs")) if p["name"] == "Física & memes")
    say(joao, kind="sticker", meta=json.dumps({"sticker_id": pack["stickers"][0]["id"]}))

    # ---------------- server B: Óptica Quântica – UFY
    b = client(B)
    ok(b.post("/auth/setup", json={"username": "admin", "password": PW, "full_name": "Admin UFY"}))
    ok(b.put("/federation/instance", json={"name": "Óptica Quântica – UFY"}))
    ok(b.post("/users", json={"username": "lucas", "password": PW, "full_name": "Lucas Ferreira"}))

    # ---------------- pair B with A using an invite from A
    code = ok(a.post("/federation/invites", json={"note": "Óptica Quântica – UFY"}))["code"]
    peer = ok(b.post("/federation/connect", json={"code": code}))
    lucas = client(B, "lucas")
    ok(lucas.post(f"/peers/{peer['id']}/bookings", json={
        "equipment_id": squid["id"], "start": at(4, 13), "end": at(4, 17), "purpose": "M(H) a 300 K, amostra UFY-17"}))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true", help="keep data from the previous demo")
    ap.add_argument("--dir", help="where to keep demo data (default: ./demo-data)")
    ap.add_argument("--ports", default=f"{PORT_A},{PORT_B}", help="ports for servers A and B")
    ap.add_argument("--lan", action="store_true", help="let phones/PCs on the same network open server A")
    args = ap.parse_args()
    global DATA, A, B
    if args.dir:
        DATA = Path(args.dir).resolve()
    pa, pb = (int(x) for x in args.ports.split(","))
    A, B = f"http://localhost:{pa}", f"http://127.0.0.1:{pb}"
    # Never touch data while a demo is running on it: check the ports before deleting anything.
    tls = pa + 42 if args.lan else None  # 8743
    busy = [p for p in (pa, pb, tls) if p and port_in_use(p)]
    if busy:
        sys.exit(f"As portas {busy} já estão em uso (outro demo rodando?). "
                 "Feche-o com Ctrl+C antes, ou use --ports para escolher outras.")
    if not (ROOT / "src/quanta/static/dist/index.html").exists():
        sys.exit("Compile a interface antes:  cd frontend && npm install && npm run build")

    # stop the servers on Ctrl+C and also when the terminal/session sends SIGTERM
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    fresh = not args.keep or not DATA.exists()
    if fresh and DATA.exists():
        shutil.rmtree(DATA)
    DATA.mkdir(exist_ok=True)
    lan = f"http://{lan_ip()}:{pa}" if args.lan else None
    procs = [start("server-a", lan or A, pa, "0.0.0.0" if args.lan else "127.0.0.1", tls), start("server-b", B, pb)]
    try:
        wait(A)
        wait(B)
        if fresh:
            seed()
        if lan:
            print(f"""
  📱 No celular ou tablet (mesma rede Wi-Fi), abra:  https://{lan_ip()}:{tls}
     Na primeira vez o navegador avisa que a conexão "não é particular", porque o
     certificado é deste PC: toque em Avançado › Continuar. A conexão é criptografada.
     Assim funcionam microfone, câmera e todos os pontos da caneta.
     (Sem isso também abre em {lan}, com essas limitações.){firewall_hint(str(tls), lan_ip())}""")
        else:
            print("\n  📱 Para abrir no celular, rode a demo com --lan (hoje ela só aceita este PC).")
        print(f"""
  Demo do Quanta rodando: dois laboratórios em dois servidores diferentes.

  Servidor A · Física – UFX            {A}
     admin   administrador do servidor A
     marcos  técnico (aprova as reservas)
     carla   chefe do laboratório (é avisada)
     joao    aluno

  Servidor B · Óptica Quântica – UFY   {B}
     admin   administrador do servidor B
     lucas   pesquisador que reserva equipamentos do servidor A

  Senha de todos: {PW}
  Ctrl+C desliga os dois servidores. Dados em: {DATA}
""", flush=True)
        while all(p.poll() is None for p in procs):
            time.sleep(1)
        print("um servidor parou; veja os logs em", DATA)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            p.wait(10)


if __name__ == "__main__":
    main()

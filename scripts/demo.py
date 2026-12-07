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


def start(name: str, url: str, port: int) -> subprocess.Popen:
    env = {**os.environ, "QUANTA_PUBLIC_URL": url}
    env.pop("QUANTA_DATABASE_URL", None)
    log = open(DATA / f"{name}.log", "a")
    return subprocess.Popen(
        [sys.executable, "-m", "quanta.cli", "--data-dir", str(DATA / name), "serve", "--port", str(port)],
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
    args = ap.parse_args()
    global DATA, A, B
    if args.dir:
        DATA = Path(args.dir).resolve()
    pa, pb = (int(x) for x in args.ports.split(","))
    A, B = f"http://localhost:{pa}", f"http://127.0.0.1:{pb}"
    # Never touch data while a demo is running on it: check the ports before deleting anything.
    busy = [p for p in (pa, pb) if port_in_use(p)]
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
    procs = [start("server-a", A, pa), start("server-b", B, pb)]
    try:
        wait(A)
        wait(B)
        if fresh:
            seed()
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

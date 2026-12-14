"""Run by GitHub (.github/workflows/android.yml) with a virtual phone already on: a hub is made, the app enters it, is closed, and has to ring by itself;
touching the notice has to open the conversation. Then the same without the hub: the app opens, the person writes, the text goes later. Usage: uv run --with websockets python mobile/prova.py <folder for the pictures>"""

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parent.parent
APP, PORT, SECRET = "io.github.mey3rnery.quanta", 8711, "senha-da-prova-1"
BASE = f"http://localhost:{PORT}"
pictures = Path(sys.argv[1])


def adb(*a, check=True):
    return subprocess.run(["adb", *a], check=check, capture_output=True, text=True, timeout=120).stdout.strip()


def picture(name):
    (pictures / f"{name}.png").write_bytes(subprocess.run(["adb", "exec-out", "screencap", "-p"], capture_output=True, timeout=60).stdout)


def until(what, why, seconds=90):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if got := what():
                return got
        except (OSError, httpx.HTTPError, AttributeError, IndexError, subprocess.SubprocessError, websockets.WebSocketException, ValueError, KeyError):
            pass
        time.sleep(2)
    picture("falhou")
    print(adb("logcat", "-d", "-t", "400", check=False)[-12000:])
    raise SystemExit(why)


def page(code):
    """Runs something in the page the app is showing."""
    async def ask(url):
        async with websockets.connect(url) as ws:
            await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {"expression": code, "returnByValue": True}}))
            while (r := json.loads(await ws.recv())).get("id") != 1:
                pass
            return r["result"]["result"].get("value")

    adb("forward", "tcp:9444", f"localabstract:webview_devtools_remote_{adb('shell', 'pidof', APP)}")
    with urllib.request.urlopen("http://localhost:9444/json", timeout=10) as r:
        tabs = [t for t in json.load(r) if t["type"] == "page"]
    return asyncio.run(ask(tabs[0]["webSocketDebuggerUrl"]))


def person(name):
    c = httpx.Client(base_url=BASE, timeout=30)
    c.post("/api/auth/login", json={"username": name, "password": SECRET}).raise_for_status()
    return c


def ring():
    adb("shell", "cmd", "jobscheduler", "run", "-f", APP, "1")


def prove(hub_off, hub_on):
    until(lambda: httpx.get(f"{BASE}/api/health").is_success, "o servidor não ligou")
    boss = httpx.Client(base_url=BASE, timeout=30)
    boss.post("/api/auth/setup", json={"username": "chefe", "password": SECRET, "full_name": "Chefe"}).raise_for_status()
    ids = {n: boss.post("/api/users", json={"username": n, "password": SECRET, "role": "member", "full_name": f"{n.title()} Prova"}).raise_for_status().json()["id"] for n in ("lia", "rui")}
    boss.put("/api/hub", json={"on": True, "outside": True, "name": "Prova"}).raise_for_status()
    until(lambda: boss.get("/api/hub").json()["ready"], "o hub não ligou")
    lia, rui = person("lia"), person("rui")
    invite = lia.post("/api/hub/codes", json={"kind": "me"}).raise_for_status().json()["link"]

    adb("install", "-r", str(next((ROOT / "mobile/dist").glob("*-teste.apk"))))
    adb("shell", "am", "start", "-W", "-a", "android.intent.action.VIEW", "-d", invite, APP)
    until(lambda: page("[...document.querySelectorAll('input')].some(i => i.value.startsWith('quanta:'))"), "o convite não chegou à tela")
    page("[...document.querySelectorAll('button')].find(b => /^(Entrar|Enter)$/.test(b.textContent.trim())).click()")
    until(lambda: "Lia" in (page("document.body.innerText") or ""), "o celular não entrou no hub")
    until(lambda: "GrantPermissionsActivity" in adb("shell", "dumpsys", "activity", "activities"), "não pediu licença para avisar", 30)
    picture("1-licenca")
    adb("shell", "pm", "grant", APP, "android.permission.POST_NOTIFICATIONS")
    adb("shell", "input", "keyevent", "HOME")
    time.sleep(3)
    ring()  # the first time only learns where to start
    time.sleep(15)

    talk = rui.post("/api/chat/direct", json={"user_id": ids["lia"]}).raise_for_status().json()["id"]
    rui.post(f"/api/chat/conversations/{talk}/messages", data={"body": "isto não pode aparecer na tela bloqueada"}).raise_for_status()
    adb("shell", "am", "kill", APP)
    until(lambda: not adb("shell", "pidof", APP, check=False), "o app não fechou", 30)
    ring()
    said = until(lambda: (d := adb("shell", "dumpsys", "notification", "--noredact")) and "Rui Prova" in d and d, "não avisou com o app fechado", 120)
    if "bloqueada" in said:
        raise SystemExit("o texto da mensagem saiu no aviso")
    adb("shell", "cmd", "statusbar", "expand-notifications")
    time.sleep(4)
    picture("2-aviso")

    def touch():
        adb("shell", "uiautomator", "dump", "/sdcard/tela.xml")
        x, y, x2, y2 = map(int, re.search(r'text="Rui Prova"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', adb("shell", "cat", "/sdcard/tela.xml")).groups())
        adb("shell", "input", "tap", str((x + x2) // 2), str((y + y2) // 2))
        return True

    until(touch, "o aviso não está na lista", 30)
    until(lambda: (page("location.pathname") or "") == f"/chat/{talk}", "tocar no aviso não abriu a conversa")
    time.sleep(3)
    picture("3-conversa")
    print("avisos com o app fechado: certo")

    # without the hub: the app opens all the same, the person writes, and the text goes when the hub is back
    until(lambda: page("window.K ??= (caches.open('quanta-v2').then(async c => { const w = await (await fetch('/offline.json')).json(); window.K = (await c.keys()).length > w.length || null }), null)") is True,
          "o app não foi guardado no celular", 120)
    hub_off()
    adb("shell", "am", "force-stop", APP)
    time.sleep(2)
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    until(lambda: page("[...document.querySelectorAll('button')].some(b => /^(Escrever sem o hub|Write without the hub)$/.test(b.textContent))"), "não ofereceu escrever sem o hub")
    picture("4-procurando")
    page("[...document.querySelectorAll('button')].find(b => /^(Escrever sem o hub|Write without the hub)$/.test(b.textContent)).click()")
    until(lambda: page("!!document.querySelector('.nb-hello')"), "o caderno não abriu sem o hub")
    page("[...document.querySelectorAll('button')].filter(b => b.offsetParent).find(b => /em branco|Blank/i.test(b.textContent)).click()")
    until(lambda: page("!!document.querySelector('.bn-editor[contenteditable=true]') && location.pathname.includes('/entries/-')"), "a página nova não abriu sem o hub")
    page("(() => { const e = document.querySelector('.bn-editor'); e.focus(); document.execCommand('insertText', false, 'coleta sem internet') })()")
    until(lambda: re.search("Guardado neste aparelho|Kept on this device", page("document.querySelector('.nb-status')?.textContent") or ""), "não disse que guardou no aparelho")
    picture("5-sem-o-hub")
    adb("shell", "am", "force-stop", APP)  # closed before the hub is back
    hub_on()
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    until(lambda: [e for e in lia.get("/api/entries").json() if "coleta sem internet" in lia.get(f"/api/entries/{e['id']}").json()["body"]], "o que foi escrito sem o hub não chegou", 150)
    picture("6-hub-voltou")
    print("escrever sem o hub: certo")


def main():
    pictures.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as data:
        env = {**os.environ, "QUANTA_DATA_DIR": data, "QUANTA_APP_KEY": "prova"}
        run = []

        def on():
            run.append(subprocess.Popen([sys.executable, "-m", "quanta.cli", "serve", "--port", str(PORT)], env=env))
            until(lambda: httpx.get(f"{BASE}/api/health").is_success, "o servidor não ligou")
            run.append(subprocess.Popen([ROOT / "desktop/link/target/release/quanta-link", "hub", str(PORT), data], env=env))

        def off():
            while run:
                p = run.pop()
                p.kill()
                p.wait()

        try:
            on()
            prove(off, on)
        finally:
            off()


main()

"""Pictures of the app for the README, from the laboratory that seed.py leaves on.

    uv run --with websockets python scripts/showcase/shots.py en 8731 /tmp/pictures-en [name ...]"""

import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets

LANG, PORT, OUT, ONLY = sys.argv[1], int(sys.argv[2]), Path(sys.argv[3]), [a for a in sys.argv[4:] if a[0] != "-"]
BASE, DEBUG = f"http://localhost:{PORT}", PORT + 600
EN = LANG == "en"


def L(pt, en): return en if EN else pt


def login(name):
    c = httpx.Client(base_url=BASE + "/api", timeout=30)
    c.post("/auth/login", json={"username": name, "password": "demo1234"}).raise_for_status()
    return c


class Browser:
    async def __aenter__(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = subprocess.Popen(["chromium", "--headless=new", f"--remote-debugging-port={DEBUG}", f"--user-data-dir={self.dir.name}", "--hide-scrollbars", f"--lang={L('pt-BR', 'en-GB')}", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "about:blank"], stderr=subprocess.DEVNULL, env={**os.environ, "LANGUAGE": L("pt_BR", "en_GB")})
        for _ in range(60):
            try:
                tab = next(t for t in httpx.get(f"http://localhost:{DEBUG}/json").json() if t["type"] == "page")
                break
            except (httpx.HTTPError, StopIteration):
                await asyncio.sleep(0.5)
        self.ws, self.n = await websockets.connect(tab["webSocketDebuggerUrl"], max_size=None), 0
        return self

    async def __aexit__(self, *_):
        await self.call("Browser.close")
        self.p.wait(20)
        self.dir.cleanup()

    async def call(self, method, **params):
        self.n += 1
        await self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while (r := json.loads(await self.ws.recv())).get("id") != self.n:
            pass
        return r.get("result", r)

    async def js(self, code):
        r = await self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", r))
        return r["result"].get("value")

    async def until(self, code, seconds=20):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if v := await self.js(code):
                    return v
            except RuntimeError:
                pass
            await asyncio.sleep(0.25)
        print("  não apareceu:", code[:100])

    async def who(self, name, dark):
        await self.call("Network.clearBrowserCookies")
        await self.call("Page.navigate", url=BASE + "/favicon.svg")
        await asyncio.sleep(0.4)
        await self.js(f"""fetch('/api/auth/login', {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify({{username: '{name}', password: 'demo1234'}})}}).then(r => r.status)""")
        await self.js(f"localStorage.setItem('quanta.locale', '{L('pt-BR', 'en')}'); localStorage.setItem('mantine-color-scheme-value', '{'dark' if dark else 'light'}')")

    async def click(self, find):
        x = await self.until(f"(() => {{ const e = {find}; if (!e) return null; e.scrollIntoView({{block: 'center'}}); const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] }})()")
        if x:
            for t in ("mousePressed", "mouseReleased"):
                await self.call("Input.dispatchMouseEvent", type=t, x=x[0], y=x[1], button="left", clickCount=1)
            await asyncio.sleep(0.8)

    async def scroll_to(self, find, top=90):
        await self.js(f"""(() => {{ let e = {find}; if (!e) return; const y = e.getBoundingClientRect().top - {top}; let s = e.parentElement;
            while (s && !(s.scrollHeight > s.clientHeight + 5 && /auto|scroll/.test(getComputedStyle(s).overflowY))) s = s.parentElement; (s || document.scrollingElement).scrollBy(0, y) }})()""")
        await asyncio.sleep(0.9)


def words(s, tag="button, a, label, [role=tab]"):
    return f"[...document.querySelectorAll({json.dumps(tag)})].find(e => e.offsetParent && e.textContent.trim().includes({json.dumps(s)}))"


DESK, TABLET, PHONE = (1440, 900, 2, False), (1180, 820, 2, True), (412, 892, 2.5, True)


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    joao = login("joao")
    tree = {p["title"]: p["id"] for p in joao.get("/notebook/tree").json()["pages"]}
    page = lambda pt, en: next(i for t, i in tree.items() if t.startswith(L(pt, en)))  # noqa: E731
    film, book = page("Filme #12", "Film #12"), page("Caderno da bancada", "Bench notebook")
    files = {d["filename"]: d["id"] for d in joao.get("/data").json()}
    eq = {e["name"]: e["id"] for e in joao.get("/equipment").json()}
    xrd = eq[L("Difratômetro de raios X", "X-ray diffractometer")]
    project = next(p["id"] for p in joao.get("/research/projects").json() if "Verwey" in p["name"])
    budget = joao.get("/budgets").json()[0]["id"]
    chat = next(c["id"] for c in joao.get("/chat/conversations").json() if c.get("title") == L("Grupo LMM", "MML group"))
    gas = joao.get("/gases/containers").json()
    items = {i["name"]: i["id"] for i in joao.get("/inventory/items").json()}
    sample = items[L("Filme Fe3O4 / Si(100) #12", "Fe3O4 / Si(100) film #12")]

    async def base(b): await b.scroll_to("document.querySelector('[data-content-type=base]')", 150)
    async def chart(b): await b.scroll_to("document.querySelectorAll('[data-content-type=chart]')[0]", 250)
    async def drawing(b): await b.scroll_to("document.querySelector('[data-content-type=sketch]')", 250)
    async def next_week(b): await b.click("[...document.querySelectorAll('button')].filter(e => e.offsetParent && /próxima|next/i.test(e.getAttribute('aria-label') || ''))[0]")
    async def tab(b, pt, en, wait=3):
        await b.click(words(L(pt, en), "[role=tab]"))
        await asyncio.sleep(wait)
    async def choose(b, label, option):
        await b.click(f"(() => {{ const l = [...document.querySelectorAll('label')].find(e => e.textContent.includes({json.dumps(label)})); return l && document.getElementById(l.htmlFor) }})()")
        await b.click(words(option, "[role=option]"))
    async def bands(b):
        await asyncio.sleep(2)
        await choose(b, "fat bands", "Si s")
        await b.click(words("Si p", "[role=option]"))
        await b.click("document.querySelector('h2, h3')")
        await choose(b, L("DOS ao lado", "DOS"), "si.pdos")
        await b.js("window.scrollTo(0, 0); document.querySelector('[role=alert]')?.remove()")
        await asyncio.sleep(1)
    async def network(b):
        await tab(b, "Diagrama PERT", "PERT diagram", 4)
        await b.js("document.querySelector('.react-flow__controls-fitview')?.click()")
        await asyncio.sleep(2)
    async def simulate(b):
        await b.click(words(L("Simular", "Simulate"), "button"))
        await asyncio.sleep(25)
    async def example(b):
        await b.click(words(L("Exemplo", "Example"), "button, a"))
        await asyncio.sleep(3)
        await b.click(words(L("Gerar arquivos", "Generate files"), "button"))
        await asyncio.sleep(3)
        await b.js("window.scrollTo(0, 0)")
    async def peaks(b):
        await b.click(words(L("Achar picos", "Find peaks"), "button"))
        await asyncio.sleep(2)
        await b.js("window.scrollTo(0, 0)")
    async def open_item(b):
        await b.click("document.querySelector('main .tabler-icon-chevron-right')")
        await b.js("window.scrollTo(0, 0)")
    async def wide(b, sheet=0):
        await asyncio.sleep(3)
        await b.click(f"document.querySelector('[aria-label={json.dumps(L('Esconder barra lateral', 'Hide sidebar'))}]') || document.querySelector('.nb-side-in .tabler-icon-layout-sidebar-left-collapse')?.closest('button')")
        await b.scroll_to(f"document.querySelectorAll('.ink-frame, .book-sheet, canvas')[{sheet}]", 120)
        await asyncio.sleep(2)
    async def settle(b): await asyncio.sleep(5)
    async def talk(b):
        await asyncio.sleep(4)
        await b.js("(() => { const i = [...document.querySelectorAll('.chat-images')].pop(); let s = i; while (s && s.scrollHeight <= s.clientHeight + 5) s = s.parentElement; if (s) s.scrollTop = s.scrollHeight })()")
        await asyncio.sleep(1.5)

    # name: (person, address, screen, dark, what to do before the picture)
    shots = {
        "home": ("joao", "/", DESK, False, None), "home-lab": ("marcos", "/", DESK, False, None),
        "notebook": ("joao", "/notebook", DESK, False, None), "page": ("joao", f"/notebook/entries/{film}", DESK, False, None),
        "page-table": ("joao", f"/notebook/entries/{film}", DESK, False, base), "page-chart": ("joao", f"/notebook/entries/{film}", DESK, False, chart), "page-drawing": ("joao", f"/notebook/entries/{film}", DESK, False, drawing),
        "page-dark": ("joao", f"/notebook/entries/{film}", DESK, True, chart),
        "handwriting": ("joao", f"/notebook/entries/{book}", TABLET, False, wide),
        "handwriting-2": ("joao", f"/notebook/entries/{book}", (1180, 1250, 2, True), False, wide),
        "bookings": ("joao", f"/equipment/{xrd}", DESK, False, next_week), "approve": ("marcos", "/bookings?tab=approve", DESK, False, None), "equipment": ("joao", "/equipment", DESK, False, None),
        "maintenance": ("marcos", "/maintenance", DESK, False, None),
        "project": ("joao", f"/projects/{project}", DESK, False, settle), "pert": ("joao", f"/projects/{project}", DESK, False, network), "gantt": ("joao", f"/projects/{project}", DESK, False, lambda b: tab(b, "Cronograma", "Schedule")),
        "bands": ("joao", f"/data/{files['si_fine.bands.fatbands.zip']}", DESK, False, bands), "fermi": ("joao", f"/data/{files['pb_fs.bxsf']}", DESK, False, settle), "density": ("joao", f"/data/{files['si.rho.cube']}", DESK, False, settle),
        "phonons": ("joao", f"/data/{files['si.freq']}", DESK, False, settle), "xrd": ("joao", f"/data/{files['Fe3O4_12_XRD.xrdml']}", DESK, False, peaks), "tools": ("joao", "/tools", DESK, False, example), "montecarlo": ("joao", "/tools/montecarlo", DESK, False, simulate),
        "chat": ("joao", f"/chat/{chat}", DESK, False, talk), "chat-dark": ("joao", f"/chat/{chat}", DESK, True, talk),
        "inventory": ("joao", "/inventory", DESK, False, None), "sample": ("joao", f"/inventory/{sample}", DESK, False, None),
        "gases": ("marcos", "/gases", DESK, False, None), "gas": ("marcos", f"/gases/{gas[0]['id']}", DESK, False, None),
        "budget": ("joao", f"/budgets/{budget}", DESK, False, open_item), "compute": ("marcos", "/compute", DESK, False, None), "seminars": ("joao", "/seminars", DESK, False, None), "calendar": ("joao", "/calendar", DESK, False, next_week),
        "phone-home": ("joao", "/", PHONE, False, None), "phone-page": ("joao", f"/notebook/entries/{film}", PHONE, False, None), "phone-chat": ("joao", f"/chat/{chat}", PHONE, False, talk), "phone-dark": ("joao", f"/notebook/entries/{film}", PHONE, True, chart),
        "phone-booking": ("joao", f"/equipment/{xrd}", PHONE, False, next_week),
    }
    async with Browser() as b:
        await b.call("Page.enable")
        await b.call("Emulation.setEmulatedMedia", features=[{"name": "hover", "value": "hover"}, {"name": "pointer", "value": "fine"}])
        await b.call("Page.addScriptToEvaluateOnNewDocument", source="addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.textContent = '.nb-cover-btn{display:none!important} .nb-icon *{outline:none!important}'; document.head.append(s) })")
        now = None
        for name, (person, path, (w, h, dpr, touch), dark, act) in shots.items():
            if ONLY and name not in ONLY:
                continue
            if now != (person, dark):
                await b.who(person, dark)
                now = (person, dark)
            await b.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=dpr, mobile=touch)
            await b.call("Emulation.setTouchEmulationEnabled", enabled=touch)
            await b.js("fetch('/api/notifications/read', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'}).then(r => r.status)")
            await b.call("Page.navigate", url=BASE + path)
            await b.until("document.querySelector('#root')?.innerText.length > 80")
            await asyncio.sleep(2.2)
            if act:
                await act(b)
            await b.js("document.querySelectorAll('.mantine-Notification-root').forEach(e => e.remove()); document.activeElement?.blur()")
            await b.call("Input.dispatchMouseEvent", type="mouseMoved", x=2, y=2)
            await b.js("document.fonts.ready.then(() => { document.body.style.fontSynthesis = 'none'; document.querySelectorAll('button').forEach(e => { e.style.letterSpacing = '0.001px' }) })")
            if '--debug' in sys.argv:
                print(await b.js("(() => { const r = document.querySelector('.nb-emoji')?.getBoundingClientRect(); if (!r) return ''; return document.elementsFromPoint(r.x + 1, r.y + 2).slice(0, 5).map(e => { const c = getComputedStyle(e); return e.tagName + '.' + e.className + ' o:' + c.outline + ' b:' + c.border + ' s:' + c.boxShadow + (e.matches(':focus-visible') ? ' FOCUS' : '') }).join('\\n') + '\\nsel ' + getSelection().toString().slice(0, 40) + '|' + getSelection().type })()"))
            await asyncio.sleep(0.5)
            (OUT / f"{name}.png").write_bytes(base64.b64decode((await b.call("Page.captureScreenshot"))["data"]))
            print(name, flush=True)


asyncio.run(main())

"""Writing without the hub, from end to end: a server, a door that can be shut (as the app's own does when the hub is away) and a real browser.
Usage: uv run --with websockets python scripts/prova_sem_hub.py <folder for the pictures>   (needs `npm run build` and chromium)"""

import asyncio
import base64
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets
from PIL import Image

SERVER, DOOR, DEBUG, SECRET = 8721, 8722, 9351, "senha-da-prova-1"
BASE, HERE = f"http://localhost:{SERVER}", f"http://localhost:{DOOR}"
pictures = Path(sys.argv[1])


class Door:
    shut, open = False, set()

    async def serve(self, r, w):
        self.open.add(w)
        try:
            if self.shut:
                await r.read(65536)
                w.write(b"HTTP/1.1 503 Service Unavailable\r\nX-Quanta-Hub: away\r\nContent-Length: 2\r\nConnection: close\r\n\r\nno")
                await w.drain()
                return
            r2, w2 = await asyncio.open_connection("127.0.0.1", SERVER)
            self.open.add(w2)

            async def pipe(a, b):
                while data := await a.read(65536):
                    b.write(data)
                    await b.drain()
                b.close()
            await asyncio.gather(pipe(r, w2), pipe(r2, w), return_exceptions=True)
        except OSError:
            pass
        finally:
            w.close()

    def close(self, shut):
        self.shut = shut
        for w in self.open:
            w.close()
        self.open.clear()


class Browser:
    def __init__(self, folder):
        self.folder = folder

    async def __aenter__(self):
        self.p = subprocess.Popen(["chromium", "--headless=new", f"--remote-debugging-port={DEBUG}", f"--user-data-dir={self.folder}", "--window-size=1200,900", "--lang=pt-BR", "about:blank"], stderr=subprocess.DEVNULL)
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

    async def until(self, code, why, seconds=25):
        end = time.time() + seconds
        while time.time() < end:
            try:
                if v := await self.js(code):
                    return v
            except RuntimeError:
                pass
            await asyncio.sleep(0.3)
        await self.picture("falhou")
        raise SystemExit(f"{why}\n{await self.js('document.body.innerText')}")

    async def go(self, path):
        await self.call("Page.navigate", url=HERE + path)
        await asyncio.sleep(1.5)

    async def write(self, text):
        """At the end of the page on the screen."""
        await self.until("!!document.querySelector('.bn-editor[contenteditable=true]')", "o editor não abriu")
        await self.js("(()=>{const e=document.querySelector('.bn-editor');e.focus();const s=getSelection();s.selectAllChildren(e);s.collapseToEnd()})()")
        await self.call("Input.insertText", text=text)

    async def picture(self, name):
        (pictures / f"{name}.png").write_bytes(base64.b64decode((await self.call("Page.captureScreenshot"))["data"]))

    async def status(self, what):
        await self.until(f"document.querySelector('.nb-status')?.textContent === {json.dumps(what)}", f"não disse “{what}”")


def sure(ok, why):
    if not ok:
        raise SystemExit(f"errado: {why}")
    print("certo:", why)


def person(name):
    c = httpx.Client(base_url=BASE, timeout=30)
    c.post("/api/auth/login", json={"username": name, "password": SECRET}).raise_for_status()
    c.patch("/api/auth/me", json={"locale": "pt-BR"})
    return c


def para(text):
    return {"type": "paragraph", "content": [{"type": "text", "text": text, "styles": {}}]}


async def prove(door, folder):
    boss = httpx.Client(base_url=BASE, timeout=30)
    boss.post("/api/auth/setup", json={"username": "chefe", "password": SECRET, "full_name": "Chefe"}).raise_for_status()
    ids = {n: boss.post("/api/users", json={"username": n, "password": SECRET, "role": "member", "full_name": f"{n.title()} Prova"}).raise_for_status().json()["id"] for n in ("lia", "rui")}
    lia, rui = person("lia"), person("rui")
    png = io.BytesIO()
    Image.new("RGB", (320, 120), (20, 130, 200)).save(png, "PNG")
    pic = lia.post("/api/notebook-files", files={"file": ("foto.png", png.getvalue(), "image/png")}).json()["url"]

    def page(title, *blocks, **kw):
        return lia.post("/api/entries", json={"title": title, "body": title, "blocks": json.dumps(list(blocks)), **kw}).raise_for_status().json()["id"]
    field, photo = page("Medidas do campo", para("antes")), page("Foto da amostra", para("a foto:"), {"type": "image", "props": {"url": pic}})
    shared = page("Protocolo", para("passo 1"))
    lia.put(f"/api/entries/{shared}/access", json={"scope": "private", "server_role": "view", "people": [{"user_id": ids["rui"], "role": "edit"}]}).raise_for_status()
    get = lambda i: lia.get(f"/api/entries/{i}").raise_for_status().json()  # noqa: E731

    async with Browser(folder) as b:
        for k in lia.cookies.jar:
            await b.call("Network.setCookie", name=k.name, value=k.value, url=HERE, expires=time.time() + 9e5)
        await b.go("/notebook?app=device")
        kept = "caches.open('quanta-files').then(c=>c.keys()).then(k=>k.length)"
        await b.until(kept, "a imagem não foi guardada no aparelho", 40)
        await b.until("caches.open('quanta-v2').then(async c=>{const w=await (await fetch('/offline.json')).json();return (await c.keys()).length>w.length})", "o app não foi guardado no aparelho", 60)
        await b.go(f"/notebook/entries/{field}")
        await b.write(" e durante")
        await b.status("Salvo")

        door.close(True)
        await b.write(" e sem o hub")
        await b.status("Guardado neste aparelho")
        await b.until("/guardada aqui|Pode continuar/.test(document.querySelector('[role=status]')?.textContent||'')", "não avisou que o hub sumiu")
        await b.picture("1-sem-hub")
        await b.go(f"/notebook/entries/{photo}?app=device")  # the whole app again, without any server
        await b.until("[...document.querySelectorAll('.bn-editor img')].some(i=>i.naturalWidth===320)", "a imagem não apareceu sem o hub")
        await b.picture("2-foto-sem-hub")
        await b.go(f"/notebook/entries/{shared}")
        await b.write(" da Lia")
        await b.status("Guardado neste aparelho")
        await b.go("/notebook")
        await b.until("[...document.querySelectorAll('button')].some(x=>x.ariaLabel==='Nova página'||x.textContent.trim()==='Nova página')||document.querySelector('.nb-hello')", "o caderno não abriu")
        await b.js("[...document.querySelectorAll('button')].filter(x=>x.offsetParent).find(x=>/em branco|Nova página/i.test(x.textContent+(x.ariaLabel||''))).click()")
        await b.until("/entries\\/-/.test(location.pathname)", "a página nova não abriu sem o hub")
        await b.until("!!document.querySelector('.nb-title-input')", "a página nova não abriu")
        await b.js("document.querySelector('.nb-title-input').focus()")
        await b.call("Input.insertText", text="Coleta na serra")
        await b.write("amostra 7, chuva")
        # a picture taken there
        await b.js("""(async()=>{const c=document.createElement('canvas');c.width=64;c.height=48;c.getContext('2d').fillRect(0,0,64,48);const f=new File([await new Promise(r=>c.toBlob(r))],'serra (1).png',{type:'image/png'})
          const d=new DataTransfer();d.items.add(f);document.querySelector('.bn-editor').dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}))})()""")
        await b.until("[...document.querySelectorAll('.bn-editor img')].some(i=>i.naturalWidth===64)", "a foto nova não entrou sem o hub")
        await b.status("Guardado neste aparelho")
        await b.picture("3-pagina-nova")
        above = await b.js("location.pathname")
        await b.js("[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='Novo caderno de escrita aqui dentro').click()")
        await b.until(f"location.pathname!=={json.dumps(above)}&&!!document.querySelector('canvas')", "o caderno de escrita não abriu sem o hub")
        await b.picture("4-caderno-novo")
        sure(len(lia.get("/api/entries").json()) == 3, "nada chegou ao hub enquanto ele estava longe")

    # somebody else writes on the shared page; the device is turned off and on again, still without the hub
    e = rui.get(f"/api/entries/{shared}").json()
    rui.put(f"/api/entries/{shared}", json={"title": "Protocolo", "body": "do Rui", "blocks": json.dumps([para("passo 1 do Rui")]), "base_revision": e["revision"]}).raise_for_status()
    async with Browser(folder) as b:
        await b.go("/notebook?app=device")
        await b.until("/Coleta na serra/.test(document.body.innerText)", "o que foi escrito sumiu ao fechar o app")
        await b.go(f"/notebook/entries/{field}")
        await b.until("/antes e durante e sem o hub/.test(document.querySelector('.bn-editor')?.textContent||'')", "o texto escrito sem o hub sumiu")
        await b.write(" e depois")
        await b.status("Guardado neste aparelho")
        door.close(False)
        await b.until("!document.querySelector('[role=status]')", "não percebeu que o hub voltou", 40)
        await b.picture("5-hub-voltou")
        await b.write(" fim")
        await b.status("Salvo")
        await b.call("Input.dispatchKeyEvent", type="keyDown", key="s", code="KeyS", modifiers=2, windowsVirtualKeyCode=83)
        await asyncio.sleep(2)
        now = get(field)
        sure(" ".join(now["body"].split()) == "antes e durante e sem o hub e depois fim" and now["draft"] is None, "o texto do campo chegou, e a página aberta continuou sem conflito")
        everything = lia.get("/api/entries").json()
        new = [x for x in everything if x["title"] == "Coleta na serra"]
        sure(len(new) == 1, "a página nova chegou uma vez só")
        whole = get(new[0]["id"])
        sure("amostra 7, chuva" in whole["blocks"] and "-1" not in "".join(re.findall(r"notebook-files/(-?\d+)", whole["blocks"])), "com o texto e o endereço certo da foto")
        files = re.findall(r"/api/notebook-files/\d+/[0-9a-f]{16}/[\w.%()~-]+", whole["blocks"])
        sure(files and lia.get(files[0]).status_code == 200, "a foto tirada sem o hub está no hub")
        book = [x for x in everything if x["parent_id"] == whole["id"]]
        sure(len(book) == 1 and book[0]["icon"] == "📓" and '"sheet"' in get(book[0]["id"])["blocks"], "o caderno de escrita criado dentro dela também")
        both = get(shared)
        sure("do Rui" in both["blocks"] and both["draft"] and "da Lia" in both["draft"]["blocks"], "a página que os dois mudaram guarda os dois textos")
        await b.go(f"/notebook/entries/{shared}")
        await b.until("/Usar o meu texto/.test(document.body.innerText)", "não ofereceu a escolha")
        await b.picture("6-escolha")
        await b.go(f"/notebook/entries/{new[0]['id']}")
        await b.until("[...document.querySelectorAll('.bn-editor img')].some(i=>i.naturalWidth===64)", "a foto nova não abre depois")
        for x in everything:
            sure("-17" not in get(x["id"])["body"] + get(x["id"])["blocks"], f"nenhum número provisório em “{x['title']}”")
        sure(lia.get(f"/api/entries/{field}/verify").json()["ok"], "a corrente de versões está inteira")
        # leaving takes the copies away
        await b.js("fetch('/api/auth/logout',{method:'POST'})")
        await b.go("/notebook")
        await b.until("!!document.querySelector('input[type=password]')", "não voltou à tela de entrar")
        left = await b.js("new Promise(ok=>{const r=indexedDB.open('quanta-offline',1);r.onsuccess=()=>{const q=r.result.transaction('kept').objectStore('kept').getAllKeys();q.onsuccess=()=>ok(q.result)}})")
        sure(left == [], "quem sai leva as cópias embora")


async def main():
    pictures.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        p = subprocess.Popen([sys.executable, "-m", "quanta.cli", "serve", "--port", str(SERVER)], env={**os.environ, "QUANTA_DATA_DIR": data, "QUANTA_UPDATES_URL": ""}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(60):
                try:
                    if httpx.get(f"{BASE}/api/health").is_success:
                        break
                except httpx.HTTPError:
                    await asyncio.sleep(0.5)
            door = Door()
            async with await asyncio.start_server(door.serve, "127.0.0.1", DOOR):
                await prove(door, folder)
        finally:
            p.terminate()


asyncio.run(main())

"""Windows only, run by GitHub (.github/workflows/desktop.yml): the installed app opens a made-up store, "Adicionar" is clicked like a person would,
and the picture that reaches Quanta's page is checked. Usage: uv run --with websockets --with pillow prova_loja.py <quanta-desktop.exe> <folder>"""

import asyncio
import base64
import http.server
import io
import json
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import websockets
from PIL import Image

PORT = 9155
# each colour says something: the phone's page would be red, the pop-up black, the end of the product green (below any screen), the name at the top magenta
PAGE = """<!DOCTYPE html><meta charset=utf-8><title>Fonte 12 V</title><style>body{margin:0;background:#fff;font:20px sans-serif}
header{height:60px;background:#eee;color:#f0f;font:bold 50px sans-serif}.a{height:1500px;background:#36c}.b{height:300px;background:#0a0}.c{height:4000px;background:#ccc}
@media(max-width:1250px){.a{background:#e00}}.pop{position:fixed;top:200px;left:200px;width:300px;height:200px;background:#000}</style>
<header>MMMM</header><main><h1>Fonte 12 V</h1><div class=a></div><div class=b></div><div class=c></div></main><div class=pop></div>"""


class Store(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE.encode())

    def log_message(self, *a):
        pass


def pages():
    """Every page of the app: each window has its own browser, and writes its port in its own folder."""
    for root in (os.environ["LOCALAPPDATA"], os.environ["APPDATA"]):
        for f in Path(root, "io.github.mey3rnery.quanta").rglob("DevToolsActivePort"):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{f.read_text().split()[0]}/json", timeout=3) as r:
                    yield from (t for t in json.load(r) if t["type"] == "page")
            except (OSError, IndexError, ValueError):
                pass


async def page(start):
    for _ in range(90):
        for t in pages():
            if t["url"].startswith(start):
                return await websockets.connect(t["webSocketDebuggerUrl"], max_size=None)
        await asyncio.sleep(1)
    raise SystemExit(f"a página {start} não abriu: {[t['url'] for t in pages()]}")


async def ask(ws, method, **params):
    ask.n = getattr(ask, "n", 0) + 1
    await ws.send(json.dumps({"id": ask.n, "method": method, "params": params}))
    while (r := json.loads(await ws.recv())).get("id") != ask.n:
        pass
    if "error" in r:
        raise SystemExit(f"{method}: {r['error']}")
    return r["result"]


async def js(ws, code):
    return (await ask(ws, "Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True))["result"].get("value")


def button(node, text):
    if node.get("nodeName") == "BUTTON" and any(c.get("nodeValue") == text for c in node.get("children", [])):
        return node["nodeId"]
    kids = [*node.get("children", []), *node.get("shadowRoots", [])]
    return next((found for k in kids if (found := button(k, text))), None)


async def prove(folder):
    main = await page("http://localhost:8642")
    await asyncio.sleep(5)
    if not await js(main, "!!window.quantaStore?.shots"):
        raise SystemExit("o app não diz que sabe tirar prints")
    want = {"url": f"http://127.0.0.1:{PORT}/produto", "target": {"budget": 1, "item": None}, "texts": {"add": "Adicionar", "reading": "Lendo", "back": "Voltar", "use": "Usar", "quanta": "Quanta", "move": "Mover"}}
    await js(main, f"window.quantaStore.take = (m) => {{ window.provado = m }}; location.href = 'quanta-app:loja?d=' + encodeURIComponent({json.dumps(json.dumps(want))})")
    store = await page(want["url"])
    await asyncio.sleep(6)
    wide = await js(store, "innerWidth")
    if not (add := button((await ask(store, "DOM.getDocument", depth=-1, pierce=True))["root"], "Adicionar")):
        raise SystemExit("a barra não apareceu")
    box = (await ask(store, "DOM.getBoxModel", nodeId=add))["model"]["content"]
    at = {"x": (box[0] + box[4]) / 2, "y": (box[1] + box[5]) / 2, "button": "left", "clickCount": 1}
    for kind in ("mousePressed", "mouseReleased"):
        await ask(store, "Input.dispatchMouseEvent", type=kind, **at)
    for _ in range(40):
        await asyncio.sleep(1)
        if await js(main, "!!window.provado"):
            break
    else:
        raise SystemExit("o produto não chegou ao Quanta")
    if not (shot := await js(main, "window.provado.shot")):
        raise SystemExit("veio sem o print")
    raw = base64.b64decode(shot)
    (folder / "loja.png").write_bytes(raw)
    seen = Image.open(io.BytesIO(raw)).convert("RGB")
    colours = {c for _, c in seen.getcolors(1 << 24)}
    bad = [why for why, wrong in {
        f"tamanho {seen.size}": seen.width != 1280 or not 2800 < seen.height < 3000,
        "página de celular": (238, 0, 0) in colours or (51, 102, 204) not in colours,
        "cortou o produto": (0, 170, 0) not in colours,
        "janela flutuante por cima": (0, 0, 0) in {seen.getpixel((x, 300)) for x in range(200, 500, 10)},
        "nome de quem entrou aparece": (255, 0, 255) in colours,
        "a janela não voltou ao tamanho dela": await js(store, "innerWidth") != wide,
        "a barra não voltou": await js(store, "getComputedStyle(document.querySelector('quanta-barra')).visibility") != "visible",
    }.items() if wrong]
    if bad:
        raise SystemExit("print errado: " + "; ".join(bad))
    print("print da loja certo:", seen.size, "janela de", wide)


def main():
    folder = Path(sys.argv[2])
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Store).serve_forever, daemon=True).start()
    app = subprocess.Popen([sys.argv[1]], env={**os.environ, "QUANTA_STORE_LOCAL": "1", "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": "--remote-debugging-port=0 --remote-allow-origins=*"})
    try:
        asyncio.run(prove(folder))
    finally:
        app.kill()


main()

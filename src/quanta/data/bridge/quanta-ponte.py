#!/usr/bin/env python3
"""Ponte do Quanta: manda para o Quanta cada arquivo novo da pasta onde este programa esta.

Uso: ponha este arquivo na pasta em que o equipamento salva e rode:  python3 quanta-ponte.py
So le e envia: nao apaga, nao move e nao renomeia nada. Funciona com Python 3.6 ou mais novo, sem instalar nada.
A chave de envio esta aqui dentro: nao passe este arquivo adiante."""
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

SERVER, TOKEN, CERT = "@SERVER@", "@TOKEN@", """@CERT@"""
EVERY = 10  # seconds between looks


def say(text):
    print(time.strftime("%H:%M:%S ") + text, flush=True)


def context():
    if not SERVER.startswith("https"):
        return None
    c = ssl.create_default_context()
    if CERT:  # made by the Quanta server itself
        c.load_verify_locations(cadata=CERT)
        c.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)
    return c


TLS = context()


def post(what, body, **query):
    req = urllib.request.Request(SERVER + "/api/bridge/" + what + "?" + urllib.parse.urlencode(query), data=body, method="POST",
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/octet-stream"})
    with urllib.request.urlopen(req, timeout=120, context=TLS) as r:
        return r.read().decode("utf-8")


def look(root):
    lines = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for n in names:
            p = os.path.join(base, n)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            try:
                s = os.stat(p)
                if os.path.islink(p) or "\n" in rel or "\t" in rel:
                    continue
                line = "%d\t%d\t%s" % (s.st_size, int(s.st_mtime), rel)
                line.encode("utf-8")
            except (OSError, UnicodeError):
                continue
            lines.append(line)
    wanted = post("check", "\n".join(lines).encode("utf-8"), now=int(time.time()))
    for rel in wanted.split("\n"):
        if rel:
            try:
                with open(os.path.join(root, *rel.split("/")), "rb") as f:
                    raw = f.read()
            except OSError:
                continue  # open in the program of the instrument: next time
            if post("file", raw, path=rel) == "ok":
                say("enviado: " + rel)


def main():
    root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__)))
    say("Ponte do Quanta ligada. Pasta: " + root)
    say("Deixe esta janela aberta. Para parar, feche-a ou aperte Ctrl+C.")
    fine = None
    while True:
        try:
            look(root)
            if fine is not True:
                say("conectado a " + SERVER)
            fine = True
        except urllib.error.HTTPError as e:
            if e.code == 401:
                say("Esta ponte foi desligada no Quanta. Baixe uma nova na pagina Pastas vigiadas.")
                return 1
            say("o Quanta respondeu erro %d; tentando de novo" % e.code)
        except (OSError, urllib.error.URLError) as e:
            if fine is not False:
                say("sem conexao com %s (%s); tentando de novo sozinho" % (SERVER, getattr(e, "reason", e)))
            fine = False
        time.sleep(EVERY)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass

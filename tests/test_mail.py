import dataclasses
import imaplib
import io
import shutil
import smtplib
import socket
import subprocess
import time
from email.message import EmailMessage

import pytest
from conftest import login_as

from quanta.mail import client as mc

# ---------------------------------------------------------------- unit tests (no server needed)


@pytest.mark.parametrize("name", ["INBOX", "Itens Enviados", "Lixeira/Ação & cia", "日本語", "[Gmail]/E-mails enviados"])
def test_imap_utf7_roundtrip(name):
    assert mc.imap_utf7_decode(mc.imap_utf7_encode(name)) == name
    assert mc.imap_utf7_encode("&") == "&-"


def test_sanitize_removes_scripts_and_blocks_trackers():
    html = (
        '<p onclick="steal()">Oi <b>Ana</b></p><script>alert(1)</script>'
        '<img src="https://tracker.example/pixel.gif"><img src="cid:fig1@x">'
        '<a href="javascript:alert(1)">x</a><a href="https://arxiv.org">artigo</a>'
        '<form action="https://evil"><input name="pw"></form><iframe src="https://evil"></iframe>'
    )
    clean, remote = mc.sanitize_html(html, lambda cid: f"/inline/{cid}")
    assert remote is True
    assert "script" not in clean and "onclick" not in clean and "javascript:" not in clean
    assert "<form" not in clean and "<iframe" not in clean and "<input" not in clean
    # the tag must stay a valid <img>: nothing may leak out as visible text
    assert '<img src="" data-remote-src="https://tracker.example/pixel.gif">' in clean
    assert clean.count("<img") == 2 and "data-remote-src" not in clean.replace('<img src="" data-remote-src', "")
    assert 'src="/inline/fig1@x"' in clean
    assert 'href="https://arxiv.org"' in clean and "noopener" in clean


def test_suggest_servers():
    assert mc.suggest("ana@gmail.com")["imap_host"] == "imap.gmail.com"
    assert mc.suggest("ana@gmail.com")["save_sent"] is False  # Gmail keeps sent mail itself
    s = mc.suggest("ana@if.ufx.br")
    assert (s["imap_host"], s["smtp_host"], s["imap_port"]) == ("imap.if.ufx.br", "smtp.if.ufx.br", 993)


def test_private_hosts_are_blocked_unless_allowed():
    with pytest.raises(mc.MailError, match="private network"):
        mc.check_host("127.0.0.1", allow_private=False)
    with pytest.raises(mc.MailError, match="private network"):
        mc.check_host("192.168.0.10", allow_private=False)
    mc.check_host("127.0.0.1", allow_private=True)


def test_secret_encryption_roundtrip(app):
    from quanta.core import crypto

    s = app.state.settings
    token = crypto.encrypt(s, "minha-senha-de-app")
    assert "minha" not in token and crypto.decrypt(s, token) == "minha-senha-de-app"
    key = s.data_dir / "secret.key"
    assert key.exists() and oct(key.stat().st_mode & 0o777) == "0o600"


def test_account_requires_reachable_public_server(app, admin):
    r = admin.put("/api/mail/account", json={
        "email": "x@lab.test", "password": "p", "imap_host": "127.0.0.1", "smtp_host": "127.0.0.1"})
    assert r.status_code == 502 and "private network" in r.json()["detail"]
    assert admin.get("/api/mail/account").json() is None
    assert admin.get("/api/mail/unread").json() == {"count": None}


# ---------------------------------------------------------------- integration with a real mail server


def _free_port_ready(host, port, timeout=40):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except OSError:
            time.sleep(0.5)
    return False


@pytest.fixture(scope="module")
def greenmail():
    """GreenMail test server (SMTP + IMAP, any login accepted) in Docker."""
    if not shutil.which("docker") or subprocess.run(["docker", "info"], capture_output=True).returncode:
        pytest.skip("docker not available: mail integration test skipped")
    name = f"quanta-greenmail-{int(time.time())}"
    run = subprocess.run(
        ["docker", "run", "-d", "--rm", "--name", name, "-p", "127.0.0.1::3025", "-p", "127.0.0.1::3143",
         "-e", "GREENMAIL_OPTS=-Dgreenmail.setup.test.smtp -Dgreenmail.setup.test.imap -Dgreenmail.hostname=0.0.0.0 -Dgreenmail.auth.disabled",
         "greenmail/standalone:2.1.2"], capture_output=True, text=True)
    if run.returncode:
        pytest.skip(f"could not start GreenMail: {run.stderr[:200]}")
    try:
        def port(p):
            out = subprocess.run(["docker", "port", name, str(p)], capture_output=True, text=True).stdout
            return int(out.strip().splitlines()[0].rsplit(":", 1)[1])

        smtp, imap = port(3025), port(3143)
        assert _free_port_ready("127.0.0.1", smtp) and _free_port_ready("127.0.0.1", imap)
        time.sleep(1.0)
        yield {"smtp": smtp, "imap": imap}
    finally:
        subprocess.run(["docker", "stop", name], capture_output=True)


def deliver(gm, to, subject, text, html=None, attach=None, frm="carla@ufy.test"):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = f"Carla Mendes <{frm}>", to, subject
    m["Message-ID"] = f"<{time.time()}@ufy.test>"
    m.set_content(text)
    if html:
        m.add_alternative(html, subtype="html")
    if attach:
        m.add_attachment(attach[1], maintype="application", subtype="pdf", filename=attach[0])
    with smtplib.SMTP("127.0.0.1", gm["smtp"], timeout=10) as s:
        s.send_message(m)


def test_mailbox_end_to_end(app, admin, greenmail):
    app.state.settings = dataclasses.replace(app.state.settings, mail_allow_private_hosts=True)
    bia = login_as(app, admin, "bia", "member")
    addr = "bia@lab.test"
    # a Trash folder like real servers have
    c = imaplib.IMAP4("127.0.0.1", greenmail["imap"])
    c.login(addr, "x")
    c.create('"Lixeira"')
    c.logout()

    account = {
        "email": addr, "display_name": "Bia Souza", "password": "senha-de-app",
        "imap_host": "127.0.0.1", "imap_port": greenmail["imap"], "imap_security": "none",
        "smtp_host": "127.0.0.1", "smtp_port": greenmail["smtp"], "smtp_security": "none", "save_sent": False,
    }
    r = bia.put("/api/mail/account", json=account)
    assert r.status_code == 200, r.text
    assert "password" not in r.json() and r.json()["username"] == addr

    deliver(greenmail, addr, "Resultados do SQUID — ação necessária", "Segue em anexo.\nAbraço",
            html='<p>Segue em anexo.</p><img src="https://tracker.example/p.gif"><script>x()</script>',
            attach=("m_vs_t.pdf", b"%PDF-1.4 fake"))
    deliver(greenmail, addr, "Reunião", "Quinta às 10h")

    folders = bia.get("/api/mail/folders").json()
    assert [f["special"] for f in folders][:1] == ["inbox"] and any(f["special"] == "trash" for f in folders)
    assert bia.get("/api/mail/unread").json() == {"count": 2}

    lst = bia.get("/api/mail/messages", params={"folder": "INBOX"}).json()
    assert lst["total"] == 2
    first = next(m for m in lst["messages"] if m["subject"].startswith("Resultados"))
    assert first["from"][0]["name"] == "Carla Mendes" and first["has_attachments"] and not first["seen"]
    assert bia.get("/api/mail/messages", params={"q": "Quinta"}).json()["total"] == 1

    assert all(m["date"] for m in lst["messages"])  # no Date header → server arrival time
    full = bia.get(f"/api/mail/messages/{first['uid']}").json()
    assert full["date"]
    assert full["subject"] == "Resultados do SQUID — ação necessária"
    assert "script" not in full["html"] and full["remote_images"] is True
    assert full["attachments"][0]["filename"] == "m_vs_t.pdf"
    assert bia.get("/api/mail/unread").json() == {"count": 1}  # reading marks as seen
    att = bia.get(f"/api/mail/messages/{first['uid']}/attachments/0")
    assert att.content == b"%PDF-1.4 fake" and "m_vs_t.pdf" in att.headers["content-disposition"]

    # flag, reply (with Markdown + attachment), and the reply reaches the other side
    assert bia.post(f"/api/mail/messages/{first['uid']}/flags", json={"flagged": True}).status_code == 204
    assert next(m for m in bia.get("/api/mail/messages").json()["messages"] if m["uid"] == first["uid"])["flagged"]
    r = bia.post("/api/mail/send", data={
        "to": "carla@ufy.test", "subject": "Re: Resultados do SQUID", "body": "Obrigada! Vi o **ajuste**.",
        "reply_uid": str(first["uid"]), "reply_folder": "INBOX"},
        files=[("files", ("notas.txt", io.BytesIO(b"T_C = 120 K"), "text/plain"))])
    assert r.status_code == 201, r.text
    c = imaplib.IMAP4("127.0.0.1", greenmail["imap"])
    c.login("carla@ufy.test", "x")
    c.select("INBOX")
    typ, data = c.search(None, "ALL")
    typ, msg = c.fetch(data[0].split()[-1], "(RFC822)")
    c.logout()
    raw = msg[0][1].decode(errors="replace")
    assert "Re: Resultados do SQUID" in raw and "In-Reply-To:" in raw and "notas.txt" in raw
    assert "<strong>ajuste</strong>" in raw and "From: Bia Souza <bia@lab.test>" in raw

    # share in the chat, then move to trash
    caio = login_as(app, admin, "caio", "member")
    conv = bia.post("/api/chat/direct", json={"user_id": caio.get("/api/auth/me").json()["id"]}).json()
    shared = bia.post(f"/api/mail/messages/{first['uid']}/to-chat", json={"conversation_id": conv["id"], "note": "Olha isso"})
    assert shared.status_code == 201, shared.text
    assert "E-mail de Carla Mendes" in shared.json()["body"] and shared.json()["attachments"][0]["filename"] == "m_vs_t.pdf"
    assert bia.post(f"/api/mail/messages/{first['uid']}/move", json={"to": "trash"}).status_code == 204
    assert bia.get("/api/mail/messages").json()["total"] == 1
    assert bia.get("/api/mail/messages", params={"folder": "Lixeira"}).json()["total"] == 1

    # wrong password → clear error, nothing saved
    bad = {**account, "password": None, "imap_port": 1}
    assert bia.put("/api/mail/account", json=bad).status_code == 502
    assert bia.get("/api/mail/account").json()["imap_port"] == greenmail["imap"]

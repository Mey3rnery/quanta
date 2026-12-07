import dataclasses
import io

import pytest
from conftest import PASSWORD, login_as
from fastapi.testclient import TestClient


@pytest.fixture
def people(app, admin):
    c = {name: login_as(app, admin, name, "member") for name in ("bia", "caio", "duda")}
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    return {"ids": ids, **c}


def send(client, conv_id, body="", **form):
    files = form.pop("files", None)
    r = client.post(f"/api/chat/conversations/{conv_id}/messages", data={"body": body, **form}, files=files)
    assert r.status_code == 201, r.text
    return r.json()


def test_direct_conversation_is_unique_per_pair(people):
    bia, caio, ids = people["bia"], people["caio"], people["ids"]
    a = bia.post("/api/chat/direct", json={"user_id": ids["caio"]}).json()
    b = caio.post("/api/chat/direct", json={"user_id": ids["bia"]}).json()
    assert a["id"] == b["id"] and a["kind"] == "direct"
    assert a["title"] == "caio" and b["title"] == "bia"  # each side sees the other's name
    assert bia.post("/api/chat/direct", json={"user_id": ids["bia"]}).status_code == 422
    # outsiders can't read it
    assert people["duda"].get(f"/api/chat/conversations/{a['id']}/messages").status_code == 404


def test_messages_markdown_latex_unread_and_read(people):
    bia, caio, ids = people["bia"], people["caio"], people["ids"]
    conv = bia.post("/api/chat/direct", json={"user_id": ids["caio"]}).json()
    m = send(bia, conv["id"], "Olha o ajuste: $\\chi^2/\\nu = 1.03$ **ótimo**")
    assert 'class="math inline"' in m["html"] and "<strong>ótimo</strong>" in m["html"]
    assert send(bia, conv["id"], "<script>alert(1)</script>")["html"].count("<script>") == 0
    assert caio.get("/api/chat/unread").json() == {"count": 2}
    assert bia.get("/api/chat/unread").json() == {"count": 0}  # own messages are read
    listed = caio.get("/api/chat/conversations").json()[0]
    assert listed["unread"] == 2 and "script" in listed["last_message"]
    caio.post(f"/api/chat/conversations/{conv['id']}/read", json={"message_id": m["id"] + 1})
    assert caio.get("/api/chat/unread").json() == {"count": 0}
    # replies carry an excerpt of the original
    r = send(caio, conv["id"], "concordo", reply_to_id=str(m["id"]))
    assert r["reply_to"]["id"] == m["id"] and r["reply_to"]["author"] == "bia"
    assert bia.post(f"/api/chat/conversations/{conv['id']}/messages", data={"body": ""}).status_code == 422


def test_groups_membership_and_system_messages(people):
    bia, caio, duda, ids = people["bia"], people["caio"], people["duda"], people["ids"]
    g = bia.post("/api/chat/groups", json={"title": "Artigo perovskitas", "member_ids": [ids["caio"]]}).json()
    assert g["my_role"] == "owner" and {m["username"] for m in g["members"]} == {"bia", "caio"}
    assert duda.get(f"/api/chat/conversations/{g['id']}").status_code == 404
    # only the owner adds people
    assert caio.post(f"/api/chat/conversations/{g['id']}/members", json={"user_ids": [ids["duda"]]}).status_code == 403
    bia.post(f"/api/chat/conversations/{g['id']}/members", json={"user_ids": [ids["duda"]]})
    assert duda.get(f"/api/chat/conversations/{g['id']}").status_code == 200
    events = [m for m in duda.get(f"/api/chat/conversations/{g['id']}/messages").json() if m["kind"] == "system"]
    assert [e["body"] for e in events][-1].count("duda") == 1
    # leaving: the owner leaves and the group keeps an owner
    assert bia.delete(f"/api/chat/conversations/{g['id']}/members/{ids['bia']}").status_code == 204
    roles = {m["username"]: m["role"] for m in caio.get(f"/api/chat/conversations/{g['id']}").json()["members"]}
    assert roles == {"caio": "owner", "duda": "member"}
    assert bia.get(f"/api/chat/conversations/{g['id']}").status_code == 404


def test_code_messages_line_comments_and_download(people):
    bia, caio, ids = people["bia"], people["caio"], people["ids"]
    conv = bia.post("/api/chat/direct", json={"user_id": ids["caio"]}).json()
    code = "import numpy as np\nE = np.linalg.eigvalsh(H)\nprint(E[:5])\n"
    m = send(bia, conv["id"], code, kind="code", code_language="python", code_filename="autovalores.py")
    assert m["kind"] == "code" and m["html"] == "" and m["code_filename"] == "autovalores.py"
    r = caio.post(f"/api/chat/messages/{m['id']}/comments", json={"line": 2, "body": "H é hermitiana? use eigh"})
    assert r.status_code == 201
    assert [(c["line"], c["author"]["username"]) for c in r.json()["comments"]] == [(2, "caio")]
    assert caio.post(f"/api/chat/messages/{m['id']}/comments", json={"line": 99, "body": "x"}).status_code == 422
    d = bia.get(f"/api/chat/messages/{m['id']}/download")
    assert d.content.decode() == code and "autovalores.py" in d.headers["content-disposition"]
    # only the author deletes a comment
    cid = r.json()["comments"][0]["id"]
    assert bia.delete(f"/api/chat/comments/{cid}").status_code == 403
    assert caio.delete(f"/api/chat/comments/{cid}").status_code == 204


def test_files_images_and_commenting_a_code_file(people):
    bia, caio, ids = people["bia"], people["caio"], people["ids"]
    conv = bia.post("/api/chat/direct", json={"user_id": ids["caio"]}).json()
    png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"0" * 100
    pw_in = b"&control\n  calculation = 'scf'\n/\n&system\n  ecutwfc = 60\n/\n"
    m = send(bia, conv["id"], "figura e input", files=[
        ("files", ("bandas.png", io.BytesIO(png), "image/png")),
        ("files", ("si.scf.in", io.BytesIO(pw_in), "application/octet-stream")),
        ("files", ("pagina.html", io.BytesIO(b"<script>alert(1)</script>"), "text/html")),
    ])
    img, inp, html = m["attachments"]
    r = caio.get(f"/api/chat/attachments/{img['id']}?inline=1")
    assert r.content == png and r.headers["content-type"] == "image/png" and r.headers["content-disposition"].startswith("inline")
    # an HTML file is never rendered by the browser, only downloaded
    r = caio.get(f"/api/chat/attachments/{html['id']}?inline=1")
    assert r.headers["content-type"] == "application/octet-stream" and r.headers["content-disposition"].startswith("attachment")
    assert caio.get(f"/api/chat/attachments/{inp['id']}/text").json() == {"text": pw_in.decode(), "truncated": False}
    assert caio.get(f"/api/chat/attachments/{img['id']}/text").status_code == 415  # binary
    r = caio.post(f"/api/chat/messages/{m['id']}/comments", json={"line": 5, "body": "ecutwfc 60 Ry basta?", "attachment_id": inp["id"]})
    assert r.json()["comments"][0]["attachment_id"] == inp["id"]
    # files are only for members
    assert people["duda"].get(f"/api/chat/attachments/{img['id']}").status_code == 404


def test_upload_limit(app, people):
    app.state.settings = dataclasses.replace(app.state.settings, max_upload_mb=1)
    conv = people["bia"].post("/api/chat/direct", json={"user_id": people["ids"]["caio"]}).json()
    big = io.BytesIO(b"x" * (1024 * 1024 + 10))
    r = people["bia"].post(f"/api/chat/conversations/{conv['id']}/messages", data={"body": ""}, files=[("files", ("grande.bin", big, "application/octet-stream"))])
    assert r.status_code == 413


def test_edit_and_delete_own_messages(people):
    bia, caio, ids = people["bia"], people["caio"], people["ids"]
    conv = bia.post("/api/chat/direct", json={"user_id": ids["caio"]}).json()
    m = send(bia, conv["id"], "rascunho")
    assert caio.patch(f"/api/chat/messages/{m['id']}", json={"body": "hack"}).status_code == 403
    e = bia.patch(f"/api/chat/messages/{m['id']}", json={"body": "versão final"}).json()
    assert e["body"] == "versão final" and e["edited_at"]
    bia.delete(f"/api/chat/messages/{m['id']}")
    gone = caio.get(f"/api/chat/conversations/{conv['id']}/messages").json()[-1]
    assert gone["deleted"] and gone["body"] == ""


def test_realtime_delivery_over_websocket(app, people):
    bia, ids = people["bia"], people["ids"]
    conv = bia.post("/api/chat/direct", json={"user_id": ids["caio"]}).json()
    caio_ws = TestClient(app)
    caio_ws.post("/api/auth/login", json={"username": "caio", "password": PASSWORD})
    with caio_ws.websocket_connect("/api/chat/ws") as ws:
        sent = send(bia, conv["id"], "chegou na hora?")
        event = ws.receive_json()
        assert event["type"] == "message" and event["message"]["id"] == sent["id"]
        assert event["message"]["author"]["username"] == "bia"
        # presence: caio shows as online for bia while connected
        members = {m["username"]: m["online"] for m in bia.get(f"/api/chat/conversations/{conv['id']}").json()["members"]}
        assert members["caio"] is True
    members = {m["username"]: m["online"] for m in bia.get(f"/api/chat/conversations/{conv['id']}").json()["members"]}
    assert members["caio"] is False


def test_websocket_requires_login(anon):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with anon.websocket_connect("/api/chat/ws") as ws:
            ws.receive_json()


def test_email_by_preference(app, people, monkeypatch):
    from quanta.chat import api as chat_api

    sent = []
    monkeypatch.setattr(chat_api, "send_email", lambda s, to, subject, body: sent.append((to, subject, body)))
    app.state.settings = dataclasses.replace(app.state.settings, smtp_host="smtp.x", smtp_from="q@x")
    bia, caio, duda, ids = people["bia"], people["caio"], people["duda"], people["ids"]
    caio.patch("/api/auth/me", json={"email": "caio@lab.br"})
    duda.patch("/api/auth/me", json={"email": "duda@lab.br"})
    duda.put("/api/chat/settings", json={"email_mode": "never"})
    g = bia.post("/api/chat/groups", json={"title": "Grupo DFT", "member_ids": [ids["caio"], ids["duda"]]}).json()
    send(bia, g["id"], "reunião amanhã às 10h")
    assert [s[0] for s in sent] == ["caio@lab.br"]  # duda chose "never"; caio is offline
    assert "reunião amanhã" in sent[0][2] and "/chat/" in sent[0][2]
    send(bia, g["id"], "e tragam os dados")
    assert len(sent) == 1  # cooldown: no flood of e-mails
    assert caio.get("/api/chat/settings").json() == {"email_mode": "offline"}

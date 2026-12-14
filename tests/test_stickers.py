import io
import json
import struct
import zipfile

import pytest
from conftest import login_as

from quanta.stickers.api import sniff

WEBP = b"RIFF" + struct.pack("<I", 30) + b"WEBPVP8 " + b"\x00" * 40
WEBP_ANIM = b"RIFF" + struct.pack("<I", 30) + b"WEBPVP8X" + b"\x0a\x00\x00\x00" + b"\x02" + b"\x00" * 40
GIF = b"GIF89a" + b"\x00" * 40
MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 40
M4A = b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 40
OGG = b"OggS" + b"\x00" * 40
WAV = b"RIFF" + struct.pack("<I", 36) + b"WAVEfmt " + b"\x00" * 40


@pytest.mark.parametrize("data, name, expected", [
    (WEBP, "a.webp", ("image", "image/webp")),
    (WEBP_ANIM, "a.webp", ("animated", "image/webp")),
    (GIF, "x.gif", ("animated", "image/gif")),
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, "p.png", ("image", "image/png")),
    (MP4, "v.mp4", ("video", "video/mp4")),
    (M4A, "a.m4a", ("audio", "audio/mp4")),
    (OGG, "tururu.ogg", ("audio", "audio/ogg")),
    (WAV, "b.wav", ("audio", "audio/wav")),
    (b"ID3" + b"\x00" * 40, "meme.mp3", ("audio", "audio/mpeg")),
    (b"<svg onload=alert(1)>", "evil.webp", None),  # extension lies: content decides
    (b"%PDF-1.4", "doc.pdf", None),
])
def test_sniff_by_content(data, name, expected):
    assert sniff(data, name) == expected


def zip_of(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return buf.getvalue()


@pytest.fixture
def two(app, admin):
    return login_as(app, admin, "bia", "member"), login_as(app, admin, "caio", "member")


def test_import_files_wastickers_and_send(two):
    bia, caio = two
    pack = bia.post("/api/stickers/packs", json={"name": "Novo pacote"}).json()
    wa = zip_of({"title.txt": b"Fisicos memes", "author.txt": b"Bia", "tray.png": b"\x89PNG\r\n\x1a\n",
                 "1.webp": WEBP, "2.webp": WEBP_ANIM, "__MACOSX/._1.webp": b"junk", "leia.txt": b"oi"})
    r = bia.post(f"/api/stickers/packs/{pack['id']}/import", files=[
        ("files", ("pack.wastickers", io.BytesIO(wa), "application/octet-stream")),
        ("files", ("dança.gif", io.BytesIO(GIF), "image/gif")),
        ("files", ("tururu.ogg", io.BytesIO(OGG), "audio/ogg")),
        ("files", ("repetida.webp", io.BytesIO(WEBP), "image/webp")),
    ]).json()
    assert r["added"] == 4
    assert {s["reason"] for s in r["skipped"]} == {"not an image, GIF, video or audio file", "already in this pack"}
    p = r["pack"]
    assert p["name"] == "Fisicos memes" and p["author"] == "Bia"  # taken from the .wastickers
    assert [s["kind"] for s in p["stickers"]] == ["image", "animated", "animated", "audio"]

    # caio can't see a private pack; sharing makes it visible to everyone
    assert caio.get("/api/stickers/packs").json() == []
    assert caio.get(f"/api/stickers/{p['stickers'][0]['id']}/file").status_code == 404
    bia.patch(f"/api/stickers/packs/{p['id']}", json={"shared": True})
    assert [x["name"] for x in caio.get("/api/stickers/packs").json()] == ["Fisicos memes"]
    assert caio.patch(f"/api/stickers/packs/{p['id']}", json={"name": "hack"}).status_code == 403

    # send in a chat; the message keeps working after the pack is deleted
    conv = bia.post("/api/chat/direct", json={"user_id": caio.get("/api/auth/me").json()["id"]}).json()
    gif = next(s for s in p["stickers"] if s["kind"] == "animated" and s["name"] == "dança")
    m = bia.post(f"/api/chat/conversations/{conv['id']}/messages",
                 data={"kind": "sticker", "meta": json.dumps({"sticker_id": gif["id"]})}).json()
    assert m["kind"] == "sticker" and m["sticker"]["kind"] == "animated"
    assert caio.get("/api/chat/conversations").json()[0]["last_message"] == "Figurinha"
    # caio keeps it in his own "Salvas" pack
    saved = caio.post("/api/stickers/save", json={"message_id": m["id"]}).json()
    assert saved["name"] == "Salvas" and len(saved["stickers"]) == 1
    bia.delete(f"/api/stickers/packs/{p['id']}")
    r = caio.get(m["sticker"]["url"])
    assert r.status_code == 200 and r.content == GIF and r.headers["content-type"] == "image/gif"
    # not visible to outsiders of the conversation, nor sendable by someone who can't see the pack
    assert caio.post(f"/api/chat/conversations/{conv['id']}/messages",
                     data={"kind": "sticker", "meta": json.dumps({"sticker_id": gif["id"]})}).status_code == 404


def test_zip_bomb_and_too_many_files_are_refused(two):
    bia, _ = two
    pack = bia.post("/api/stickers/packs", json={"name": "x"}).json()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bomb.webp", b"\x00" * (210 * 1024 * 1024))  # compresses to ~200 KB
    r = bia.post(f"/api/stickers/packs/{pack['id']}/import", files=[("files", ("bomb.zip", io.BytesIO(buf.getvalue()), "application/zip"))])
    assert r.status_code == 413
    many = zip_of({f"{i}.webp": WEBP for i in range(401)})
    r = bia.post(f"/api/stickers/packs/{pack['id']}/import", files=[("files", ("many.zip", io.BytesIO(many), "application/zip"))])
    assert r.status_code == 413


def test_appearance_settings_and_wallpapers(two):
    bia, caio = two
    s = bia.get("/api/chat/settings").json()
    assert s == {"email_mode": "offline", "layout": "bubbles", "accent": "indigo", "wallpaper": "default",
                 "wallpaper_dim": 0, "font_size": 15}
    s = bia.put("/api/chat/settings", json={"accent": "teal", "wallpaper": "graph", "layout": "list", "font_size": 17}).json()
    assert (s["accent"], s["wallpaper"], s["layout"], s["font_size"], s["email_mode"]) == ("teal", "graph", "list", 17, "offline")
    assert bia.put("/api/chat/settings", json={"accent": "rainbow"}).status_code == 422
    assert bia.put("/api/chat/settings", json={"wallpaper": "https://evil/x.png"}).status_code == 422

    # own picture as background: only the owner can use or fetch it
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
    up = bia.post("/api/chat/wallpapers", files={"file": ("praia.png", io.BytesIO(png), "image/png")}).json()
    assert bia.put("/api/chat/settings", json={"wallpaper": up["value"]}).json()["wallpaper"] == up["value"]
    assert bia.get(up["url"]).content == png
    assert caio.get(up["url"]).status_code == 404
    assert caio.put("/api/chat/settings", json={"wallpaper": up["value"]}).status_code == 422
    assert bia.post("/api/chat/wallpapers", files={"file": ("x.html", io.BytesIO(b"<html>"), "text/html")}).status_code == 415

    # a different look for one conversation
    conv = bia.post("/api/chat/direct", json={"user_id": caio.get("/api/auth/me").json()["id"]}).json()
    c = bia.patch(f"/api/chat/conversations/{conv['id']}/me", json={"wallpaper": "stars", "accent": "pink"}).json()
    assert (c["wallpaper"], c["accent"], c["muted"]) == ("stars", "pink", False)
    assert caio.get(f"/api/chat/conversations/{conv['id']}").json()["wallpaper"] == ""  # personal
    c = bia.patch(f"/api/chat/conversations/{conv['id']}/me", json={"wallpaper": "", "accent": ""}).json()
    assert (c["wallpaper"], c["accent"]) == ("", "")

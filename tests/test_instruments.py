import base64
import os
import socket
import sys
import threading


import pytest

from quanta.instruments.api import run_feeds
from quanta.instruments.dialects import DIALECTS


@pytest.mark.parametrize("key, raw, text, unit, stable", [
    ("sics", b"S S     100.00 g\r\n", "100.00", "g", True),
    ("sics", b"S D      -0.0120 g\r\n", "-0.0120", "g", False),
    ("sics", b"S A\r\nS S    12.340 g\r\n", "12.340", "g", True),
    ("sbi", b"N     +  123.56 g  \r\n", "123.56", "g", True),
    ("sbi", b"+  123.56    \r\n", "123.56", "", False),
    ("ohaus", b"   12.34 g ?\r\n", "12.34", "g", False),
    ("aandd", b"ST,+00123.450  g\r\n", "123.450", "g", True),
    ("aandd", b"US,-00000.012  g\r\n", "-0.012", "g", False),
    ("shimadzu", b"S    1.2345g\r", "1.2345", "g", True),
    ("listen", b"13/12/2026 10:32\r\nPeso  12,3450 g\r\nID 42\r\n", "12.3450", "g", None),
    ("scpi", b"+1.2340E-03\n", "1.2340E-03", "", None),
])
def test_answers(key, raw, text, unit, stable):
    p = DIALECTS[key].parse(raw)
    assert (p.text, p.unit, p.stable, p.error) == (text, unit, stable, "")


def test_troubles():
    for key, raw in [("sics", b"S +\r\n"), ("sics", b"S I\r\n"), ("sics", b"ES\r\n"), ("aandd", b"OL,+9999999E+19\r\n"), ("scpi", b"9.9E37\n")]:
        assert DIALECTS[key].parse(raw).error
    assert DIALECTS["sics"].parse(b"S A\r\n") is None


@pytest.fixture
def meter():
    """A multimeter on the network."""
    s = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            with c:
                while got := c.recv(100):
                    c.sendall({b"*IDN?\n": b"ACME,DMM,123,1.0\n", b"KRDG? A\n": b"+4.215\n"}.get(got, b""))

    threading.Thread(target=serve, daemon=True).start()
    yield s.getsockname()[1]
    s.close()


def test_reading_and_meters(app, admin, member, meter):
    lab = admin.post("/api/labs", json={"name": "Baixas temperaturas", "code": "LBT"}).json()["id"]
    body = {"lab_id": lab, "name": "Termômetro", "dialect": "scpi", "conn": {"kind": "tcp", "host": "127.0.0.1", "port": meter},
            "quantities": [{"name": "Temperatura A", "command": "KRDG? A", "unit": "K"}]}
    assert member.post("/api/instruments", json=body).status_code == 403
    assert admin.post("/api/instruments/look", json={"conn": body["conn"]}).json()["dialect"] == "scpi"
    i = admin.post("/api/instruments", json=body).json()
    assert i["identity"] == "ACME,DMM,123,1.0"
    assert member.post(f"/api/instruments/{i['id']}/peek", json={}).status_code == 404  # not of the lab
    m = admin.post(f"/api/instruments/{i['id']}/measures", json={"quantity": "Temperatura A"}).json()
    assert (m["text"], m["unit"], m["raw"], m["via"]) == ("4.215", "K", "+4.215\n", "server")
    assert member.get(f"/api/measures/{m['id']}").status_code == 404
    eq = admin.post("/api/equipment", json={"name": "Criostato", "lab_id": lab}).json()["id"]
    ch = admin.post(f"/api/equipment/{eq}/sensors", json={"name": "T", "unit": "K"}).json()["id"]
    assert admin.post(f"/api/instruments/{i['id']}/feeds", json={"channel_id": ch, "quantity": "Temperatura A"}).status_code == 201
    with app.state.sessionmaker() as db:
        run_feeds(db)
    assert admin.get(f"/api/maintenance/sensors/{ch}/readings").json()["readings"][-1]["value"] == 4.215


def test_pretend_balance(admin):
    lab = admin.post("/api/labs", json={"name": "Química", "code": "LQ"}).json()["id"]
    i = admin.post("/api/instruments", json={"lab_id": lab, "name": "Balança", "dialect": "sics", "conn": {"kind": "demo"}}).json()["id"]
    m = admin.post(f"/api/instruments/{i}/measures", json={}).json()
    assert m["unit"] == "g" and m["stable"] and m["via"] == "demo" and m["raw"].startswith("S S")


@pytest.mark.skipif(sys.platform == "win32", reason="precisa de uma porta de mentira")
def test_balance_on_a_cable(admin):
    import tty

    ours, theirs = os.openpty()
    tty.setraw(theirs)

    def serve():
        while True:
            try:
                got = os.read(ours, 100)
            except OSError:
                return
            os.write(ours, {b"I2\r\n": b'I2 A "XS205 220.0000 g"\r\n', b"S\r\n": b"S S   2.5004 g\r\n"}.get(got, b"ES\r\n"))

    threading.Thread(target=serve, daemon=True).start()
    lab = admin.post("/api/labs", json={"name": "Química", "code": "LQ"}).json()["id"]
    conn = {"kind": "serial", "port": os.ttyname(theirs)}
    found = admin.post("/api/instruments/look", json={"conn": conn}).json()
    assert found["dialect"] == "sics" and "XS205" in found["identity"]
    i = admin.post("/api/instruments", json={"lab_id": lab, "name": "Balança", "dialect": "sics", "conn": found["conn"]}).json()["id"]
    assert admin.post(f"/api/instruments/{i}/measures", json={}).json()["text"] == "2.5004"


def test_read_on_the_persons_computer(admin):
    lab = admin.post("/api/labs", json={"name": "Química", "code": "LQ"}).json()["id"]
    i = admin.post("/api/instruments", json={"lab_id": lab, "name": "Balança", "dialect": "sics", "where": "here", "conn": {"kind": "serial"}}).json()
    assert base64.b64decode(i["talk"]["read"]) == b"S\r\n"
    said = base64.b64encode(b"S D   2.5004 g\r\n").decode()
    assert admin.post(f"/api/instruments/{i['id']}/measures", json={"raw": said}).status_code == 409  # still moving
    m = admin.post(f"/api/instruments/{i['id']}/measures", json={"raw": said, "moving": True}).json()
    assert m["stable"] is False and m["via"] == "here"
    page = admin.post("/api/entries", json={"title": "x", "body": f"[2,5 g](/measures/{m['id']})"}).json()["id"]
    assert admin.get(f"/api/refs/measure/{m['id']}").json()["entries"][0]["id"] == page

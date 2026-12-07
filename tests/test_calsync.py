"""Two-way calendar sync: CalDAV against a real Radicale server; Google/Microsoft against fakes."""

import dataclasses
import json
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from conftest import login_as


# ---------------------------------------------------------------- lab + a booking + a chat event


@pytest.fixture
def world(app, admin):
    ana = login_as(app, admin, "lia", "member")
    tec = login_as(app, admin, "tec", "member")
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    lab = admin.post("/api/labs", json={"name": "Lab", "code": "LMM", "location": "Bloco C"}).json()
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids["tec"], "role": "technician"})
    eq = tec.post("/api/equipment", json={"lab_id": lab["id"], "name": "SQUID", "approval_policy": "none"}).json()
    start = (datetime.now(UTC) + timedelta(days=2)).replace(hour=14, minute=0, second=0, microsecond=0)
    booking = ana.post("/api/bookings", json={"equipment_id": eq["id"], "start": start.isoformat(),
                                              "end": (start + timedelta(hours=3)).isoformat(), "purpose": "M(T)"}).json()
    assert booking["status"] == "approved"
    conv = ana.post("/api/chat/direct", json={"user_id": ids["tec"]}).json()
    ev_start = start + timedelta(days=1)
    ev = tec.post(f"/api/chat/conversations/{conv['id']}/messages", data={"kind": "event", "meta": json.dumps({
        "title": "Seminário do grupo", "start": ev_start.isoformat(), "end": (ev_start + timedelta(hours=1)).isoformat(),
        "location": "Auditório"})}).json()
    ana.post(f"/api/chat/messages/{ev['id']}/rsvp", json={"status": "yes"})
    return {"ana": ana, "tec": tec, "booking": booking, "event": ev, "start": start}


# ---------------------------------------------------------------- CalDAV / Radicale


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def radicale(tmp_path_factory):
    d = tmp_path_factory.mktemp("radicale")
    (d / "users").write_text("ana:segredo\n")
    port = _free_port()
    proc = subprocess.Popen([sys.executable, "-m", "radicale", "--server-hosts", f"127.0.0.1:{port}",
                             "--storage-filesystem-folder", str(d / "data"), "--auth-type", "htpasswd",
                             "--auth-htpasswd-filename", str(d / "users"), "--auth-htpasswd-encryption", "plain",
                             "--rights-type", "owner_only"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    import caldav

    client = caldav.DAVClient(url=f"http://127.0.0.1:{port}/ana/", username="ana", password="segredo", require_tls=False)
    cal = client.principal().make_calendar(name="Pessoal")
    yield {"url": f"http://127.0.0.1:{port}/ana/", "cal": cal}
    proc.terminate()
    proc.wait(10)


def uids(cal) -> dict[str, str]:
    from icalendar import Calendar

    out = {}
    for obj in cal.events():
        for comp in Calendar.from_ical(obj.data).walk("VEVENT"):
            out[str(comp["UID"])] = str(comp["SUMMARY"])
    return out


def test_caldav_two_way(app, world, radicale):
    app.state.settings = dataclasses.replace(app.state.settings, mail_allow_private_hosts=True)
    ana, start = world["ana"], world["start"]
    # an external commitment that should show up in Quanta and warn when booking
    aula = start.replace(hour=15)
    radicale["cal"].add_event(
        "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:test\nBEGIN:VEVENT\nUID:aula-1\n"
        f"DTSTART:{aula.strftime('%Y%m%dT%H%M%SZ')}\nDTEND:{(aula + timedelta(hours=2)).strftime('%Y%m%dT%H%M%SZ')}\n"
        "SUMMARY:Aula de Física II\nLOCATION:Sala 12\nEND:VEVENT\nEND:VCALENDAR\n")

    # wrong password → clear error; https required unless an admin allows private hosts
    bad = ana.post("/api/calsync/caldav/discover", json={"url": radicale["url"], "username": "ana", "password": "x"})
    assert bad.status_code == 502 and "login failed" in bad.json()["detail"]
    cals = ana.post("/api/calsync/caldav/discover", json={"url": radicale["url"], "username": "ana", "password": "segredo"}).json()
    assert [c["name"] for c in cals] == ["Pessoal"]
    link = ana.post("/api/calsync/caldav", json={"url": radicale["url"], "username": "ana", "password": "segredo",
                                                 "calendar_id": cals[0]["id"]}).json()
    assert link["calendar_name"] == "Pessoal" and link["push"] and link["pull"]

    out = ana.post(f"/api/calsync/links/{link['id']}/sync").json()
    assert out["stats"] == {"created": 2, "updated": 0, "deleted": 0, "pulled": 1}
    remote = uids(radicale["cal"])
    assert remote[f"quanta-booking-{world['booking']['id']}"] == "SQUID [LMM]"
    assert remote[f"quanta-event-{world['event']['id']}"] == "Seminário do grupo"

    # my agenda merges Quanta + external; busy warns about the class during the booking
    week = ana.get("/api/calsync/agenda", params={"start": (start - timedelta(days=1)).isoformat(),
                                                  "end": (start + timedelta(days=5)).isoformat()}).json()
    assert {(i["kind"], i["title"]) for i in week} == {("booking", "SQUID [LMM]"), ("event", "Seminário do grupo"),
                                                      ("external", "Aula de Física II")}
    busy = ana.get("/api/calsync/busy", params={"start": start.isoformat(), "end": (start + timedelta(hours=3)).isoformat()}).json()
    assert [b["title"] for b in busy] == ["Aula de Física II"]

    # nothing changed → nothing re-sent; RSVP "maybe" → updated; cancel booking → removed remotely
    assert ana.post(f"/api/calsync/links/{link['id']}/sync").json()["stats"]["updated"] == 0
    ana.post(f"/api/chat/messages/{world['event']['id']}/rsvp", json={"status": "maybe"})
    ana.post(f"/api/bookings/{world['booking']['id']}/cancel", json={})
    stats = ana.post(f"/api/calsync/links/{link['id']}/sync").json()["stats"]
    assert (stats["updated"], stats["deleted"]) == (1, 1)
    remote = uids(radicale["cal"])
    assert f"quanta-booking-{world['booking']['id']}" not in remote
    assert remote[f"quanta-event-{world['event']['id']}"] == "Seminário do grupo (talvez)"
    assert remote["aula-1"] == "Aula de Física II"  # never touches the person's own events

    # disconnecting removes what Quanta created, and only that
    assert ana.delete(f"/api/calsync/links/{link['id']}").status_code == 204
    assert set(uids(radicale["cal"])) == {"aula-1"}


def test_caldav_requires_https_by_default(world):
    r = world["ana"].post("/api/calsync/caldav/discover", json={"url": "http://cal.example.org/ana/", "username": "a", "password": "b"})
    assert r.status_code == 502


# ---------------------------------------------------------------- Google & Microsoft (fake APIs)


class FakeCloud(httpx.BaseTransport):
    """Minimal Google Calendar + Microsoft Graph + their token endpoints."""

    def __init__(self):
        self.events: dict[str, dict] = {}
        self.n = 0
        self.refreshes = 0
        self.access_valid = "tok-1"

    def _json(self, data, status=200):
        return httpx.Response(status, json=data)

    def handle_request(self, req: httpx.Request) -> httpx.Response:
        url, m = req.url, req.method
        if url.path.endswith("/token"):
            form = parse_qs(req.content.decode())
            if form["grant_type"] == ["authorization_code"]:
                assert form["code"] == ["the-code"] and form["client_secret"] == ["s3cret"]
                return self._json({"access_token": "tok-1", "refresh_token": "ref-1", "expires_in": 3600})
            self.refreshes += 1
            self.access_valid = f"tok-r{self.refreshes}"
            return self._json({"access_token": self.access_valid, "expires_in": 3600})
        if req.headers.get("authorization") != f"Bearer {self.access_valid}":
            return self._json({"error": "unauthorized"}, 401)
        if url.host == "www.googleapis.com":
            if url.path.endswith("/calendarList"):
                return self._json({"items": [{"id": "ana@gmail.com", "summary": "Ana", "primary": True}]})
            if m == "GET":
                items = [{"id": k, "status": "confirmed", **v} for k, v in self.events.items()]
                return self._json({"items": items})
        if url.host == "graph.microsoft.com":
            if url.path.endswith("/me/calendars"):
                return self._json({"value": [{"id": "cal-1", "name": "Calendário", "isDefaultCalendar": True}]})
            if m == "GET":
                return self._json({"value": [{"id": k, **v} for k, v in self.events.items()]})
        rid = url.path.rsplit("/", 1)[-1]
        if m == "POST":
            self.n += 1
            rid = f"ev{self.n}"
            self.events[rid] = json.loads(req.content)
            return self._json({"id": rid, **self.events[rid]})
        if m == "PATCH":
            if rid not in self.events:
                return self._json({"error": "gone"}, 404)
            self.events[rid].update(json.loads(req.content))
            return self._json({"id": rid, **self.events[rid]})
        if m == "DELETE":
            self.events.pop(rid, None)
            return httpx.Response(204)
        return self._json({"error": "unexpected"}, 400)


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_oauth_provider_sync(app, world, provider):
    fake = FakeCloud()
    app.state.federation_transport = fake
    ana = world["ana"]
    assert ana.get("/api/calsync/providers").json()[provider] is False
    assert ana.get(f"/api/calsync/oauth/{provider}/start").status_code == 404  # not configured
    app.state.settings = dataclasses.replace(app.state.settings, **{f"{provider}_client_id": "cid", f"{provider}_client_secret": "s3cret"})

    url = ana.get(f"/api/calsync/oauth/{provider}/start").json()["url"]
    q = parse_qs(urlsplit(url).query)
    assert q["client_id"] == ["cid"] and q["redirect_uri"][0].endswith(f"/api/calsync/oauth/{provider}/callback")
    state = q["state"][0]
    # someone else can't use my state
    other = world["tec"]
    assert other.get(f"/api/calsync/oauth/{provider}/callback", params={"code": "the-code", "state": state},
                     follow_redirects=False).status_code == 400
    r = ana.get(f"/api/calsync/oauth/{provider}/callback", params={"code": "the-code", "state": state}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/calendar?connected={provider}"
    link = ana.get("/api/calsync/links").json()[0]
    assert link["provider"] == provider and link["calendar_name"] in ("Ana", "Calendário")

    # an external event already there
    when = world["start"].replace(hour=16)
    if provider == "google":
        fake.events["ext"] = {"summary": "Banca de mestrado", "start": {"dateTime": when.isoformat()}, "end": {"dateTime": (when + timedelta(hours=2)).isoformat()}}
    else:
        fake.events["ext"] = {"subject": "Banca de mestrado", "start": {"dateTime": when.strftime("%Y-%m-%dT%H:%M:%S.0000000")},
                              "end": {"dateTime": (when + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S.0000000")}, "isAllDay": False}
    stats = ana.post(f"/api/calsync/links/{link['id']}/sync").json()["stats"]
    assert stats == {"created": 2, "updated": 0, "deleted": 0, "pulled": 1}
    titles = {e.get("summary") or e.get("subject") for e in fake.events.values()}
    assert {"SQUID [LMM]", "Seminário do grupo", "Banca de mestrado"} == titles

    # expired access token → refreshed transparently and saved
    from quanta.calsync.models import CalendarLink
    from quanta.core import crypto

    with app.state.sessionmaker() as db:
        row = db.get(CalendarLink, link["id"])
        tokens = json.loads(crypto.decrypt(app.state.settings, row.secret_enc))
        tokens["expires_at"] = 0
        row.secret_enc = crypto.encrypt(app.state.settings, json.dumps(tokens))
        db.commit()
    ana.post(f"/api/bookings/{world['booking']['id']}/cancel", json={})
    stats = ana.post(f"/api/calsync/links/{link['id']}/sync").json()["stats"]
    assert stats["deleted"] == 1 and fake.refreshes == 1
    with app.state.sessionmaker() as db:
        saved = json.loads(crypto.decrypt(app.state.settings, db.get(CalendarLink, link["id"]).secret_enc))
    assert saved["access_token"] == "tok-r1" and saved["refresh_token"] == "ref-1"

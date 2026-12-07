import io
from datetime import datetime, timedelta, timezone

import pytest
from conftest import login_as
from sqlalchemy import select

from quanta.core.models import Notification, User
from quanta.seminars.api import send_reminders


@pytest.fixture
def lab(app, admin):
    tec, joao, carla, outro = (login_as(app, admin, n, "member") for n in ("tec", "joao", "carla", "outro"))
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    lab = admin.post("/api/labs", json={"name": "Materiais Magnéticos", "code": "LMM"}).json()
    for u, role in [("tec", "technician"), ("joao", "member"), ("carla", "head")]:
        admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids[u], "role": role})
    return {"lab": lab, "tec": tec, "joao": joao, "carla": carla, "outro": outro, "ids": ids}


def kinds(app, username):
    with app.state.sessionmaker() as db:
        uid = db.scalar(select(User.id).where(User.username == username))
        return [n.kind for n in db.scalars(select(Notification).where(Notification.user_id == uid))]


def at(hours):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).replace(microsecond=0)


def body(lab, **kw):
    return {"lab_id": lab["lab"]["id"], "title": "Skyrmions em multicamadas", "speaker_id": lab["ids"]["joao"],
            "start": at(20).isoformat(), "end": at(21).isoformat(), "location": "Sala 210",
            "abstract": "Energia de DMI $D = \\int ...$", **kw}


def test_schedule_notify_remind_and_calendar(app, lab):
    joao, carla, outro = lab["joao"], lab["carla"], lab["outro"]
    assert outro.post("/api/seminars", json=body(lab)).status_code == 403
    assert joao.post("/api/seminars", json=body(lab, speaker_id=None)).status_code == 422  # who speaks?
    s = joao.post("/api/seminars", json=body(lab)).json()
    assert s["speaker_label"] == "joao" and s["attendees"] == 3 and s["attending"] == "yes"
    assert "seminar.new" in kinds(app, "carla") and "seminar.new" not in kinds(app, "joao")
    # outsiders don't see lab seminars; open ones are visible
    assert outro.get(f"/api/seminars/{s['id']}").status_code == 404
    # carla can't make it: no reminder and not in her calendar
    carla.post(f"/api/seminars/{s['id']}/rsvp", json={"status": "no"})
    with app.state.sessionmaker() as db:
        assert send_reminders(db, app.state.settings) == 1
        assert send_reminders(db, app.state.settings) == 0
    assert "seminar.reminder" in kinds(app, "tec") and "seminar.reminder" not in kinds(app, "carla")
    rng = {"start": at(-1).isoformat(), "end": at(48).isoformat()}
    assert [i["kind"] for i in lab["tec"].get("/api/calsync/agenda", params=rng).json()] == ["seminar"]
    assert carla.get("/api/calsync/agenda", params=rng).json() == []
    # iCal feed of the technician has it
    url = lab["tec"].get("/api/calendar-link").json()["url"]
    ics = lab["tec"].get("/api/calendar/" + url.rsplit("/", 1)[-1]).text
    assert f"UID:seminar-{s['id']}@" in ics and "Skyrmions em multicamadas [LMM]" in ics
    # moving it re-notifies; cancelling removes it from calendars
    moved = joao.put(f"/api/seminars/{s['id']}", json=body(lab, start=at(30).isoformat(), end=at(31).isoformat())).json()
    assert moved["start"].startswith(at(30).isoformat()[:13]) and "seminar.changed" in kinds(app, "tec")
    assert outro.post(f"/api/seminars/{s['id']}/cancel").status_code == 404
    assert joao.post(f"/api/seminars/{s['id']}/cancel").json()["status"] == "cancelled"
    assert "seminar.cancelled" in kinds(app, "tec")
    assert lab["tec"].get("/api/calsync/agenda", params={"start": at(-1).isoformat(), "end": at(60).isoformat()}).json() == []


def test_open_colloquium_slides_and_rotation(app, lab):
    joao, carla, outro, tec = lab["joao"], lab["carla"], lab["outro"], lab["tec"]
    col = carla.post("/api/seminars", json=body(lab, kind="colloquium", open=True, speaker_id=None, speaker_name="Profa. Ada Souza",
                                                speaker_affiliation="USP", title="Física de spin")).json()
    assert col["speaker_label"] == "Profa. Ada Souza (USP)"
    assert outro.get(f"/api/seminars/{col['id']}").json()["attending"] is None
    outro.post(f"/api/seminars/{col['id']}/rsvp", json={"status": "yes"})
    assert len(outro.get("/api/calsync/agenda", params={"start": at(-1).isoformat(), "end": at(48).isoformat()}).json()) == 1
    # slides
    assert outro.post(f"/api/seminars/{col['id']}/files", files={"file": ("s.pdf", io.BytesIO(b"%PDF x"), "application/pdf")}).status_code == 403
    f = carla.post(f"/api/seminars/{col['id']}/files", files={"file": ("slides.pdf", io.BytesIO(b"%PDF-1.4 slides"), "application/pdf")}).json()["files"][0]
    assert outro.get(f"/api/seminars/files/{f['id']}").content == b"%PDF-1.4 slides"
    # journal club rotation: who presented least recently goes first, never-presented first of all
    for who, days in [("joao", -30), ("tec", -10)]:
        joao.post("/api/seminars", json=body(lab, kind="journal_club", speaker_id=lab["ids"][who], title=f"JC {who}",
                                             start=at(24 * days).isoformat(), end=at(24 * days + 1).isoformat()))
    order = [r["user"]["name"] for r in tec.get("/api/seminars/rotation", params={"lab_id": lab["lab"]["id"]}).json()]
    assert order == ["carla", "joao", "tec"]
    assert outro.get("/api/seminars/rotation", params={"lab_id": lab["lab"]["id"]}).status_code == 404
    past = joao.get("/api/seminars", params={"past": True}).json()
    assert [p["title"] for p in past] == ["JC tec", "JC joao"]

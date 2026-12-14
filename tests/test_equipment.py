from datetime import UTC, datetime, timedelta

import pytest
from conftest import login_as
from sqlalchemy import select

from quanta.core.models import Notification, User


def iso(dt: datetime) -> str:
    return dt.isoformat()


def soon(hours: float = 2, length: float = 1) -> tuple[str, str]:
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=hours)
    return iso(start), iso(start + timedelta(hours=length))


@pytest.fixture
def lab(app, admin):
    """Lab with: head 'chefe', technician 'tecnico', member 'aluno'; plus 'externo' from elsewhere."""
    clients = {
        "chefe": login_as(app, admin, "chefe", "member"),
        "tecnico": login_as(app, admin, "tecnico", "member"),
        "aluno": login_as(app, admin, "aluno", "member"),
        "externo": login_as(app, admin, "externo", "member"),
    }
    users = {u["username"]: u for u in admin.get("/api/users").json()}
    r = admin.post("/api/labs", json={"name": "Lab de Materiais", "code": "lmm"})
    assert r.status_code == 201 and r.json()["code"] == "LMM"
    lab = r.json()
    for name, role in [("chefe", "head"), ("tecnico", "technician"), ("aluno", "member")]:
        r = admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": users[name]["id"], "role": role})
        assert r.status_code == 200
    return {"lab": r.json(), "users": users, **clients}


@pytest.fixture
def xrd(lab):
    r = lab["tecnico"].post("/api/equipment", json={
        "lab_id": lab["lab"]["id"], "name": "Difratômetro XRD", "category": "Difração",
        "responsible_id": lab["users"]["tecnico"]["id"], "max_booking_hours": 4,
    })
    assert r.status_code == 201, r.text
    return r.json()


def notifications_of(app, username):
    with app.state.sessionmaker() as db:
        uid = db.scalar(select(User.id).where(User.username == username))
        return [(n.kind, n.params) for n in db.scalars(select(Notification).where(Notification.user_id == uid))]


def test_lab_membership_rules(lab, admin):
    # only admins create labs; heads manage members
    assert lab["chefe"].post("/api/labs", json={"name": "X", "code": "X"}).status_code == 403
    uid = lab["users"]["externo"]["id"]
    assert lab["aluno"].put(f"/api/labs/{lab['lab']['id']}/members", json={"user_id": uid}).status_code == 403
    assert lab["chefe"].put(f"/api/labs/{lab['lab']['id']}/members", json={"user_id": uid}).status_code == 200
    # the last head can't leave unless an admin does it
    head = lab["users"]["chefe"]["id"]
    assert lab["chefe"].delete(f"/api/labs/{lab['lab']['id']}/members/{head}").status_code == 400
    me = lab["aluno"].get(f"/api/labs/{lab['lab']['id']}").json()
    assert me["my_role"] == "member" and me["members"][0]["role"] == "head"


def test_only_lab_staff_manage_equipment(lab, xrd):
    payload = {"lab_id": lab["lab"]["id"], "name": "Outro"}
    assert lab["aluno"].post("/api/equipment", json=payload).status_code == 403
    assert lab["externo"].put(f"/api/equipment/{xrd['id']}", json={**payload, "name": "hack"}).status_code == 403
    # responsible must be staff of the lab
    bad = {**payload, "responsible_id": lab["users"]["aluno"]["id"]}
    assert lab["chefe"].post("/api/equipment", json=bad).status_code == 400
    assert lab["aluno"].get(f"/api/equipment/{xrd['id']}").json()["can_manage"] is False


def test_booking_needs_technician_approval_and_head_is_informed(app, lab, xrd):
    start, end = soon()
    r = lab["externo"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": start, "end": end, "purpose": "XRD de filme"})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["status"] == "pending" and b["can_decide"] is False
    assert b["training_missing"] is False  # XRD here doesn't require training

    # technician is asked
    assert [k for k, _ in notifications_of(app, "tecnico")] == ["booking.requested"]
    assert lab["tecnico"].get("/api/bookings?to_approve=true").json()[0]["id"] == b["id"]
    assert lab["aluno"].get("/api/bookings?to_approve=true").json() == []
    # a plain member can't approve
    assert lab["aluno"].post(f"/api/bookings/{b['id']}/approve", json={}).status_code == 403

    r = lab["tecnico"].post(f"/api/bookings/{b['id']}/approve", json={"note": "ok"})
    assert r.json()["status"] == "approved" and r.json()["decided_by"]["username"] == "tecnico"
    assert [k for k, _ in notifications_of(app, "externo")] == ["booking.approved"]
    head_notes = notifications_of(app, "chefe")
    assert [k for k, _ in head_notes] == ["booking.head_info"]
    assert head_notes[0][1]["equipment"] == "Difratômetro XRD"
    # can't decide twice
    assert lab["tecnico"].post(f"/api/bookings/{b['id']}/reject", json={}).status_code == 409


def test_reject_and_overlap(app, lab, xrd):
    start, end = soon(3, 2)
    b = lab["aluno"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": start, "end": end}).json()
    # overlapping request is refused while the first is pending
    s2 = iso(datetime.fromisoformat(start) + timedelta(hours=1))
    e2 = iso(datetime.fromisoformat(end) + timedelta(hours=1))
    assert lab["externo"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s2, "end": e2}).status_code == 409
    # back-to-back is fine
    assert lab["externo"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": end, "end": e2}).status_code == 201
    r = lab["tecnico"].post(f"/api/bookings/{b['id']}/reject", json={"note": "manutenção"})
    assert r.json()["status"] == "rejected"
    assert notifications_of(app, "aluno")[0][1]["note"] == "manutenção"


def test_booking_rules(lab, xrd, admin):
    eid = xrd["id"]
    past = iso(datetime.now(UTC) - timedelta(hours=2))
    start, end = soon(2, 5)  # longer than max 4 h
    assert lab["aluno"].post("/api/bookings", json={"equipment_id": eid, "start": past, "end": start}).status_code == 422
    assert lab["aluno"].post("/api/bookings", json={"equipment_id": eid, "start": end, "end": start}).status_code == 422
    assert lab["aluno"].post("/api/bookings", json={"equipment_id": eid, "start": start, "end": end}).status_code == 422
    # staff can go over the limit (e.g. long overnight run) and are auto-approved
    r = lab["tecnico"].post("/api/bookings", json={"equipment_id": eid, "start": start, "end": end})
    assert r.status_code == 201 and r.json()["status"] == "approved"
    # naive datetimes are refused (time zone ambiguity)
    assert lab["aluno"].post("/api/bookings", json={"equipment_id": eid, "start": "2030-01-01T10:00", "end": "2030-01-01T11:00"}).status_code == 422
    # equipment under maintenance can't be booked
    lab["tecnico"].put(f"/api/equipment/{eid}", json={"lab_id": xrd["lab_id"], "name": xrd["name"], "status": "maintenance"})
    s, e = soon(10)
    assert lab["aluno"].post("/api/bookings", json={"equipment_id": eid, "start": s, "end": e}).status_code == 409


def test_auto_approval_and_training(app, lab):
    lab_id = lab["lab"]["id"]
    eq = lab["tecnico"].post("/api/equipment", json={
        "lab_id": lab_id, "name": "Multímetro", "approval_policy": "none", "requires_training": True,
    }).json()
    s, e = soon(1)
    # untrained → still needs approval even though policy is "none"
    r = lab["aluno"].post("/api/bookings", json={"equipment_id": eq["id"], "start": s, "end": e}).json()
    assert r["status"] == "pending" and r["user_trained"] is False and r["training_missing"] is True
    # train the student → next booking is confirmed at once, head informed
    aluno = lab["users"]["aluno"]["id"]
    out = lab["tecnico"].put(f"/api/equipment/{eq['id']}/training/{aluno}").json()
    assert [p["username"] for p in out["trained"]] == ["aluno"]
    assert "training.granted" in [k for k, _ in notifications_of(app, "aluno")]
    s, e = soon(5)
    r = lab["aluno"].post("/api/bookings", json={"equipment_id": eq["id"], "start": s, "end": e}).json()
    assert r["status"] == "approved"
    assert ("booking.head_info", ) == tuple(k for k, p in notifications_of(app, "chefe") if p.get("auto"))


def test_cancel_rules(app, lab, xrd):
    s, e = soon()
    b = lab["externo"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s, "end": e}).json()
    lab["tecnico"].post(f"/api/bookings/{b['id']}/approve", json={})
    assert lab["aluno"].post(f"/api/bookings/{b['id']}/cancel", json={}).status_code == 403
    # head can cancel anyone's booking in the lab; the booker is told
    r = lab["chefe"].post(f"/api/bookings/{b['id']}/cancel", json={"note": "visita técnica"})
    assert r.json()["status"] == "cancelled"
    assert "booking.cancelled" in [k for k, _ in notifications_of(app, "externo")]
    # the slot is free again
    assert lab["aluno"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s, "end": e}).status_code == 201


def test_checkin_checkout_tracks_machine_time(app, lab, xrd):
    from quanta.equipment.models import Booking

    start = datetime.now(UTC) + timedelta(minutes=10)
    end = start + timedelta(hours=2)
    b = lab["tecnico"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": iso(start), "end": iso(end)}).json()
    assert lab["aluno"].post(f"/api/bookings/{b['id']}/checkin").status_code == 403
    assert lab["tecnico"].post(f"/api/bookings/{b['id']}/checkout").status_code == 409
    assert lab["tecnico"].post(f"/api/bookings/{b['id']}/checkin").status_code == 200
    # pretend the session lasted 90 minutes
    with app.state.sessionmaker() as db:
        row = db.get(Booking, b["id"])
        row.checkin_at = datetime.now(UTC) - timedelta(minutes=90)
        db.commit()
    r = lab["tecnico"].post(f"/api/bookings/{b['id']}/checkout").json()
    assert abs(r["used_hours"] - 1.5) < 0.01
    assert abs(lab["aluno"].get(f"/api/equipment/{xrd['id']}").json()["usage_hours"] - 1.5) < 0.01
    usage = lab["aluno"].get(f"/api/equipment/{xrd['id']}/usage").json()
    assert usage[0]["user"]["username"] == "tecnico" and usage[0]["bookings"] == 1


def test_notifications_api(app, lab, xrd):
    s, e = soon()
    lab["aluno"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s, "end": e})
    t = lab["tecnico"]
    assert t.get("/api/notifications/unread-count").json() == {"count": 1}
    n = t.get("/api/notifications").json()[0]
    assert n["kind"] == "booking.requested" and n["link"].startswith("/bookings/")
    assert t.post("/api/notifications/read", json={"ids": [n["id"]]}).status_code == 204
    assert t.get("/api/notifications/unread-count").json() == {"count": 0}
    # other users can't see it
    assert lab["aluno"].get("/api/notifications").json() == []


def test_ical_feed(lab, xrd, anon):
    s, e = soon()
    lab["externo"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s, "end": e, "purpose": "medida; teste, ok"})
    url = lab["tecnico"].get("/api/calendar-link").json()["url"]
    path = url.split("://", 1)[1].split("/", 1)[1]
    r = anon.get("/" + path)  # no login: the secret URL is the credential
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    ics = r.text
    assert "BEGIN:VEVENT" in ics and "STATUS:TENTATIVE" in ics and "Difratômetro XRD [LMM]" in ics
    assert "medida\\; teste\\, ok" in ics
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
    # the student's own feed doesn't show other people's bookings
    aluno_url = lab["aluno"].get("/api/calendar-link").json()["url"].split("/api/")[1]
    assert "BEGIN:VEVENT" not in anon.get("/api/" + aluno_url).text
    # reset invalidates the old link
    lab["tecnico"].post("/api/calendar-link/reset")
    assert anon.get("/" + path).status_code == 404


def test_email_rendering_in_user_language(app, lab, xrd):
    from quanta.config import Settings
    from quanta.core.notify import render_email
    from quanta.equipment.models import Booking  # noqa: F401

    s, e = soon()
    lab["aluno"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s, "end": e, "purpose": "XRD"})
    settings = Settings(data_dir=app.state.settings.data_dir, database_url="", public_url="https://lab.example")
    with app.state.sessionmaker() as db:
        n = db.scalars(select(Notification)).first()
        user = db.get(User, n.user_id)
        subject, body = render_email(n, user, settings)
        user.locale = "en"
        subject_en, _ = render_email(n, user, settings)
    assert subject == "Quanta: Pedido de reserva: Difratômetro XRD"
    assert "https://lab.example/bookings/" in body and "XRD" in body
    assert subject_en == "Quanta: Booking request: Difratômetro XRD"


def test_emails_are_sent_after_the_request(app, lab, xrd, monkeypatch):
    import dataclasses

    from quanta.core import notify as notify_mod

    sent = []
    monkeypatch.setattr(notify_mod, "send_email", lambda settings, to, subject, body: sent.append((to, subject)))
    app.state.settings = dataclasses.replace(app.state.settings, smtp_host="smtp.example", smtp_from="lab@example")
    admin_users = {u["username"]: u for u in lab["chefe"].get("/api/users").json()}
    # only users with an address get mail
    lab["tecnico"].patch("/api/auth/me", json={"email": "tec@example.org"})
    s, e = soon()
    r = lab["aluno"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s, "end": e})
    assert r.status_code == 201
    assert sent == [("tec@example.org", "Quanta: Pedido de reserva: Difratômetro XRD")]
    with app.state.sessionmaker() as db:
        assert all(n.emailed_at for n in db.scalars(select(Notification)))
    assert admin_users  # sanity

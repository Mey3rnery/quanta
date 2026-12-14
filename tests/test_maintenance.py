from datetime import UTC, datetime, timedelta

import pytest
from conftest import login_as
from sqlalchemy import select

from quanta.core.models import Notification, User
from quanta.maintenance import service
from quanta.maintenance.models import MaintenancePlan, SensorChannel


@pytest.fixture
def lab(app, admin):
    c = {
        "chefe": login_as(app, admin, "chefe", "member"),
        "tecnico": login_as(app, admin, "tecnico", "member"),
        "aluno": login_as(app, admin, "aluno", "member"),
    }
    users = {u["username"]: u for u in admin.get("/api/users").json()}
    lab = admin.post("/api/labs", json={"name": "Lab", "code": "LMM"}).json()
    for name, role in [("chefe", "head"), ("tecnico", "technician"), ("aluno", "member")]:
        admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": users[name]["id"], "role": role})
    eq = c["tecnico"].post("/api/equipment", json={
        "lab_id": lab["id"], "name": "Evaporadora", "responsible_id": users["tecnico"]["id"]}).json()
    return {"lab": lab, "users": users, "eq": eq, **c}


def kinds(app, username):
    with app.state.sessionmaker() as db:
        uid = db.scalar(select(User.id).where(User.username == username))
        return [n.kind for n in db.scalars(select(Notification).where(Notification.user_id == uid))]


def test_plan_by_days_reminds_once_per_state(app, lab):
    t = lab["tecnico"]
    r = t.post(f"/api/equipment/{lab['eq']['id']}/plans", json={
        "title": "Trocar óleo da bomba mecânica", "interval_days": 180, "warn_days": 14,
        "checklist": ["Desligar a bomba", "Drenar óleo", "  ", "Completar com óleo novo"]})
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["state"] == "ok" and plan["checklist"] == ["Desligar a bomba", "Drenar óleo", "Completar com óleo novo"]
    assert 179 < plan["days_left"] <= 180

    now = datetime.now(UTC)
    with app.state.sessionmaker() as db:
        assert service.check_plans(db, now) == 0
        assert service.check_plans(db, now + timedelta(days=170)) == 1  # due soon
        assert service.check_plans(db, now + timedelta(days=171)) == 0  # not repeated
        assert service.check_plans(db, now + timedelta(days=181)) == 1  # overdue
    assert kinds(app, "tecnico") == ["maintenance.due_soon", "maintenance.overdue"]

    # doing the job resets the clock and the reminders
    rec = t.post(f"/api/maintenance/plans/{plan['id']}/complete", json={
        "checklist": [{"item": "Drenar óleo", "done": True}], "notes": "Óleo Edwards 19", "cost": 350}).json()
    assert rec["kind"] == "preventive" and rec["cost"] == 350 and rec["plan_id"] == plan["id"]
    out = t.get(f"/api/equipment/{lab['eq']['id']}/maintenance").json()
    assert out["plans"][0]["state"] == "ok" and out["records"][0]["notes"] == "Óleo Edwards 19"


def test_plan_by_machine_hours(app, lab):
    t = lab["tecnico"]
    plan = t.post(f"/api/equipment/{lab['eq']['id']}/plans", json={
        "title": "Trocar filamento", "interval_hours": 100}).json()
    assert plan["hours_left"] == 100 and plan["days_left"] is None
    from quanta.equipment.models import Equipment

    with app.state.sessionmaker() as db:
        db.get(Equipment, lab["eq"]["id"]).usage_hours += 95  # 95 h of use
        db.commit()
    p = t.get(f"/api/equipment/{lab['eq']['id']}/maintenance").json()["plans"][0]
    assert p["state"] == "due_soon" and p["hours_left"] == 5
    with app.state.sessionmaker() as db:
        db.get(Equipment, lab["eq"]["id"]).usage_hours += 10
        db.commit()
    assert t.get(f"/api/equipment/{lab['eq']['id']}/maintenance").json()["plans"][0]["state"] == "overdue"
    t.post(f"/api/maintenance/plans/{plan['id']}/complete", json={})
    p = t.get(f"/api/equipment/{lab['eq']['id']}/maintenance").json()["plans"][0]
    assert p["state"] == "ok" and p["hours_left"] == 100  # counted from the usage at completion


def test_plan_validation_and_permissions(lab):
    eid = lab["eq"]["id"]
    assert lab["tecnico"].post(f"/api/equipment/{eid}/plans", json={"title": "x"}).status_code == 422  # no interval
    assert lab["aluno"].post(f"/api/equipment/{eid}/plans", json={"title": "x", "interval_days": 30}).status_code == 403
    bad = {"title": "x", "interval_days": 30, "assigned_to_id": lab["users"]["aluno"]["id"]}
    assert lab["tecnico"].post(f"/api/equipment/{eid}/plans", json=bad).status_code == 400
    # calibration with certificate
    cal = lab["tecnico"].post(f"/api/equipment/{eid}/plans", json={"kind": "calibration", "title": "Calibração do termopar", "interval_days": 365}).json()
    rec = lab["tecnico"].post(f"/api/maintenance/plans/{cal['id']}/complete", json={
        "certificate": "RBC-2026-1234", "provider": "Metrologia Ltda", "valid_until": "2027-12-07T00:00:00Z"}).json()
    assert rec["kind"] == "calibration" and rec["certificate"] == "RBC-2026-1234"


def test_ticket_lifecycle_takes_equipment_offline_and_back(app, lab):
    eid = lab["eq"]["id"]
    # a student with a booking will be warned when the equipment goes offline
    start = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    end = (datetime.now(UTC) + timedelta(days=1, hours=2)).isoformat()
    assert lab["tecnico"].put(f"/api/equipment/{eid}/training/{lab['users']['aluno']['id']}").status_code == 200
    assert lab["aluno"].post("/api/bookings", json={"equipment_id": eid, "start": start, "end": end}).status_code == 201

    # students can report but not take the equipment offline
    assert lab["aluno"].post(f"/api/equipment/{eid}/tickets", json={"title": "x", "take_offline": True}).status_code == 403
    r = lab["aluno"].post(f"/api/equipment/{eid}/tickets", json={"title": "Vácuo não passa de 1e-4 mbar", "severity": "high"})
    assert r.status_code == 201
    student_ticket = r.json()
    assert "ticket.opened" in kinds(app, "tecnico")

    # technician opens a critical one and takes it offline
    t = lab["tecnico"].post(f"/api/equipment/{eid}/tickets", json={
        "title": "Vazamento na câmara", "severity": "critical", "take_offline": True}).json()
    eq = lab["aluno"].get(f"/api/equipment/{eid}").json()
    assert eq["status"] == "out_of_service" and eq["status_note"] == "Vazamento na câmara"
    assert "equipment.unavailable" in kinds(app, "aluno")

    # student comments; can't change status
    assert lab["aluno"].post(f"/api/maintenance/tickets/{student_ticket['id']}/comments", json={"status": "closed"}).status_code == 403
    assert lab["aluno"].post(f"/api/maintenance/tickets/{student_ticket['id']}/comments", json={"body": "Piorou hoje"}).status_code == 200
    assert "ticket.comment" in kinds(app, "tecnico")

    # progress, then resolve with cost → history record and back online
    tec = lab["tecnico"]
    tec.post(f"/api/maintenance/tickets/{t['id']}/comments", json={"status": "waiting_parts", "body": "Pedido o-ring Viton"})
    r = tec.post(f"/api/maintenance/tickets/{t['id']}/comments", json={"status": "resolved", "body": "O-ring trocado", "cost": 120})
    done = r.json()
    assert done["status"] == "resolved" and done["resolution"] == "O-ring trocado"
    assert [c["status_change"] for c in done["comments"]] == ["open→waiting_parts", "waiting_parts→resolved"]
    assert lab["aluno"].get(f"/api/equipment/{eid}").json()["status"] == "available"
    rec = tec.get(f"/api/equipment/{eid}/maintenance").json()["records"][0]
    assert rec["kind"] == "corrective" and rec["cost"] == 120 and rec["downtime_hours"] is not None


def test_overview(lab):
    t = lab["tecnico"]
    eid = lab["eq"]["id"]
    t.post(f"/api/equipment/{eid}/plans", json={"title": "Limpeza", "interval_days": 7, "warn_days": 14})
    t.post(f"/api/equipment/{eid}/tickets", json={"title": "Ruído na bomba", "severity": "low"})
    t.post(f"/api/equipment/{eid}/tickets", json={"title": "Queimou fusível", "severity": "critical"})
    ov = lab["aluno"].get("/api/maintenance/overview").json()
    assert ov["counts"] == {"overdue": 0, "due_soon": 1, "open_tickets": 2, "sensor_alerts": 0}
    assert [x["title"] for x in ov["tickets"]] == ["Queimou fusível", "Ruído na bomba"]  # by severity


def test_sensor_ingest_alarm_ticket_and_recovery(app, lab, anon):
    t = lab["tecnico"]
    eid = lab["eq"]["id"]
    s = t.post(f"/api/equipment/{eid}/sensors", json={
        "name": "Pressão da câmara", "unit": "mbar", "warn_high": 1e-5, "alarm_high": 1e-4, "log_scale": True}).json()
    token = s["token"]
    assert token.startswith("qs_") and s["state"] == "nodata"
    assert lab["aluno"].post(f"/api/equipment/{eid}/sensors", json={"name": "x"}).status_code == 403

    h = {"Authorization": f"Bearer {token}"}
    assert anon.post("/api/sensors/ingest", json={"value": 1}).status_code == 401
    assert anon.post("/api/sensors/ingest", json={"value": 1}, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert anon.post("/api/sensors/ingest", json={"value": 2e-6}, headers=h).json()["state"] == "ok"
    assert anon.post("/api/sensors/ingest", json={"value": 3e-5}, headers=h).json()["state"] == "warn"
    assert anon.post("/api/sensors/ingest", json={"value": 5e-4}, headers=h).json()["state"] == "alarm"
    assert anon.post("/api/sensors/ingest", json={"value": 6e-4}, headers=h).json()["state"] == "alarm"
    assert kinds(app, "tecnico").count("sensor.alarm") == 1  # once per transition
    tickets = t.get("/api/maintenance/tickets").json()
    assert len(tickets) == 1 and tickets[0]["from_sensor"] and tickets[0]["severity"] == "high"
    assert anon.post("/api/sensors/ingest", json={"value": 1e-6}, headers=h).json()["state"] == "ok"
    assert "sensor.recovered" in kinds(app, "tecnico")
    # a second alarm while the ticket is open doesn't open another
    anon.post("/api/sensors/ingest", json={"value": 1e-3}, headers=h)
    assert len(t.get("/api/maintenance/tickets").json()) == 1

    data = lab["aluno"].get(f"/api/maintenance/sensors/{s['id']}/readings").json()
    assert len(data["readings"]) == 6 and data["sensor"]["token"] is None
    # token reset invalidates the old one
    t.post(f"/api/maintenance/sensors/{s['id']}/token")
    assert anon.post("/api/sensors/ingest", json={"value": 1}, headers=h).status_code == 401


def test_sensor_batch_and_validation(lab, anon):
    eid = lab["eq"]["id"]
    s = lab["tecnico"].post(f"/api/equipment/{eid}/sensors", json={"name": "Temperatura", "unit": "K"}).json()
    h = {"Authorization": f"Bearer {s['token']}"}
    now = datetime.now(UTC)
    batch = [{"value": 300 - i, "at": (now - timedelta(minutes=10 - i)).isoformat()} for i in range(10)]
    assert anon.post("/api/sensors/ingest", json={"readings": batch}, headers=h).json()["accepted"] == 10
    assert anon.post("/api/sensors/ingest", json={}, headers=h).status_code == 422
    future = (now + timedelta(hours=1)).isoformat()
    assert anon.post("/api/sensors/ingest", json={"value": 1, "at": future}, headers=h).status_code == 422
    assert anon.post("/api/sensors/ingest", json={"value": 1, "at": "2026-01-01T00:00:00"}, headers=h).status_code == 422


def test_trend_predicts_when_limit_is_reached():
    """Liquid helium level falling 2 %/day from 60 %; alarm below 20 % → ~20 days ahead."""
    from types import SimpleNamespace

    ch = SimpleNamespace(log_scale=False, alarm_low=20.0, alarm_high=None)
    now = datetime(2026, 12, 7, tzinfo=UTC)
    readings = [SimpleNamespace(at=now - timedelta(days=d), value=60 + 2 * d) for d in range(10, -1, -1)]
    tr = service.trend(ch, readings, now=now)
    assert abs(tr.slope_per_day + 2) < 1e-9 and tr.limit == 20.0
    assert abs((tr.eta - now).total_seconds() / 86400 - 20) < 1e-6

    # vacuum pressure rising one decade every 10 days from 1e-7 → alarm at 1e-4: ~30 days
    vac = SimpleNamespace(log_scale=True, alarm_low=None, alarm_high=1e-4)
    readings = [SimpleNamespace(at=now - timedelta(days=d), value=1e-7 * 10 ** (-d / 10)) for d in range(10, -1, -1)]
    tr = service.trend(vac, readings, now=now)
    assert abs((tr.eta - now).total_seconds() / 86400 - 30) < 1e-6

    # stable or improving → no prediction; too few points → no prediction
    flat = [SimpleNamespace(at=now - timedelta(days=d), value=50.0) for d in range(6)]
    assert service.trend(ch, flat, now=now).eta is None
    assert service.trend(ch, readings[:2], now=now).slope_per_day is None  # 3 points minimum (hand-typed daily readings)


def test_migrations_cover_maintenance_models(app):
    with app.state.sessionmaker() as db:
        assert db.scalars(select(MaintenancePlan)).all() == []
        assert db.scalars(select(SensorChannel)).all() == []

from datetime import date, datetime, timedelta, timezone

import pytest
from conftest import login_as
from sqlalchemy import select

from quanta.core.models import Notification, User
from quanta.gases.api import check_gases
from quanta.maintenance.service import check_late_readings


@pytest.fixture
def lab(app, admin):
    tec, aluno, outro = (login_as(app, admin, n, "member") for n in ("tec", "aluno", "outro"))
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    lab = admin.post("/api/labs", json={"name": "Baixas Temperaturas", "code": "LBT"}).json()
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids["tec"], "role": "technician"})
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids["aluno"], "role": "member"})
    return {"lab": lab, "tec": tec, "aluno": aluno, "outro": outro, "admin": admin}


def kinds(app, username):
    with app.state.sessionmaker() as db:
        uid = db.scalar(select(User.id).where(User.username == username))
        return [n.kind for n in db.scalars(select(Notification).where(Notification.user_id == uid))]


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()


def test_dewar_manual_and_automatic_level(app, lab):
    tec, aluno = lab["tec"], lab["aluno"]
    lid = lab["lab"]["id"]
    d = tec.post("/api/gases/containers", json={"lab_id": lid, "kind": "dewar", "gas": "LHe", "capacity": 250,
                                                "capacity_unit": "L", "hazards": ["GHS04"]}).json()
    assert d["code"] == "LBT-G001" and d["status"] == "in_use"
    assert aluno.post("/api/gases/containers", json={"lab_id": lid, "gas": "N2"}).status_code == 403
    # the technician defines the quantity, axis and limits, and a daily manual routine
    ch = tec.post(f"/api/gases/containers/{d['id']}/sensors", json={
        "name": "Nível", "unit": "%", "axis_label": "Nível de He líquido", "y_min": 0, "y_max": 100,
        "warn_low": 30, "alarm_low": 15, "read_every_hours": 24}).json()
    assert ch["token"].startswith("qs_") and ch["container_id"] == d["id"] and ch["equipment_id"] is None
    # a student reads the gauge and types it (pasting a few old logbook lines too)
    r = aluno.post(f"/api/maintenance/sensors/{ch['id']}/readings", json={"readings": [
        {"value": 80, "at": ago(days=3)}, {"value": 64, "at": ago(days=2)}, {"value": 49, "at": ago(days=1)}]})
    assert r.status_code == 200 and r.json()["last_value"] == 49 and r.json()["state"] == "ok"
    # ...and later a level meter sends readings automatically to the same channel
    auto = tec.post("/api/sensors/ingest", json={"value": 28}, headers={"Authorization": f"Bearer {ch['token']}"})
    assert auto.json()["state"] == "warn"
    assert "sensor.warn" in kinds(app, "tec")
    data = tec.get(f"/api/maintenance/sensors/{ch['id']}/readings", params={"days": 7}).json()
    assert [(x["source"], x["user"]) for x in data["readings"]] == [("manual", "aluno")] * 3 + [("auto", None)]
    # a typo can be removed by whoever typed it; the current value goes back
    bad = aluno.post(f"/api/maintenance/sensors/{ch['id']}/readings", json={"value": 2, "note": "errei"}).json()
    assert bad["state"] == "alarm"
    rid = tec.get(f"/api/maintenance/sensors/{ch['id']}/readings").json()["readings"][-1]["id"]
    assert lab["outro"].delete(f"/api/maintenance/readings/{rid}").status_code == 403
    assert aluno.delete(f"/api/maintenance/readings/{rid}").status_code == 204
    cont = tec.get(f"/api/gases/containers/{d['id']}").json()
    assert cont["channels"][0]["last_value"] == 28 and cont["alerts"] == ["level_warn"]
    # the trend of the level predicts when it reaches the alarm limit
    assert cont["channels"][0]["slope_per_day"] < 0 and cont["channels"][0]["eta"] is not None
    # members outside the lab can't type readings
    assert lab["outro"].post(f"/api/maintenance/sensors/{ch['id']}/readings", json={"value": 50}).status_code == 403


def test_late_manual_reading_reminder(app, lab):
    tec = lab["tec"]
    c = tec.post("/api/gases/containers", json={"lab_id": lab["lab"]["id"], "gas": "N2", "purity": "5.0"}).json()
    ch = tec.post(f"/api/gases/containers/{c['id']}/sensors", json={"name": "Pressão", "unit": "bar", "read_every_hours": 12}).json()
    tec.post(f"/api/maintenance/sensors/{ch['id']}/readings", json={"value": 180, "at": ago(hours=13)})
    with app.state.sessionmaker() as db:
        assert check_late_readings(db) == 1
        db.commit()
        assert check_late_readings(db) == 0  # once
    assert kinds(app, "tec").count("sensor.late") == 1
    assert tec.get(f"/api/gases/containers/{c['id']}").json()["alerts"] == ["reading_late"]
    assert tec.get("/api/maintenance/overview").json()["counts"]["sensor_alerts"] == 1  # listed while late
    tec.post(f"/api/maintenance/sensors/{ch['id']}/readings", json={"value": 175})
    assert tec.get(f"/api/gases/containers/{c['id']}").json()["alerts"] == []
    assert tec.get("/api/maintenance/overview").json()["counts"]["sensor_alerts"] == 0


def test_cylinder_events_and_date_alerts(app, lab):
    tec, aluno = lab["tec"], lab["aluno"]
    lid = lab["lab"]["id"]
    c = tec.post("/api/gases/containers", json={
        "lab_id": lid, "gas": "Ar/H2 5%", "rented": True, "return_by": str(date.today() + timedelta(days=3)),
        "test_due": str(date.today() - timedelta(days=1)), "hazards": ["GHS02", "GHS04"], "status": "full"}).json()
    assert set(c["alerts"]) == {"return_soon", "test_overdue"}
    with app.state.sessionmaker() as db:
        assert check_gases(db) == 1
        assert check_gases(db) == 0
    assert sorted(k for k in kinds(app, "tec") if k.startswith("gas.")) == ["gas.return_soon", "gas.test_overdue"]
    c = aluno.post(f"/api/gases/containers/{c['id']}/events", json={"kind": "connected", "note": "forno tubular"}).json()
    assert c["status"] == "in_use"
    c = tec.post(f"/api/gases/containers/{c['id']}/events", json={"kind": "returned", "cost": 0}).json()
    assert c["status"] == "returned" and c["alerts"] == []
    assert [e["kind"] for e in c["events"]] == ["returned", "connected", "delivered"]
    assert tec.get("/api/gases/containers").json() == []
    assert len(tec.get("/api/gases/containers", params={"include_returned": True}).json()) == 1


def test_liquid_nitrogen_requests(app, lab):
    tec, aluno, outro = lab["tec"], lab["aluno"], lab["outro"]
    lid = lab["lab"]["id"]
    tank = tec.post("/api/gases/containers", json={"lab_id": lid, "kind": "tank", "gas": "LN2", "capacity": 180}).json()
    when = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert outro.post("/api/gases/requests", json={"lab_id": lid, "amount": 5}).status_code == 403
    r = aluno.post("/api/gases/requests", json={"lab_id": lid, "gas": "LN2", "amount": 10, "needed_by": when,
                                               "purpose": "resfriar o criostato do SQUID"}).json()
    assert r["status"] == "requested" and "cryo.requested" in kinds(app, "tec")
    assert tec.get("/api/gases/summary").json()["open_requests"] == 1
    assert aluno.post(f"/api/gases/requests/{r['id']}/deliver", json={}).status_code == 403
    d = tec.post(f"/api/gases/requests/{r['id']}/deliver", json={"delivered_amount": 12, "source_id": tank["id"]}).json()
    assert d["status"] == "delivered" and d["delivered_amount"] == 12 and d["source"]["code"] == tank["code"]
    assert "cryo.delivered" in kinds(app, "aluno")
    ev = tec.get(f"/api/gases/containers/{tank['id']}").json()["events"][0]
    assert ev["amount"] == -12 and "resfriar" in ev["note"]
    assert tec.post(f"/api/gases/requests/{r['id']}/cancel").status_code == 409
    r2 = aluno.post("/api/gases/requests", json={"lab_id": lid, "amount": 2}).json()
    assert aluno.post(f"/api/gases/requests/{r2['id']}/cancel").json()["status"] == "cancelled"


def test_gas_order_keeps_company_and_order_number(app, lab):
    tec = lab["tec"]
    c = tec.post("/api/gases/containers", json={"lab_id": lab["lab"]["id"], "gas": "He", "supplier": "White Martins",
                                                 "status": "empty"}).json()
    c = tec.post(f"/api/gases/containers/{c['id']}/events", json={"kind": "ordered", "order_number": "PO-4471"}).json()
    assert c["status"] == "ordered"
    assert c["open_order"]["supplier"] == "White Martins" and c["open_order"]["order_number"] == "PO-4471"
    c = tec.post(f"/api/gases/containers/{c['id']}/events",
                 json={"kind": "delivered", "supplier": "White Martins", "order_number": "PO-4471", "cost": 850}).json()
    assert "open_order" not in c
    assert [(e["kind"], e["supplier"], e["order_number"]) for e in c["events"][:2]] == [
        ("delivered", "White Martins", "PO-4471"), ("ordered", "White Martins", "PO-4471")]

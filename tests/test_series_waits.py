from datetime import datetime, timedelta

from test_equipment import iso, lab, notifications_of, soon, xrd  # noqa: F401


def slot(days, hours=0):
    s, e = soon(26 + 24 * days + hours)
    return s, e


def test_a_series_is_one_request_and_one_decision(app, lab, xrd):
    s, e = slot(0)
    until = iso(datetime.fromisoformat(s) + timedelta(days=21))
    body = {"equipment_id": xrd["id"], "start": s, "end": e, "every": "week", "until": until, "purpose": "rotina"}
    # somebody already has the second week
    s2, e2 = slot(7)
    assert lab["externo"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s2, "end": e2}).status_code == 201
    r = lab["aluno"].post("/api/bookings/series", json=body).json()
    assert r["created"] == 0 and r["free"] == 3 and len(r["taken"]) == 1
    r = lab["aluno"].post("/api/bookings/series", json={**body, "skip_taken": True}).json()
    assert r["created"] == 3 and r["status"] == "pending"
    asked = [p for k, p in notifications_of(app, "tecnico") if k == "booking.requested" and "rotina" in p["purpose"]]
    assert len(asked) == 1 and "3" in asked[0]["purpose"]
    mine = [b for b in lab["aluno"].get("/api/bookings", params={"start": s, "end": until.replace("+00:00", "Z"), "mine": True}).json() if b["purpose"] == "rotina"]
    assert mine, "the series is in the list"
    first = min(mine, key=lambda b: b["start"])["id"]
    assert lab["aluno"].get(f"/api/bookings/{first}").json()["series_left"] == 2
    assert lab["tecnico"].post(f"/api/bookings/{first}/approve", json={"series": True}).status_code == 200
    assert all(lab["aluno"].get(f"/api/bookings/{b['id']}").json()["status"] == "approved" for b in mine)
    assert lab["aluno"].post(f"/api/bookings/{first}/cancel", json={"series": True}).status_code == 200
    assert all(lab["aluno"].get(f"/api/bookings/{b['id']}").json()["status"] == "cancelled" for b in mine)
    bad = {**body, "until": iso(datetime.fromisoformat(s) + timedelta(days=500))}
    assert lab["aluno"].post("/api/bookings/series", json=bad).status_code == 422


def test_who_waits_is_told_when_it_is_free(app, lab, xrd):
    s, e = slot(1)
    b = lab["externo"].post("/api/bookings", json={"equipment_id": xrd["id"], "start": s, "end": e}).json()
    w = {"equipment_id": xrd["id"], "start": s, "end": e}
    assert lab["aluno"].post("/api/booking-waits", json=w).status_code == 201
    assert lab["aluno"].post("/api/booking-waits", json=w).status_code == 201  # the same one
    assert len(lab["aluno"].get("/api/booking-waits").json()) == 1
    assert not [k for k, _ in notifications_of(app, "aluno") if k == "booking.freed"]
    assert lab["externo"].post(f"/api/bookings/{b['id']}/cancel", json={}).status_code == 200
    assert len([k for k, _ in notifications_of(app, "aluno") if k == "booking.freed"]) == 1
    assert lab["aluno"].get("/api/booking-waits").json() == []
    assert lab["aluno"].post("/api/booking-waits", json=w).status_code == 409  # free: just book

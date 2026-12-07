"""Two Quanta servers (a.test and b.test) paired and booking each other's equipment.

They talk over an in-process "network" (an httpx transport that routes by host name), so the
real signing, handshake and outbox code paths run.
"""

import dataclasses
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from quanta.app import create_app
from quanta.config import load_settings
from quanta.federation import signing
from quanta.federation.models import OutboxMessage, Peer
from quanta.federation.service import deliver_outbox

PW = "correct horse battery"


class Network(httpx.BaseTransport):
    def __init__(self):
        self.hosts: dict[str, TestClient] = {}
        self.down: set[str] = set()

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host in self.down or host not in self.hosts:
            raise httpx.ConnectError(f"{host} unreachable", request=request)
        return self.hosts[host]._transport.handle_request(request)


@pytest.fixture
def net():
    return Network()


def make_server(tmp_path, net, host, name):
    settings = dataclasses.replace(load_settings(tmp_path / host), public_url=f"http://{host}")
    app = create_app(settings)
    app.state.federation_transport = net
    net.hosts[host] = TestClient(app, base_url=f"http://{host}")
    admin = TestClient(app, base_url=f"http://{host}")
    assert admin.post("/api/auth/setup", json={"username": "admin", "password": PW}).status_code == 201
    admin.put("/api/federation/instance", json={"name": name})
    return app, admin


def user(app, admin, host, username, full_name, role="member"):
    admin.post("/api/users", json={"username": username, "password": PW, "full_name": full_name, "role": role})
    c = TestClient(app, base_url=f"http://{host}")
    assert c.post("/api/auth/login", json={"username": username, "password": PW}).status_code == 200
    return c


def ids(admin):
    return {u["username"]: u["id"] for u in admin.get("/api/users").json()}


def at(hours, length=2):
    s = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=hours)
    return s.isoformat(), (s + timedelta(hours=length)).isoformat()


@pytest.fixture
def pair(tmp_path, net):
    """Server A (UFX, owns an XRD) paired with server B (UFY, has a researcher, Ana)."""
    app_a, admin_a = make_server(tmp_path, net, "a.test", "Física UFX")
    app_b, admin_b = make_server(tmp_path, net, "b.test", "Física UFY")
    tech = user(app_a, admin_a, "a.test", "marcos", "Marcos Lima")
    head = user(app_a, admin_a, "a.test", "carla", "Carla Mendes")
    ana = user(app_b, admin_b, "b.test", "ana", "Ana Ribeiro")
    u = ids(admin_a)
    lab = admin_a.post("/api/labs", json={"name": "Materiais", "code": "LMM"}).json()
    admin_a.put(f"/api/labs/{lab['id']}/members", json={"user_id": u["marcos"], "role": "technician"})
    admin_a.put(f"/api/labs/{lab['id']}/members", json={"user_id": u["carla"], "role": "head"})
    xrd = tech.post("/api/equipment", json={"lab_id": lab["id"], "name": "XRD", "shared_with_partners": True,
                                            "max_booking_hours": 4, "approval_policy": "none"}).json()
    secret_eq = tech.post("/api/equipment", json={"lab_id": lab["id"], "name": "Protótipo interno"}).json()

    code = admin_a.post("/api/federation/invites", json={"note": "UFY"}).json()["code"]
    assert code.startswith("quanta-invite:")
    r = admin_b.post("/api/federation/connect", json={"code": code})
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "Física UFX"
    peer_on_b = r.json()["id"]
    return dict(app_a=app_a, app_b=app_b, admin_a=admin_a, admin_b=admin_b, tech=tech, head=head, ana=ana,
                xrd=xrd, secret_eq=secret_eq, peer=peer_on_b, code=code, net=net)


def kinds(client):
    return [n["kind"] for n in client.get("/api/notifications").json()]


def test_pairing_creates_peers_on_both_sides(pair):
    a_peers = pair["admin_a"].get("/api/peers").json()
    b_peers = pair["admin_b"].get("/api/peers").json()
    assert [p["name"] for p in a_peers] == ["Física UFY"] and a_peers[0]["url"] == "http://b.test"
    assert [p["name"] for p in b_peers] == ["Física UFX"]
    # secrets never leave the server through the API
    assert "secret" not in a_peers[0]
    # invite codes are single-use
    r = pair["admin_b"].post("/api/federation/connect", json={"code": pair["code"]})
    assert r.status_code == 502 and "invalid" in r.json()["detail"]


def test_only_shared_equipment_is_visible(pair):
    eqs = pair["ana"].get(f"/api/peers/{pair['peer']}/equipment").json()
    assert [e["name"] for e in eqs] == ["XRD"]
    assert eqs[0]["peer_name"] == "Física UFX" and eqs[0]["lab_code"] == "LMM"
    r = pair["ana"].get(f"/api/peers/{pair['peer']}/equipment/{pair['secret_eq']['id']}")
    assert r.status_code == 404


def test_partner_booking_full_cycle(pair):
    ana, tech, head = pair["ana"], pair["tech"], pair["head"]
    s, e = at(3)
    r = ana.post(f"/api/peers/{pair['peer']}/bookings",
                 json={"equipment_id": pair["xrd"]["id"], "start": s, "end": e, "purpose": "perovskita"})
    assert r.status_code == 201, r.text
    rb = r.json()
    assert ana.get("/api/bookings-summary").json()["my_upcoming"] == 1
    # partner requests always need approval, even with policy "none"
    assert rb["status"] == "pending" and rb["equipment_name"] == "XRD" and rb["peer_name"] == "Física UFX"

    # the technician on A sees who asked, from where
    todo = tech.get("/api/bookings?to_approve=true").json()
    assert len(todo) == 1 and todo[0]["from_partner"] is True
    assert todo[0]["user"]["name"] == "Ana Ribeiro (Física UFY)"
    assert kinds(tech) == ["booking.requested"]

    # busy view from B: no foreign names, but Ana's own slot is marked as hers
    week = datetime.now(UTC)
    busy = ana.get(f"/api/peers/{pair['peer']}/equipment/{pair['xrd']['id']}/busy",
                   params={"start": week.isoformat(), "end": (week + timedelta(days=7)).isoformat()}).json()
    assert busy == [{"start": busy[0]["start"], "end": busy[0]["end"], "status": "pending",
                     "user_name": "Ana Ribeiro", "remote_booking_id": rb["id"], "mine": True}]

    # approval travels back to B and Ana is notified there
    assert tech.post(f"/api/bookings/{todo[0]['id']}/approve", json={"note": "traga a amostra às 9h"}).status_code == 200
    mine = ana.get(f"/api/remote-bookings/{rb['id']}").json()
    assert mine["status"] == "approved" and mine["decided_by_name"] == "Marcos Lima"
    assert mine["decision_note"] == "traga a amostra às 9h"
    assert kinds(ana) == ["booking.approved"]
    assert "booking.head_info" in kinds(head)  # the lab head on A is informed as usual

    # Ana cancels from B; A frees the slot and tells the technician
    r = ana.post(f"/api/remote-bookings/{rb['id']}/cancel", json={"note": "amostra quebrou"})
    assert r.json()["status"] == "cancelled"
    assert tech.get(f"/api/bookings/{todo[0]['id']}").json()["status"] == "cancelled"
    assert "booking.cancelled" in kinds(tech)


def test_partner_rules_still_apply(pair):
    ana = pair["ana"]
    s, e = at(3, length=6)  # longer than the 4 h limit
    r = ana.post(f"/api/peers/{pair['peer']}/bookings", json={"equipment_id": pair["xrd"]["id"], "start": s, "end": e})
    assert r.status_code == 422 and "4 h" in r.json()["detail"]
    # a failed request leaves no half-made booking behind
    assert ana.get("/api/remote-bookings").json() == []
    s, e = at(5)
    pair["tech"].post("/api/bookings", json={"equipment_id": pair["xrd"]["id"], "start": s, "end": e})
    r = ana.post(f"/api/peers/{pair['peer']}/bookings", json={"equipment_id": pair["xrd"]["id"], "start": s, "end": e})
    assert r.status_code == 409


def test_updates_wait_while_partner_is_offline(pair):
    ana, tech = pair["ana"], pair["tech"]
    s, e = at(3)
    rb = ana.post(f"/api/peers/{pair['peer']}/bookings", json={"equipment_id": pair["xrd"]["id"], "start": s, "end": e}).json()
    booking_id = tech.get("/api/bookings?to_approve=true").json()[0]["id"]

    pair["net"].down.add("b.test")
    assert tech.post(f"/api/bookings/{booking_id}/reject", json={"note": "manutenção"}).status_code == 200
    app_a = pair["app_a"]
    with app_a.state.sessionmaker() as db:
        msg = db.scalars(select(OutboxMessage)).one()
        assert msg.delivered_at is None and "unreachable" in msg.last_error
        msg.next_attempt_at = datetime.now(UTC)  # don't wait for the back-off in the test
        db.commit()
    assert ana.get(f"/api/remote-bookings/{rb['id']}").json()["status"] == "pending"

    pair["net"].down.clear()
    assert deliver_outbox(app_a.state.sessionmaker, app_a.state.settings, app_a.state) == 1
    assert ana.get(f"/api/remote-bookings/{rb['id']}").json()["status"] == "rejected"


def test_partner_unreachable_is_a_clear_error(pair):
    pair["net"].down.add("a.test")
    r = pair["ana"].get(f"/api/peers/{pair['peer']}/equipment")
    assert r.status_code == 502 and "unreachable" in r.json()["detail"]


def _signed_get(pair, path, tamper=None, headers=None):
    """Call A's federation API pretending to be B, with B's real secret."""
    with pair["app_b"].state.sessionmaker() as db:
        peer = db.scalars(select(Peer)).one()
        secret = peer.secret
    from quanta.federation.models import Instance

    with pair["app_b"].state.sessionmaker() as db:
        me = db.scalars(select(Instance)).one().instance_id
    h = headers or signing.sign(secret, "GET", path, b"", me)
    if tamper:
        h = {**h, **tamper}
    return pair["net"].hosts["a.test"].get(path, headers=h), h


def test_signature_is_enforced(pair):
    a = pair["net"].hosts["a.test"]
    assert a.get("/api/fed/equipment").status_code == 401  # unsigned
    r, h = _signed_get(pair, "/api/fed/equipment")
    assert r.status_code == 200 and len(r.json()) == 1
    # replaying the very same signed request is refused
    assert _signed_get(pair, "/api/fed/equipment", headers=h)[0].status_code == 401
    # a signature for another path doesn't work here
    _, h2 = _signed_get(pair, "/api/fed/equipment")
    r = a.get(f"/api/fed/equipment/{pair['xrd']['id']}", headers={**h2, signing.H_NONCE: "x" * 32})
    assert r.status_code == 401
    # old timestamps are refused
    old = str(int(datetime.now(UTC).timestamp()) - 3600)
    assert _signed_get(pair, "/api/fed/equipment", tamper={signing.H_TS: old})[0].status_code == 401


def test_suspended_partner_is_cut_off(pair):
    a_peer = pair["admin_a"].get("/api/peers").json()[0]
    pair["admin_a"].patch(f"/api/peers/{a_peer['id']}", json={"status": "suspended"})
    r = pair["ana"].get(f"/api/peers/{pair['peer']}/equipment")
    assert r.status_code == 502
    # only admins manage partners
    assert pair["tech"].patch(f"/api/peers/{a_peer['id']}", json={"status": "active"}).status_code == 403
    assert pair["tech"].post("/api/federation/invites", json={}).status_code == 403


def test_partner_people_are_not_local_accounts(pair):
    s, e = at(3)
    pair["ana"].post(f"/api/peers/{pair['peer']}/bookings", json={"equipment_id": pair["xrd"]["id"], "start": s, "end": e})
    # the shadow account for Ana on A is not listed and cannot log in
    assert all("@" not in u["username"] for u in pair["admin_a"].get("/api/users").json())
    a = pair["net"].hosts["a.test"]
    assert a.post("/api/auth/login", json={"username": "ana@p1", "password": "!"}).status_code == 401


def test_bad_invite_codes(pair):
    admin_b = pair["admin_b"]
    assert admin_b.post("/api/federation/connect", json={"code": "isso não é um convite"}).status_code == 422
    assert admin_b.post("/api/federation/connect", json={"code": "quanta-invite:@@@"}).status_code == 422
    # an expired/revoked invite
    inv = pair["admin_a"].post("/api/federation/invites", json={}).json()
    pair["admin_a"].delete(f"/api/federation/invites/{inv['id']}")
    assert admin_b.post("/api/federation/connect", json={"code": inv["code"]}).status_code == 502

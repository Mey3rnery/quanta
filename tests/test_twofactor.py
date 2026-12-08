"""Login protection: limit on wrong attempts and two-factor authentication."""

import pyotp
from conftest import PASSWORD, login_as
from fastapi.testclient import TestClient


def test_wrong_attempts_are_limited(app, admin):
    login_as(app, admin, "bruno", "member")
    c = TestClient(app)
    for _ in range(5):
        assert c.post("/api/auth/login", json={"username": "bruno", "password": "errada123"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "bruno", "password": PASSWORD})
    assert r.status_code == 429 and "tente de novo" in r.json()["detail"]
    # other people are not locked out by it
    login_as(app, admin, "carla", "member")


def test_two_factor_login(app, admin):
    c = login_as(app, admin, "bruno", "member")
    assert c.get("/api/auth/me").json()["totp_enabled"] is False
    s = c.post("/api/auth/2fa/setup").json()
    assert s["uri"].startswith("otpauth://totp/Quanta:bruno")
    assert c.post("/api/auth/2fa/enable", json={"code": "000000"}).status_code == 400
    codes = c.post("/api/auth/2fa/enable", json={"code": pyotp.TOTP(s["secret"]).now()}).json()["recovery_codes"]
    assert len(codes) == 8 and c.get("/api/auth/me").json()["totp_enabled"] is True

    n = TestClient(app)
    r = n.post("/api/auth/login", json={"username": "bruno", "password": PASSWORD})
    assert r.status_code == 401 and r.json()["detail"] == "totp_required"
    assert n.post("/api/auth/login", json={"username": "bruno", "password": PASSWORD, "code": "123456"}).status_code == 401
    ok = n.post("/api/auth/login", json={"username": "bruno", "password": PASSWORD, "code": pyotp.TOTP(s["secret"]).now()})
    assert ok.status_code == 200
    # a recovery code works once
    m = TestClient(app)
    assert m.post("/api/auth/login", json={"username": "bruno", "password": PASSWORD, "code": codes[0]}).status_code == 200
    assert TestClient(app).post("/api/auth/login", json={"username": "bruno", "password": PASSWORD, "code": codes[0]}).status_code == 401

    assert c.post("/api/auth/2fa/disable", json={"password": "errada123"}).status_code == 403
    assert c.post("/api/auth/2fa/disable", json={"password": PASSWORD}).status_code == 204
    assert TestClient(app).post("/api/auth/login", json={"username": "bruno", "password": PASSWORD}).status_code == 200


def test_admin_resets_lost_phone(app, admin):
    c = login_as(app, admin, "bruno", "member")
    s = c.post("/api/auth/2fa/setup").json()
    c.post("/api/auth/2fa/enable", json={"code": pyotp.TOTP(s["secret"]).now()})
    uid = c.get("/api/auth/me").json()["id"]
    assert c.post(f"/api/users/{uid}/2fa/reset").status_code == 403
    assert admin.post(f"/api/users/{uid}/2fa/reset").status_code == 204
    assert TestClient(app).post("/api/auth/login", json={"username": "bruno", "password": PASSWORD}).status_code == 200

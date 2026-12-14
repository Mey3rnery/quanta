from conftest import PASSWORD


def test_setup_only_once(anon):
    assert anon.get("/api/auth/status").json() == {"needs_setup": True}
    r = anon.post("/api/auth/setup", json={"username": "Ana", "password": PASSWORD, "role": "guest"})
    assert r.status_code == 201
    assert r.json()["username"] == "ana" and r.json()["role"] == "admin"  # role forced to admin
    assert anon.get("/api/auth/status").json() == {"needs_setup": False}
    again = anon.post("/api/auth/setup", json={"username": "eve", "password": PASSWORD})
    assert again.status_code == 403


def test_api_requires_login(anon):
    assert anon.get("/api/projects").status_code == 401
    assert anon.get("/api/auth/me").status_code == 401


def test_login_logout(app, admin):
    from fastapi.testclient import TestClient

    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": "ana", "password": "wrong-password"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": "nobody", "password": PASSWORD}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "ANA ", "password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert c.get("/api/auth/me").json()["username"] == "ana"
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401


def test_only_admin_manages_users(admin, member):
    assert member.post("/api/users", json={"username": "x1", "password": PASSWORD}).status_code == 403
    users = member.get("/api/users").json()
    bruno = next(u for u in users if u["username"] == "bruno")
    assert member.patch(f"/api/users/{bruno['id']}", json={"role": "admin"}).status_code == 403
    r = admin.patch(f"/api/users/{bruno['id']}", json={"role": "manager"})
    assert r.json()["role"] == "manager"


def test_admin_cannot_lock_themselves_out(admin):
    me = admin.get("/api/auth/me").json()
    assert admin.patch(f"/api/users/{me['id']}", json={"role": "member"}).status_code == 400
    assert admin.patch(f"/api/users/{me['id']}", json={"active": False}).status_code == 400


def test_deactivated_user_is_logged_out(admin, member):
    bruno = member.get("/api/auth/me").json()
    admin.patch(f"/api/users/{bruno['id']}", json={"active": False})
    assert member.get("/api/auth/me").status_code == 401


def test_change_password_and_profile(app, member):
    assert member.post("/api/auth/password", json={"current": "nope", "new": "another password"}).status_code == 400
    assert member.post("/api/auth/password", json={"current": PASSWORD, "new": "another password"}).status_code == 204
    assert member.get("/api/auth/me").status_code == 200  # current session kept
    r = member.patch("/api/auth/me", json={"locale": "en", "full_name": "Bruno B."})
    assert r.json()["locale"] == "en" and r.json()["full_name"] == "Bruno B."


def test_validation(admin):
    assert admin.post("/api/users", json={"username": "a b", "password": PASSWORD}).status_code == 422
    assert admin.post("/api/users", json={"username": "ok", "password": "short"}).status_code == 422
    assert admin.post("/api/users", json={"username": "ana", "password": PASSWORD}).status_code == 409


def test_audit_log_written(app, admin):
    from sqlalchemy import select

    from quanta.core.models import AuditLog

    with app.state.sessionmaker() as db:
        actions = db.scalars(select(AuditLog.action)).all()
    assert "user.setup" in actions

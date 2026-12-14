import os

import pytest
from fastapi.testclient import TestClient

from quanta.app import create_app
from quanta.config import load_settings

os.environ["QUANTA_UPDATES_URL"] = ""  # no test asks GitHub
PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def _fresh_login_limits():
    """The wrong-attempt counter lives in memory: start every test from zero."""
    from quanta.core import twofactor
    twofactor.reset_all()


@pytest.fixture
def app(tmp_path):
    return create_app(load_settings(tmp_path))


@pytest.fixture
def anon(app):
    """Client that is not logged in."""
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin(app):
    """Client logged in as the first-run admin."""
    with TestClient(app) as c:
        r = c.post("/api/auth/setup", json={"username": "ana", "password": PASSWORD, "full_name": "Ana Admin"})
        assert r.status_code == 201, r.text
        yield c


def login_as(app, admin_client, username: str, role: str) -> TestClient:
    r = admin_client.post("/api/users", json={"username": username, "password": PASSWORD, "role": role})
    assert r.status_code == 201, r.text
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
    return c


@pytest.fixture
def member(app, admin):
    return login_as(app, admin, "bruno", "member")


@pytest.fixture
def guest(app, admin):
    return login_as(app, admin, "visitante", "guest")

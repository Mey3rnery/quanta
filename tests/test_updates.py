import json
import re
import tomllib
from pathlib import Path

import httpx

from quanta import __version__
from quanta.core import updates


def test_a_new_version_is_shown_to_the_admin(app, admin, member, monkeypatch):
    said, asked = {"tag_name": "v99.0.0", "html_url": "https://github.com/x/y/releases/tag/v99.0.0"}, []

    def get(url, **kw):
        asked.append((url, kw["headers"]))
        return httpx.Response(200, json=said, request=httpx.Request("GET", url))

    monkeypatch.setattr(updates.httpx, "get", get)
    object.__setattr__(app.state.settings, "updates_url", "https://api.github.com/x")
    assert member.get("/api/updates").status_code == 403 and not asked
    admin.get("/api/updates")
    assert admin.get("/api/updates").json() == {"now": __version__, "new": {"version": "99.0.0", "url": said["html_url"]}}
    assert len(asked) == 1 and asked[0][1]["User-Agent"] == "quanta"  # once a day, and nobody's name goes along
    for tag, page in (("v0.0.1", said["html_url"]), ("nightly", said["html_url"]), ("v99.0.0", "javascript:alert(1)")):
        said.update(tag_name=tag, html_url=page)
        app.state.updates_asked = 0
        admin.get("/api/updates")
        assert admin.get("/api/updates").json()["new"] is None, tag


def test_versions_compare_by_number():
    assert updates.numbers("v1.10") > updates.numbers("1.9.9") and updates.numbers("1.0") == updates.numbers("1.0.0") and updates.numbers("1.0-beta") == ()


def test_every_place_has_the_same_version():
    """Change them all with scripts/version.py."""
    root = Path(__file__).parent.parent
    cargo = re.search(r'^version = "(.+)"', (root / "desktop/src-tauri/Cargo.toml").read_text(), re.M)[1]
    assert {__version__, tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"], json.loads((root / "desktop/src-tauri/tauri.conf.json").read_text())["version"], cargo} == {__version__}

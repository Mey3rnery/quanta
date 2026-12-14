"""Whether there is a newer Quanta to download. Asks GitHub at most once a day, only when an admin opens the app, and sends nothing but the question itself.
`QUANTA_UPDATES_URL` points somewhere else; empty turns it off."""

import logging
import re
import threading
import time

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, Request

from .. import __version__
from .deps import require

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/updates")
DAY = 24 * 3600
_lock = threading.Lock()


def numbers(version: str) -> tuple[int, ...]:
    """"v1.10.0" is newer than "1.9". Anything that isn't a plain version is never newer."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", version.strip())
    if not m:
        return ()
    n = [int(x) for x in m[1].split(".")]
    return tuple(n + [0] * (4 - len(n)))


def look(state, url: str) -> None:
    with _lock:
        if time.time() - getattr(state, "updates_asked", 0) < DAY:
            return
        state.updates_asked = time.time()
    try:
        r = httpx.get(url, headers={"User-Agent": "quanta", "Accept": "application/vnd.github+json"}, timeout=10, follow_redirects=True)
        if r.status_code == 404:  # nothing published yet
            state.updates_found = None
            return
        r.raise_for_status()
        d = r.json()
        page = str(d.get("html_url", ""))
        new = numbers(str(d.get("tag_name", ""))) > numbers(__version__) and page.startswith("https://") and not d.get("draft") and not d.get("prerelease")
        state.updates_found = {"version": str(d["tag_name"]).lstrip("v"), "url": page} if new else None
    except (httpx.HTTPError, ValueError, KeyError, AttributeError) as e:
        log.info("novas versões: não deu para perguntar (%s)", type(e).__name__)
        state.updates_asked = time.time() - DAY + 3600  # no internet now: in an hour


@router.get("", dependencies=[Depends(require("admin"))])
def updates(request: Request, background: BackgroundTasks):
    """Answers at once with what is known; the question goes out afterwards."""
    state, url = request.app.state, request.app.state.settings.updates_url
    if url:
        background.add_task(look, state, url)
    return {"now": __version__, "new": getattr(state, "updates_found", None) if url else None}

"""What the hub is doing now, in memory: the codes being shown, the tickets of who just entered and what the app said last.

The app (desktop/src-tauri) starts this server and gives it a key (QUANTA_APP_KEY). It carries the encrypted connections
(desktop/link); who may enter is decided here."""

import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

from ..config import Settings

ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # nothing that looks like something else
CODE_LIFE = 15 * 60
TICKET_LIFE = 30 * 60
PORT = 8643  # UDP, the same as PORT in desktop/link


def tidy(code: str) -> str:
    table = {"O": "0", "I": "1", "L": "1"}
    return "".join(table.get(c, c) for c in code.upper() if c.isascii() and c.isalnum())


@lru_cache(maxsize=64)
def _slow(code: str) -> bytes:
    return hashlib.scrypt(code.encode(), salt=b"quanta-pair-1", n=2**15, r=8, p=1, dklen=32, maxmem=64 * 2**20)


def proof(code: str, who: str, a: str, b: str) -> str:
    """Same sum as `proof` in desktop/link/src/lib.rs."""
    return hmac.new(_slow(tidy(code)), f"{who}|{a}|{b}".encode(), hashlib.sha256).hexdigest()


@dataclass
class Invite:
    kind: str  # me: one more device of `user_id`; person: somebody new, put in `lab_id`
    user_id: int
    lab_id: int | None = None
    device_id: int | None = None
    until: float = 0


@dataclass
class Config:
    on: bool = False
    outside: bool = False
    name: str = ""


@dataclass
class Hub:
    settings: Settings
    app_key: str = field(default_factory=lambda: os.environ.get("QUANTA_APP_KEY", ""))
    codes: dict[str, Invite] = field(default_factory=dict)
    tickets: dict[str, Invite] = field(default_factory=dict)
    status: dict = field(default_factory=dict)
    heard: float = 0  # when the app last spoke
    version: int = 1  # goes up when the app has something new to know
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def file(self) -> Path:
        return self.settings.data_dir / "hub.json"

    @property
    def config(self) -> Config:
        try:
            v = json.loads(self.file.read_text())
            return Config(bool(v.get("on")), bool(v.get("outside")), str(v.get("name", "")))
        except (OSError, ValueError, AttributeError):
            return Config()

    def save(self, c: Config) -> None:
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps(asdict(c), ensure_ascii=False))
        new.replace(self.file)
        self.changed()

    def changed(self) -> None:
        with self.lock:
            self.version += 1

    @property
    def app(self) -> bool:
        """The program that makes the connections is there (and not only a server)."""
        return bool(self.app_key) and time.monotonic() - self.heard < 60 and self.heard > 0

    def _fresh(self) -> None:
        now = time.monotonic()
        for d in (self.codes, self.tickets):
            for k in [k for k, v in d.items() if v.until < now]:
                del d[k]

    def new_code(self, invite: Invite) -> str:
        code = "".join(secrets.choice(ALPHABET) for _ in range(8))
        invite.until = time.monotonic() + CODE_LIFE
        _slow(code)
        with self.lock:
            self._fresh()
            # one code at a time for each person and purpose: the one on the screen
            for k in [k for k, v in self.codes.items() if (v.user_id, v.kind) == (invite.user_id, invite.kind)]:
                del self.codes[k]
            self.codes[code] = invite
        return f"{code[:4]}-{code[4:]}"

    def use_code(self, theirs: str, device: str, hub: str) -> tuple[str, Invite] | None:
        """The code `theirs` was made with; it is spent."""
        with self.lock:
            self._fresh()
            for code in list(self.codes):
                if hmac.compare_digest(proof(code, "device", device, hub), theirs):
                    return code, self.codes.pop(code)
        return None

    def new_ticket(self, invite: Invite) -> str:
        ticket = secrets.token_urlsafe(24)
        invite.until = time.monotonic() + TICKET_LIFE
        with self.lock:
            self.tickets[ticket] = invite
        return ticket

    def ticket(self, ticket: str) -> Invite | None:
        with self.lock:
            self._fresh()
            return self.tickets.get(ticket)

    def spend(self, ticket: str) -> Invite | None:
        with self.lock:
            self._fresh()
            return self.tickets.pop(ticket, None)


# ---------------------------------------------------------------- firewall (ufw, the one of Arch, Ubuntu and Mint)

RULE = ["ufw", "allow", f"{PORT}/udp"]


def firewall() -> bool:
    """Whether a firewall that usually blocks this is on. Which rules it has can't be read without the password."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        conf = Path("/etc/ufw/ufw.conf").read_text()
    except OSError:
        return False
    return "ENABLED=yes" in conf


def open_firewall() -> bool:
    """Asks for the computer's password in the system's own window and lets the devices of the network in."""
    try:
        return subprocess.run(["pkexec", *RULE], timeout=120, capture_output=True).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False

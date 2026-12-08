"""Login protection: a limit on wrong attempts and two-factor authentication (TOTP, the 6-digit codes of apps such
as Google Authenticator, Microsoft Authenticator, Aegis or FreeOTP)."""

import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque

import pyotp

from . import crypto
from .models import User

ISSUER = "Quanta"

# ---------------------------------------------------------------- wrong attempts

WINDOW_S = 15 * 60
MAX_PER_USER = 5     # wrong password/code for one username in the window
MAX_PER_IP = 30      # from one address, whatever the username (password guessing across accounts)
_fails: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _recent(key: str, now: float) -> deque:
    q = _fails[key]
    while q and now - q[0] > WINDOW_S:
        q.popleft()
    return q


def blocked_for(username: str, ip: str) -> int:
    """Seconds until this username/address may try again (0 = may try now)."""
    now = time.monotonic()
    with _lock:
        waits = []
        for key, limit in ((f"u:{username}", MAX_PER_USER), (f"ip:{ip}", MAX_PER_IP)):
            q = _recent(key, now)
            if len(q) >= limit:
                waits.append(int(WINDOW_S - (now - q[0])) + 1)
        return max(waits, default=0)


def failed(username: str, ip: str) -> None:
    now = time.monotonic()
    with _lock:
        for key in (f"u:{username}", f"ip:{ip}"):
            _recent(key, now).append(now)


def succeeded(username: str) -> None:
    with _lock:
        _fails.pop(f"u:{username}", None)


def reset_all() -> None:
    with _lock:
        _fails.clear()


# ---------------------------------------------------------------- TOTP

def new_secret() -> str:
    return pyotp.random_base32()


def secret_of(settings, user: User) -> str:
    return crypto.decrypt(settings, user.totp_secret) if user.totp_secret else ""


def uri(secret: str, user: User) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=user.username, issuer_name=ISSUER)


def code_ok(secret: str, code: str) -> bool:
    code = "".join(ch for ch in code if ch.isdigit())
    return bool(secret) and len(code) == 6 and pyotp.TOTP(secret).verify(code, valid_window=1)


def _h(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").replace(" ", "").lower().encode()).hexdigest()


def new_recovery_codes(n: int = 8) -> tuple[list[str], list[str]]:
    """Plain codes (shown once) and their hashes (stored)."""
    plain = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}" for _ in range(n)]
    return plain, [_h(c) for c in plain]


def use_recovery_code(user: User, code: str) -> bool:
    h = _h(code)
    codes = list(user.recovery_codes or [])
    if h not in codes:
        return False
    codes.remove(h)
    user.recovery_codes = codes
    return True


def check_second_factor(settings, user: User, code: str) -> bool:
    return code_ok(secret_of(settings, user), code) or use_recovery_code(user, code)

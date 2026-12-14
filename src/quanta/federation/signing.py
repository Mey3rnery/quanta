"""Request signing between paired servers (HMAC-SHA256 over a canonical string).

    signature = HMAC(secret, METHOD \n PATH?QUERY \n TIMESTAMP \n NONCE \n SHA256(BODY))

The receiver rejects unknown/suspended peers, timestamps more than MAX_SKEW away from
its clock, reused nonces and bad signatures (constant-time comparison).
"""

import hashlib
import hmac
import secrets
import time

H_PEER = "X-Quanta-Instance"
H_TS = "X-Quanta-Timestamp"
H_NONCE = "X-Quanta-Nonce"
H_SIG = "X-Quanta-Signature"
MAX_SKEW = 300  # seconds


def canonical(method: str, path: str, ts: str, nonce: str, body: bytes) -> bytes:
    return "\n".join(
        [method.upper(), path, ts, nonce, hashlib.sha256(body).hexdigest()]
    ).encode()


def sign(secret: str, method: str, path: str, body: bytes, instance_id: str) -> dict[str, str]:
    ts = str(int(time.time()))
    nonce = secrets.token_hex(16)
    sig = hmac.new(secret.encode(), canonical(method, path, ts, nonce, body), hashlib.sha256)
    return {H_PEER: instance_id, H_TS: ts, H_NONCE: nonce, H_SIG: sig.hexdigest()}


def check(secret: str, method: str, path: str, body: bytes, headers) -> str | None:
    """Return an error message, or None if the signature is valid and fresh."""
    ts, nonce, sig = headers.get(H_TS), headers.get(H_NONCE), headers.get(H_SIG)
    if not (ts and nonce and sig) or len(nonce) > 64:
        return "missing signature headers"
    try:
        skew = abs(time.time() - int(ts))
    except ValueError:
        return "bad timestamp"
    if skew > MAX_SKEW:
        return "timestamp out of range (check the server clocks)"
    expected = hmac.new(secret.encode(), canonical(method, path, ts, nonce, body), hashlib.sha256)
    if not hmac.compare_digest(expected.hexdigest(), sig):
        return "bad signature"
    return None

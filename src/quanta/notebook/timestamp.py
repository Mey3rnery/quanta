"""Trusted timestamps (RFC 3161): a time-stamping authority (TSA) signs "this hash existed at this time".

Only the SHA-256 of the signature goes out, never the entry itself. The token comes back as DER bytes, is kept with
the signature and can be checked by anyone, offline, with OpenSSL:

    openssl ts -verify -digest <sig_hash> -in assinatura-N.tsr -token_in -CApath /etc/ssl/certs

Checked against DigiCert (http://timestamp.digicert.com) and Sectigo (http://timestamp.sectigo.com) on 08/12/2026;
freetsa.org was refusing requests that day.

The request and the answer are built and read with asn1crypto (MIT, pure Python).
"""

import secrets
from datetime import datetime

import httpx
from asn1crypto import algos, core, tsp

TIMEOUT_S = 15


class TimestampError(Exception):
    pass


def request(url: str, digest_hex: str) -> tuple[bytes, datetime]:
    """Ask the TSA at `url` to stamp a SHA-256 digest. Returns the token (DER) and the time the TSA gave it."""
    digest = bytes.fromhex(digest_hex)
    nonce = secrets.randbits(63)
    req = tsp.TimeStampReq({
        "version": 1,
        "message_imprint": {"hash_algorithm": algos.DigestAlgorithm({"algorithm": "sha256"}), "hashed_message": digest},
        "nonce": nonce,
        "cert_req": True,
    })
    try:
        r = httpx.post(url, content=req.dump(), headers={"Content-Type": "application/timestamp-query"}, timeout=TIMEOUT_S)
    except httpx.HTTPError as e:
        raise TimestampError(f"sem resposta do carimbo de tempo ({url}): {e}") from e
    if r.status_code != 200:
        raise TimestampError(f"o serviço de carimbo de tempo respondeu {r.status_code}")
    token = read_response(r.content, digest_hex, nonce)
    return token, info(token)[1]


def read_response(raw: bytes, digest_hex: str, nonce: int | None = None) -> bytes:
    try:  # the status alone first: a refusal comes without a token, which the full structure requires
        st = tsp.PKIStatusInfo.load(core.Sequence.load(raw)[0].dump())
        status = st["status"].native
    except Exception as e:  # noqa: BLE001 - anything malformed
        raise TimestampError("resposta do carimbo de tempo ilegível") from e
    if status not in ("granted", "granted_with_mods"):
        why = "; ".join(st["status_string"].native or []) if st["status_string"].native else ""
        raise TimestampError(f"carimbo de tempo recusado ({status}{': ' + why if why else ''})")
    resp = tsp.TimeStampResp.load(raw)
    token = resp["time_stamp_token"]
    tst = token["content"]["encap_content_info"]["content"].parsed
    if tst["message_imprint"]["hashed_message"].native != bytes.fromhex(digest_hex):
        raise TimestampError("o carimbo de tempo voltou para outro hash")
    if nonce is not None and tst["nonce"].native not in (None, nonce):
        raise TimestampError("o carimbo de tempo voltou com outro número de controle (nonce)")
    return token.dump()


def info(token_der: bytes) -> tuple[str, datetime]:
    """Hash stamped (hex) and time, read from a stored token."""
    from asn1crypto import cms

    ci = cms.ContentInfo.load(token_der)
    tst = ci["content"]["encap_content_info"]["content"].parsed
    return tst["message_imprint"]["hashed_message"].native.hex(), tst["gen_time"].native

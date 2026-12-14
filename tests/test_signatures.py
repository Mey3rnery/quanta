"""Signing notebook entries: author signature, witness co-signature, trusted timestamp, tamper detection."""

from dataclasses import replace
from datetime import UTC, datetime

import pyotp
import pytest
from asn1crypto import cms, tsp
from conftest import PASSWORD, login_as
from sqlalchemy import text

from quanta.notebook import timestamp


@pytest.fixture
def people(app, admin):
    aluno = login_as(app, admin, "aluno", "member")
    chefe = login_as(app, admin, "chefe", "member")
    guest = login_as(app, admin, "visita", "guest")
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    p = admin.post("/api/projects", json={"name": "Hall", "scope": "server", "server_role": "edit"}).json()
    e = aluno.post("/api/entries", json={"project_id": p["id"], "title": "Medida Hall", "body": "R_H = 3e-3 m³/C"}).json()
    return {"aluno": aluno, "chefe": chefe, "guest": guest, "ids": ids, "entry": e}


def test_author_and_witness_sign(app, people):
    aluno, chefe, e, ids = people["aluno"], people["chefe"], people["entry"], people["ids"]
    eid = e["id"]
    assert chefe.post(f"/api/entries/{eid}/sign", json={"password": PASSWORD}).status_code == 403  # not the author
    assert aluno.post(f"/api/entries/{eid}/witnesses", json={"user_id": ids["chefe"]}).status_code == 409  # sign first
    assert aluno.post(f"/api/entries/{eid}/sign", json={"password": "errada"}).status_code == 403
    s = aluno.post(f"/api/entries/{eid}/sign", json={"password": PASSWORD}).json()
    assert s["role"] == "author" and s["revision"] == 1 and len(s["sig_hash"]) == 64 and s["warning"] is None
    assert aluno.post(f"/api/entries/{eid}/sign", json={"password": PASSWORD}).status_code == 409

    assert aluno.post(f"/api/entries/{eid}/witnesses", json={"user_id": ids["visita"]}).status_code == 422  # guest
    assert aluno.post(f"/api/entries/{eid}/witnesses", json={"user_id": ids["aluno"]}).status_code == 422
    w = aluno.post(f"/api/entries/{eid}/witnesses", json={"user_id": ids["chefe"]}).json()
    assert w["status"] == "pending"
    pend = chefe.get("/api/signatures/pending").json()
    assert [p["title"] for p in pend] == ["Medida Hall"]
    assert "entry.witness_requested" in [n["kind"] for n in chefe.get("/api/notifications").json()]
    assert aluno.post(f"/api/signatures/{w['id']}/sign", json={"password": PASSWORD}).status_code == 404  # not theirs
    done = chefe.post(f"/api/signatures/{w['id']}/sign", json={"password": PASSWORD, "meaning": "Conferi os dados"}).json()
    assert done["status"] == "signed" and done["meaning"] == "Conferi os dados"
    assert "entry.witnessed" in [n["kind"] for n in aluno.get("/api/notifications").json()]
    assert aluno.get(f"/api/entries/{eid}/verify").json()["ok"] is True

    # a later edit does not touch the signed revision; the signature keeps pointing at rev 1
    aluno.put(f"/api/entries/{eid}", json={"title": "Medida Hall", "body": "R_H = 3.1e-3 m³/C", "tags": []})
    sigs = aluno.get(f"/api/entries/{eid}/signatures").json()
    assert {x["revision"] for x in sigs} == {1}
    assert aluno.get(f"/api/entries/{eid}/verify").json()["ok"] is True

    # tampering with a signature in the database is detected
    with app.state.sessionmaker() as db:
        db.execute(text("UPDATE entry_signatures SET username = 'outro' WHERE role = 'witness'"))
        db.commit()
    v = aluno.get(f"/api/entries/{eid}/verify").json()
    assert v["ok"] is False and any("alterados" in p for p in v["problems"])


def test_witness_can_decline(people):
    aluno, chefe, e, ids = people["aluno"], people["chefe"], people["entry"], people["ids"]
    aluno.post(f"/api/entries/{e['id']}/sign", json={"password": PASSWORD})
    w = aluno.post(f"/api/entries/{e['id']}/witnesses", json={"user_id": ids["chefe"]}).json()
    r = chefe.post(f"/api/signatures/{w['id']}/decline", json={"note": "faltou a calibração"}).json()
    assert r["status"] == "declined"
    assert chefe.post(f"/api/signatures/{w['id']}/sign", json={"password": PASSWORD}).status_code == 409
    assert chefe.get("/api/signatures/pending").json() == []


def test_signing_asks_for_the_2fa_code(people):
    aluno, e = people["aluno"], people["entry"]
    s = aluno.post("/api/auth/2fa/setup").json()
    aluno.post("/api/auth/2fa/enable", json={"code": pyotp.TOTP(s["secret"]).now()})
    assert aluno.post(f"/api/entries/{e['id']}/sign", json={"password": PASSWORD}).status_code == 403
    r = aluno.post(f"/api/entries/{e['id']}/sign", json={"password": PASSWORD, "code": pyotp.TOTP(s["secret"]).now()})
    assert r.status_code == 201


class _FakeTSA:
    """Answers RFC 3161 requests like a real authority would (without a real signing certificate)."""

    def __init__(self):
        self.calls = 0

    def __call__(self, url, content, headers, timeout):
        self.calls += 1
        req = tsp.TimeStampReq.load(content)
        tst = tsp.TSTInfo({
            "version": 1, "policy": "1.2.3.4", "serial_number": self.calls, "gen_time": datetime.now(UTC),
            "message_imprint": {"hash_algorithm": {"algorithm": "sha256"},
                                "hashed_message": req["message_imprint"]["hashed_message"].native},
            "nonce": req["nonce"].native,
        })
        sd = cms.SignedData({"version": "v3", "digest_algorithms": [{"algorithm": "sha256"}],
                             "encap_content_info": {"content_type": "tst_info", "content": cms.ParsableOctetString(tst.dump())},
                             "signer_infos": []})
        resp = tsp.TimeStampResp({"status": {"status": "granted"},
                                  "time_stamp_token": {"content_type": "signed_data", "content": sd}})
        return type("R", (), {"status_code": 200, "content": resp.dump()})()


def test_trusted_timestamp(app, people, monkeypatch):
    app.state.settings = replace(app.state.settings, tsa_url="https://tsa.example/tsr")
    fake = _FakeTSA()
    monkeypatch.setattr(timestamp.httpx, "post", fake)
    aluno, e = people["aluno"], people["entry"]
    s = aluno.post(f"/api/entries/{e['id']}/sign", json={"password": PASSWORD}).json()
    assert fake.calls == 1 and s["timestamped"] is True and s["tsa_time"] and s["warning"] is None
    tsr = aluno.get(f"/api/signatures/{s['id']}/tsr")
    assert tsr.status_code == 200 and timestamp.info(tsr.content)[0] == s["sig_hash"]
    assert aluno.get(f"/api/entries/{e['id']}/verify").json()["ok"] is True


def test_timestamp_failure_still_signs(app, people, monkeypatch):
    app.state.settings = replace(app.state.settings, tsa_url="https://tsa.example/tsr")
    monkeypatch.setattr(timestamp.httpx, "post", lambda *a, **k: type("R", (), {"status_code": 503, "content": b""})())
    s = people["aluno"].post(f"/api/entries/{people['entry']['id']}/sign", json={"password": PASSWORD}).json()
    assert s["status"] == "signed" and s["timestamped"] is False and "sem carimbo" in s["warning"]

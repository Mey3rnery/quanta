from datetime import datetime, timedelta, timezone

import pytest
from conftest import login_as
from sqlalchemy import select

from quanta.core.models import Notification, User

SACCT = """\
4101|ana_t|relax_Fe3O4|fis-dft|2026-12-03T10:00:00|2026-12-03T14:00:00|64|billing=64,cpu=64,mem=250G,node=1|COMPLETED
4102|ana_t|md_water|fis-dft|2026-12-04T08:00:00|2026-12-04T10:30:00|16|billing=16,cpu=16,gres/gpu=2,mem=64G,node=1|COMPLETED
4103|xyz9|stranger|other|2026-12-04T09:00:00|2026-12-04T10:00:00|8|cpu=8,node=1|FAILED
4104|ana_t|running_one|fis-dft|2026-12-05T09:00:00|Unknown|32|cpu=32|RUNNING
4105|ana_t|bands|fis-dft|2026-12-05T11:00:00|2026-12-05T12:00:00|4|cpu=4,gres/gpu:a100=1|CANCELLED by 1001
"""


@pytest.fixture
def lab(app, admin):
    tec, ana, outro = (login_as(app, admin, n, "member") for n in ("tec", "bia", "outro"))
    ids = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    lab = admin.post("/api/labs", json={"name": "Física Computacional", "code": "GFC"}).json()
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids["tec"], "role": "technician"})
    admin.put(f"/api/labs/{lab['id']}/members", json={"user_id": ids["bia"], "role": "member"})
    return {"lab": lab, "tec": tec, "ana": ana, "outro": outro, "ids": ids, "admin": admin}


def kinds(app, username):
    with app.state.sessionmaker() as db:
        uid = db.scalar(select(User.id).where(User.username == username))
        return [n.kind for n in db.scalars(select(Notification).where(Notification.user_id == uid))]


def test_slurm_import_accounts_and_usage(app, lab):
    tec, ana = lab["tec"], lab["ana"]
    r = tec.post("/api/compute/resources", json={"lab_id": lab["lab"]["id"], "name": "Cluster Dirac", "cores": 512, "gpus": 8,
                                                 "gpu_model": "A100", "scheduler": "slurm"}).json()
    assert ana.post("/api/compute/resources", json={"lab_id": lab["lab"]["id"], "name": "x"}).status_code == 403
    token = tec.post(f"/api/compute/resources/{r['id']}/token").json()["token"]
    assert token.startswith("qc_")
    # unknown token
    assert ana.post("/api/compute/ingest/sacct", content="x", headers={"Authorization": "Bearer nope", "Content-Type": "text/plain"}).status_code == 401
    out = ana.post("/api/compute/ingest/sacct", content=SACCT, headers={"Authorization": f"Bearer {token}", "Content-Type": "text/plain"}).json()
    assert out["parsed"] == 4 and out["new"] == 4 and out["unknown_users"] == ["ana_t", "xyz9"]  # running job skipped
    # sending the same output again (cron overlap) doesn't duplicate
    again = ana.post("/api/compute/ingest/sacct", content=SACCT, headers={"Authorization": f"Bearer {token}", "Content-Type": "text/plain"}).json()
    assert (again["new"], again["updated"]) == (0, 4)
    # Ana links her cluster login: her jobs become hers
    ana.post(f"/api/compute/resources/{r['id']}/accounts", json={"remote_username": "ana_t"})
    assert lab["outro"].post(f"/api/compute/resources/{r['id']}/accounts", json={"remote_username": "ana_t"}).status_code == 403
    u = tec.get("/api/compute/usage", params={"resource_id": r["id"], "month": "2026-12"}).json()
    rows = {x["name"]: x for x in u["rows"]}
    # 64×4 + 16×2.5 + 4×1 = 300 core-h; GPU: 2×2.5 + 1×1 = 6
    assert rows["bia"]["core_hours"] == 300 and rows["bia"]["gpu_hours"] == 6 and rows["bia"]["jobs"] == 3
    assert rows["xyz9 (?)"]["core_hours"] == 8
    acc = tec.get("/api/compute/usage", params={"resource_id": r["id"], "month": "2026-12", "by": "account"}).json()
    assert {x["name"]: x["core_hours"] for x in acc["rows"]} == {"fis-dft": 300, "other": 8}
    assert acc["history"][-1] == {"month": "2026-12", "core_hours": 308, "gpu_hours": 6}
    csv = tec.get("/api/compute/usage.csv", params={"resource_id": r["id"], "month": "2026-12"}).content.decode("utf-8-sig")
    assert "fis-dft" in csv and "308" in csv
    jobs = ana.get("/api/compute/jobs", params={"month": "2026-12", "mine": True}).json()
    assert {j["name"] for j in jobs} == {"relax_Fe3O4", "md_water", "bands"}
    assert next(j for j in jobs if j["name"] == "bands")["state"] == "CANCELLED"


def test_manual_usage_and_quota_alerts(app, lab):
    tec, ana = lab["tec"], lab["ana"]
    r = tec.post("/api/compute/resources", json={"lab_id": lab["lab"]["id"], "name": "SDumont (projeto externo)",
                                                 "kind": "external", "scheduler": "none", "monthly_core_hours": 20000}).json()
    tec.put(f"/api/compute/resources/{r['id']}/quotas", json={"user_id": lab["ids"]["bia"], "core_hours": 1000})
    # "ran 3 days on 10 cores" = 720 core-h → nothing yet
    j = ana.post(f"/api/compute/resources/{r['id']}/jobs", json={"name": "phonons", "cores": 10, "hours": 72}).json()
    assert j["core_hours"] == 720 and j["source"] == "manual"
    assert not [k for k in kinds(app, "bia") if k.startswith("compute.")]
    end = datetime.now(timezone.utc)
    ana.post(f"/api/compute/resources/{r['id']}/jobs", json={"cores": 100, "start": (end - timedelta(hours=1)).isoformat(), "end": end.isoformat()})
    assert kinds(app, "bia").count("compute.quota80") == 1
    ana.post(f"/api/compute/resources/{r['id']}/jobs", json={"cores": 200, "hours": 1})
    assert kinds(app, "bia").count("compute.quota100") == 1 and kinds(app, "bia").count("compute.quota80") == 1
    me = next(x for x in ana.get("/api/compute/resources").json() if x["id"] == r["id"])["me"]
    assert me["core_hours"] == 1020 and me["quota_core_hours"] == 1000
    # bad inputs; outsiders; deleting own manual entry
    assert ana.post(f"/api/compute/resources/{r['id']}/jobs", json={"cores": 1}).status_code == 422
    assert lab["outro"].post(f"/api/compute/resources/{r['id']}/jobs", json={"cores": 1, "hours": 1}).status_code == 403
    assert lab["outro"].delete(f"/api/compute/jobs/{j['id']}").status_code == 403
    assert ana.delete(f"/api/compute/jobs/{j['id']}").status_code == 204

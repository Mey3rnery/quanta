"""Watched folders: what an instrument saves becomes data by itself."""
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from quanta.data.models import Dataset
from quanta.data.watch import run_once, wanted_name
from quanta.db import utcnow
from test_inventory import lab  # noqa: F401  (fixture)

XY = "2theta,I\n" + "".join(f"{20 + i / 10},{i % 7}\n" for i in range(50))


def test_names():
    assert wanted_name("a/b.csv", "") and wanted_name("B.CSV", "*.csv; *.xy") and wanted_name("x.xy", "csv, .xy")
    assert not wanted_name("a.txt", "csv")
    for bad in ("~$a.xlsx", ".x.csv", "a.csv.part", "Thumbs.db", ".git/a.csv", "quanta-ponte.bat"):
        assert not wanted_name(bad, ""), bad


@pytest.fixture
def watch(app, admin, lab, tmp_path_factory):  # noqa: F811
    root = tmp_path_factory.mktemp("equipamento") / "medidas"
    root.mkdir()

    class W:
        dir, now, lid, tec, aluno, outro = root, utcnow(), lab["lab"]["id"], lab["tec"], lab["aluno"], lab["outro"]

        def put(self, name, text=XY):
            p = root / name
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_text(text)

        def make(self, who=admin, **k):
            r = who.post("/api/watch", json={"lab_id": self.lid, "name": "DRX", "mode": "server", "path": str(root), **k})
            return r

        def tick(self, seconds=15, times=1):
            for _ in range(times):
                self.now += timedelta(seconds=seconds)
                with app.state.sessionmaker() as db:
                    run_once(db, app.state.settings, self.now)

        def data(self, who=None):
            return (who or self.tec).get("/api/data").json()
    return W()


def test_folder_of_the_server(watch, admin):
    w = watch
    w.put("velho.csv")
    fid = w.make().json()["id"]
    w.tick(times=4)
    assert w.data() == []  # what was already there is only listed
    w.put("nova.csv", XY.replace("2theta", "T"))
    w.tick()
    w.put("nova.csv", XY.replace("2theta", "T") + "30,1\n")  # still being written
    w.tick(times=2)
    assert w.data() == []
    w.tick()
    d, = w.data()
    assert d["filename"] == "nova.csv" and d["columns"][0]["n"] == 51 and d["lab_id"] == w.lid and d["measured_at"]
    assert len(w.data(w.aluno)) == 1 and w.data(w.outro) == []
    # more points in the same file: the same data grows; another measurement with the same name: new data
    w.put("nova.csv", XY.replace("2theta", "T") + "30,1\n31,2\n")
    w.tick(times=4)
    assert [(x["id"], x["columns"][0]["n"]) for x in w.data()] == [(d["id"], 52)]
    w.put("nova.csv", "H,M\n1,2\n3,4\n5,6\n")
    w.tick(times=4)
    assert len(w.data()) == 2
    (w.dir / "nova.csv").rename(w.dir / "outra.csv")
    w.tick(times=4)
    assert len(w.data()) == 2
    assert admin.post(f"/api/watch/{fid}/again").json()["counts"] == {"waiting": 1, "done": 2}
    w.tick(times=2)
    assert len(w.data()) == 3 and (w.dir / "velho.csv").exists()
    files = w.aluno.get(f"/api/watch/{fid}/files").json()
    assert {f["path"] for f in files} == {"velho.csv", "nova.csv", "outra.csv"} and all(f["dataset"] for f in files)
    os.rename(w.dir, w.dir.parent / "x")
    w.tick()
    assert "não foi encontrada" in w.tec.get("/api/watch").json()[0]["error"]
    assert w.tec.delete(f"/api/watch/{fid}").status_code == 204 and len(w.data()) == 3


def test_who_measured(watch, admin, app):
    w = watch
    eq = w.tec.post("/api/equipment", json={"lab_id": w.lid, "name": "Difratômetro"}).json()["id"]
    fid = w.make(equipment_id=eq, take_old=True, share=False).json()["id"]
    from quanta.core.models import User
    from quanta.equipment.models import Booking
    name = w.aluno.get("/api/auth/me").json()
    with app.state.sessionmaker() as db:
        u = db.scalar(select(User).where(User.username == name["username"]))
        db.add(Booking(equipment_id=eq, user_id=u.id, start=utcnow() - timedelta(hours=1), end=utcnow() + timedelta(hours=1), status="approved"))
        db.commit()
    w.put("a.csv")
    w.put(f"{w.tec.get('/api/auth/me').json()['username']}/b.csv", XY + "40,1\n")
    w.tick(times=4)
    mine, = w.data(w.aluno)
    assert mine["filename"] == "a.csv" and mine["booking_id"] and mine["equipment_id"] == eq and mine["lab_id"] is None
    assert [d["filename"] for d in w.data(w.tec)] == ["b.csv"]
    assert [f["path"] for f in w.aluno.get(f"/api/watch/{fid}/files").json()] == ["a.csv"]


def test_files_of_one_calculation_go_together(watch):
    w = watch
    w.make(take_old=True)
    src = Path(__file__).parent / "data" / "pdos_si"
    names = [p for p in src.iterdir() if "pdos" in p.name]
    for p in names:
        w.put(f"si/{p.name}", p.read_text())
    w.put("ruim.bin", "\x00\x01nada")
    w.tick(times=4)
    got = w.data()
    assert sorted(d["kind"] for d in got if not d["error"]) == ["dos"] and len(got) == 2


def test_permissions(watch, app):
    w = watch
    assert w.make(w.tec).status_code == 403 and w.make(w.aluno, mode="bridge").status_code == 403
    assert w.make(path="relativa").status_code == 422 and w.make(path="/nao/existe").status_code == 422
    assert w.make(path=str(app.state.settings.data_dir)).status_code == 422 and w.make(path="/").status_code == 422
    fid = w.make(w.tec, mode="bridge").json()["id"]
    assert w.outro.get("/api/watch").json() == [] and w.outro.get(f"/api/watch/{fid}/files").status_code == 404
    assert w.aluno.post(f"/api/watch/{fid}/bridge", json={"system": "python", "server": "http://x"}).status_code == 403
    for bad in ("http://x'; rm", "ftp://x", 'http://x/"""'):
        assert w.tec.post(f"/api/watch/{fid}/bridge", json={"system": "python", "server": bad}).status_code == 422


def test_links_do_not_lead_out(watch):
    w = watch
    (w.dir.parent / "segredo.csv").write_text(XY)
    (w.dir / "link.csv").symlink_to(w.dir.parent / "segredo.csv")
    w.make(take_old=True)
    w.tick(times=4)
    assert w.data() == []


def test_bridge(watch, anon, app):
    w = watch
    fid = w.make(w.tec, mode="bridge", quiet=5).json()["id"]
    text = w.tec.post(f"/api/watch/{fid}/bridge", json={"system": "python", "server": "http://127.0.0.1:9"}).json()["text"]
    token = text.split('"qp_')[1].split('"')[0]
    head = {"Authorization": "Bearer qp_" + token}
    now = int(utcnow().timestamp()) - 86400 * 365  # the clock of that computer is a year late
    look = lambda body: anon.post(f"/api/bridge/check?now={now}", content=body.encode(), headers=head)  # noqa: E731
    assert look("").text == ""
    line = f"{len(XY)}\t{now}\tsub/é medida.csv\r\n"
    assert look(line).text == ""
    with app.state.sessionmaker() as db:
        from quanta.data.models import WatchedFile
        db.scalar(select(WatchedFile)).since -= timedelta(seconds=10)
        db.commit()
    assert look(line).text == "sub/é medida.csv"
    put = lambda raw: anon.post("/api/bridge/file", params={"path": "sub/é medida.csv"}, content=raw.encode(), headers=head).text  # noqa: E731
    assert put("curto") == "changed" and put(XY) == "ok" and put(XY) == "no"
    w.tick()
    with app.state.sessionmaker() as db:
        d = db.scalar(select(Dataset))
        assert d.filename == "é medida.csv" and abs((d.measured_at - utcnow()).total_seconds()) < 60
    w.tec.post(f"/api/watch/{fid}/bridge", json={"system": "windows", "server": "http://127.0.0.1:9"})
    assert look("").status_code == 401  # the old one is off
    (w.dir / "quanta-ponte.py").write_text(text)
    out = subprocess.run([sys.executable, "-c", "import sys; compile(open(sys.argv[1]).read(), 'x', 'exec')", w.dir / "quanta-ponte.py"])
    assert out.returncode == 0

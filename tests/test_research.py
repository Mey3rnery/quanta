from datetime import UTC, date, datetime, timedelta

import pytest
from conftest import login_as


def ok(r, code=None):
    assert r.status_code == code if code else r.status_code < 300, r.text
    return r.json() if r.content else None


@pytest.fixture
def w(app, admin):
    """carla (advisor), joao (her student), bia (a stranger), all in one laboratory."""

    class W:
        boss = admin
        carla, joao, bia = (login_as(app, admin, n, "member") for n in ("carla", "joao", "bia"))

    W.ids = {u["username"]: u["id"] for u in ok(admin.get("/api/users"))}
    W.lab = ok(admin.post("/api/labs", json={"name": "Física", "code": "FIS"}))["id"]
    for n, role in (("carla", "head"), ("joao", "member"), ("bia", "member")):
        ok(admin.put(f"/api/labs/{W.lab}/members", json={"user_id": W.ids[n], "role": role}))
    W.p = ok(W.carla.post("/api/research/projects", json={"name": "Filmes de Fe₃O₄", "goal": "magnetismo", "lab_id": W.lab, "start": "2026-03-02",
                                                          "due": "2026-03-20", "team": [{"user_id": W.ids["joao"]}]}), 201)
    return W


def kinds(c):
    return [n["kind"] for n in ok(c.get("/api/notifications"))]


def page(c, title, parent=None, **kw):
    return ok(c.post("/api/entries", json={"title": title, "parent_id": parent, **kw}))["id"]


def test_the_team_sees_the_project_and_nothing_else(w):
    top = w.p["page_id"]
    inside = page(w.joao, "Medida 1", top)
    own = page(w.joao, "Rascunho meu")
    secret = page(w.joao, "Ainda não", top)
    ok(w.joao.put(f"/api/entries/{secret}/access", json={"scope": "private"}))
    sees = {p["id"]: p for p in ok(w.carla.get("/api/notebook/tree"))["pages"]}
    assert inside in sees and own not in sees and secret not in sees
    assert sees[top]["section"] == "shared" and sees[inside]["level"] == "full"  # inside her own page
    assert w.carla.get(f"/api/entries/{secret}").status_code == 404
    mine = {p["id"]: p for p in ok(w.joao.get("/api/notebook/tree"))["pages"]}
    assert mine[top]["level"] == "edit" and mine[own]["section"] == "private" and mine[top]["section"] == "shared"
    # he can still share something private with her
    ok(w.joao.put(f"/api/entries/{own}/access", json={"scope": "private", "people": [{"user_id": w.ids["carla"], "role": "view"}]}))
    assert ok(w.carla.get(f"/api/entries/{own}"))["level"] == "view"
    # the share box says who the team is
    teams = ok(w.joao.get(f"/api/entries/{inside}/access"))["teams"]
    assert [p["username"] for p in teams[0]["people"]] == ["carla", "joao"]
    assert "project.added" in kinds(w.joao)
    # nobody else, not even the server's admin
    for c in (w.bia, w.boss):
        assert ok(c.get("/api/research/projects")) == []
        for url in ("", "/plan", "/simulate", "/plan.csv"):
            assert c.get(f"/api/research/projects/{w.p['id']}{url}").status_code == 404
        assert c.get(f"/api/entries/{inside}").status_code == 404
        assert c.post("/api/research/tasks", json={"title": "x", "project_id": w.p["id"]}).status_code == 404
    # out of the team, out of the pages
    ok(w.carla.put(f"/api/research/projects/{w.p['id']}/team", json=[{"user_id": w.ids["carla"], "role": "lead"}]))
    assert w.joao.get(f"/api/research/projects/{w.p['id']}").status_code == 404
    assert w.joao.get(f"/api/entries/{top}").status_code == 404 and w.joao.get(f"/api/entries/{inside}").status_code == 200  # his own text stays his


def test_team_roles(w):
    pid = w.p["id"]
    url = f"/api/research/projects/{pid}"
    assert w.joao.patch(url, json={"goal": "x"}).status_code == 403
    assert w.joao.put(url + "/team", json=[{"user_id": w.ids["joao"], "role": "lead"}]).status_code == 403
    assert w.carla.put(url + "/team", json=[{"user_id": w.ids["joao"], "role": "member"}]).status_code == 422  # nobody leading
    ok(w.carla.put(url + "/team", json=[{"user_id": w.ids["carla"], "role": "lead"}, {"user_id": w.ids["bia"], "role": "viewer"}]))
    assert ok(w.bia.get(url))["can_edit"] is False
    assert w.bia.post("/api/research/tasks", json={"title": "x", "project_id": pid}).status_code == 403
    t = ok(w.carla.post("/api/research/tasks", json={"title": "Ler", "project_id": pid, "people": [w.ids["bia"]]}), 201)["id"]
    ok(w.bia.patch(f"/api/research/tasks/{t}", json={"status": "done"}))  # who does it ticks it
    assert w.bia.patch(f"/api/research/tasks/{t}", json={"title": "y"}).status_code == 403
    assert w.carla.patch(f"/api/research/tasks/{t}", json={"people": [w.ids["joao"]]}).status_code == 422  # not in the team
    assert w.carla.patch(url, json={"due": "2026-01-01"}).status_code == 422


def test_plan(w):
    pid = w.p["id"]
    rows = [{"key": "F", "title": "Preparação", "kind": "phase"},
            {"key": "A", "title": "Comprar alvo", "days": 3, "best": 2, "worst": 10, "phase": "F"},
            {"key": "B", "title": "Crescer filmes", "days": 5, "after": ["A"], "phase": "F"},
            {"key": "C", "title": "Escrever", "days": 2, "after": ["A II+1"]},
            {"key": "M", "title": "Amostras prontas", "kind": "milestone", "after": ["B", "C"]}]
    url = f"/api/research/projects/{pid}"
    out = ok(w.joao.post(url + "/import", json=rows))
    t = {x["title"]: x for x in out["tasks"]}
    assert t["Comprar alvo"]["calc"]["ef"] == 4 and t["Crescer filmes"]["calc"]["critical"] and not t["Escrever"]["calc"]["critical"]
    assert out["length"] == 9 and out["end"] == "2026-03-12"
    assert t["Preparação"]["calc"]["start"] == "2026-03-02" and t["Preparação"]["calc"]["end"] == "2026-03-12"
    assert {(k["kind"], k["lag"]) for k in out["links"]} == {("FS", 0), ("SS", 1)}
    sim = ok(w.joao.get(url + "/simulate"))
    assert sim["chance"] > 0.95 and len(sim["often"]) == 4
    a, b, c, m, f = (t[n]["id"] for n in ("Comprar alvo", "Crescer filmes", "Escrever", "Amostras prontas", "Preparação"))
    # no loops, no links to phases, estimates in order
    assert w.joao.put(url + "/links", json={"before_id": b, "after_id": a}).status_code == 409
    assert len(ok(w.joao.get(url + "/plan"))["links"]) == 4
    assert w.joao.put(url + "/links", json={"before_id": f, "after_id": c}).status_code == 422
    assert w.joao.patch(f"/api/research/tasks/{a}", json={"best": 5}).status_code == 422
    assert w.joao.patch(f"/api/research/tasks/{f}", json={"kind": "task"}).status_code == 422
    assert w.joao.patch(f"/api/research/tasks/{f}", json={"parent_id": f}).status_code == 422
    # baseline, then a delay
    ok(w.joao.put(url + "/baseline"))
    out = ok(w.joao.patch(f"/api/research/tasks/{b}?plan=1", json={"days": 8}))
    assert out["end"] == "2026-03-17" and out["baseline"]["end"] == "2026-03-12"
    assert next(x for x in out["tasks"] if x["id"] == b)["base"] == ["2026-03-06", "2026-03-12"]
    # settings: Saturdays too, a holiday, a custom field
    s = out["settings"]
    s.update(weekdays=[0, 1, 2, 3, 4, 5], holidays=["2026-03-03"], fields=[{"id": "x1", "name": "Risco", "type": "select", "options": ["alto", "baixo"]}])
    assert ok(w.joao.put(url + "/settings", json=s))["end"] == "2026-03-16"
    ok(w.joao.patch(f"/api/research/tasks/{a}", json={"custom": {"x1": "alto"}, "title": "=1+1"}))
    csv = w.joao.get(url + "/plan.csv").text
    assert "Risco" in csv and "'=1+1" in csv and "2 SS+1" in csv
    # order and place in the diagram
    order = [{"id": i} for i in (m, c, a, b)] + [{"id": f}]
    assert [x["id"] for x in ok(w.joao.put(url + "/order", json=order))["tasks"]] == [m, c, a, b, f]
    assert w.joao.put(url + "/order", json=order[1:]).status_code == 409
    assert next(x for x in ok(w.joao.put(url + "/positions", json={"spots": {a: [10, 20]}}))["tasks"] if x["id"] == a)["x"] == 10
    # deleting takes its links along
    out = ok(w.joao.delete(f"/api/research/tasks/{a}"))
    assert len(out["tasks"]) == 4 and all(a not in (k["before_id"], k["after_id"]) for k in out["links"])
    for bad in ([{"key": "A", "title": "x", "after": ["Z"]}], [{"key": "A", "title": "x", "after": ["B"]}, {"key": "B", "title": "y", "after": ["A"]}],
                [{"key": "A", "title": "x"}, {"key": "a", "title": "y"}], []):
        assert w.joao.post(url + "/import", json=bad).status_code == 422
    assert len(ok(w.joao.get(url + "/plan"))["tasks"]) == 4


def test_done_started_and_progress_agree(w):
    pid = w.p["id"]
    t = ok(w.joao.post("/api/research/tasks", json={"title": "Medir", "project_id": pid, "days": 2}))["id"]
    up = lambda **kw: ok(w.joao.patch(f"/api/research/tasks/{t}", json=kw))  # noqa: E731
    x = up(progress=30)
    assert x["status"] == "doing" and x["started"]
    x = up(status="done")
    assert x["progress"] == 100 and x["finished"]
    x = up(status="doing")
    assert x["finished"] is None and x["progress"] == 90
    x = up(status="todo")
    assert x["started"] is None
    assert w.joao.patch(f"/api/research/tasks/{t}", json={"started": "2026-03-05", "finished": "2026-03-03"}).status_code == 422


def test_pages_linked_to_a_step(w):
    secret = page(w.joao, "Segredo da etapa")
    seen = page(w.joao, "Aberta", w.p["page_id"])
    t = ok(w.joao.post("/api/research/tasks", json={"title": "Medir", "project_id": w.p["id"], "pages": [secret, seen]}))
    assert {p["title"] for p in t["pages"]} == {"Segredo da etapa", "Aberta"}
    hers = ok(w.carla.get(f"/api/research/projects/{w.p['id']}/plan"))
    assert "Segredo" not in str(hers) and hers["tasks"][0]["hidden_pages"] == 1
    # saving the list she sees doesn't drop the page she can't see
    ok(w.carla.patch(f"/api/research/tasks/{t['id']}", json={"pages": []}))
    assert [p["id"] for p in ok(w.joao.get(f"/api/research/tasks/{t['id']}"))["pages"]] == [secret]
    assert w.carla.post("/api/research/tasks", json={"title": "x", "project_id": w.p["id"], "pages": [secret]}).status_code == 404
    assert [x["id"] for x in ok(w.joao.get(f"/api/research/pages/{secret}/tasks"))] == [t["id"]]
    assert w.carla.get(f"/api/research/pages/{secret}/tasks").status_code == 404


def test_advising(w):
    # the head of the laboratory registers her member directly; anyone else has to be accepted
    m = ok(w.carla.post("/api/research/mentorships", json={"person_id": w.ids["joao"], "level": "phd"}), 201)
    assert m["status"] == "active" and "mentorship.added" in kinds(w.joao)
    assert w.carla.post("/api/research/mentorships", json={"person_id": w.ids["joao"]}).status_code == 409
    ask = ok(w.bia.post("/api/research/mentorships", json={"person_id": w.ids["joao"]}), 201)
    assert ask["status"] == "pending" and w.bia.post(f"/api/research/mentorships/{ask['id']}/accept").status_code == 409
    assert w.bia.post("/api/research/deadlines", json={"student_id": w.ids["joao"], "date": "2027-01-01"}).status_code == 403
    assert w.bia.post("/api/research/tasks", json={"title": "x", "mentorship_id": ask["id"]}).status_code == 404
    # it opens no page
    own = page(w.joao, "Diário")
    assert w.carla.get(f"/api/entries/{own}").status_code == 404
    url = f"/api/research/mentorships/{m['id']}"
    d = ok(w.carla.post("/api/research/deadlines", json={"student_id": w.ids["joao"], "kind": "qualifying", "date": "2027-05-01"}), 201)
    meet = ok(w.carla.post(url + "/meetings", json={"at": (datetime.now(UTC) + timedelta(days=2)).isoformat(), "notes": "pauta"}), 201)
    t = ok(w.carla.post("/api/research/tasks", json={"title": "Refazer a Fig. 2", "mentorship_id": m["id"], "meeting_id": meet["id"],
                                                     "people": [w.ids["joao"]], "due": "2026-01-01"}), 201)
    full = ok(w.joao.get(url))
    assert full["deadlines"][0]["id"] == d["id"] and full["tasks"][0]["title"] == "Refazer a Fig. 2" and full["tasks"][0]["late"]
    glance = next(x for x in ok(w.carla.get("/api/research/mentorships")) if x["id"] == m["id"])
    assert glance["open"] == glance["late"] == 1 and glance["deadline"]["kind"] == "qualifying" and glance["next_meeting"]
    assert "Diário" not in str(ok(w.carla.get(url)))
    for c in (w.bia, w.boss):
        assert c.get(url).status_code == 404 and c.get(f"/api/research/tasks/{t['id']}").status_code == 404
        assert c.put(f"/api/research/deadlines/{d['id']}", json={"date": "2027-01-01"}).status_code == 404
    # the calendar has all of it, as all-day items
    ag = ok(w.joao.get("/api/calsync/agenda", params={"start": "2027-04-28T00:00:00Z", "end": "2027-05-05T00:00:00Z"}))
    assert [(x["kind"], x["all_day"], x["title"]) for x in ag] == [("deadline", True, "Qualificação")]
    ok(w.joao.post(url + "/end"))
    assert w.carla.post("/api/research/deadlines", json={"student_id": w.ids["joao"], "date": "2027-01-01"}).status_code == 403


def test_review(w):
    e = page(w.joao, "Capítulo 1")
    r = ok(w.joao.post(f"/api/research/pages/{e}/review", json={"reviewer_id": w.ids["carla"], "message": "pode ler?"}), 201)
    assert ok(w.carla.get(f"/api/entries/{e}"))["level"] == "view" and w.bia.get(f"/api/entries/{e}").status_code == 404
    assert "review.asked" in kinds(w.carla)
    assert w.bia.post(f"/api/research/reviews/{r['id']}/decide", json={"status": "approved"}).status_code == 404
    assert w.carla.post(f"/api/research/reviews/{r['id']}/decide", json={"status": "changes"}).status_code == 422
    ok(w.carla.post(f"/api/research/reviews/{r['id']}/decide", json={"status": "changes", "reply": "falta a introdução"}))
    assert ok(w.joao.get("/api/home"))["returned"][0]["reply"] == "falta a introdução"
    ok(w.joao.delete(f"/api/research/reviews/{r['id']}"), 204)  # taken back: she no longer opens it
    assert w.carla.get(f"/api/entries/{e}").status_code == 404
    # someone who may only edit the page can't pass it on to a third person
    top = w.p["page_id"]
    assert w.joao.post(f"/api/research/pages/{top}/review", json={"reviewer_id": w.ids["bia"]}).status_code == 403


def test_calendar_feed_and_reminders(app, w):
    from quanta.research.reminders import run

    ok(w.carla.post(f"/api/research/projects/{w.p['id']}/import", json=[{"key": "A", "title": "Medir", "days": 5}]))
    plan = ok(w.carla.get(f"/api/research/projects/{w.p['id']}/plan"))
    ok(w.carla.patch(f"/api/research/tasks/{plan['tasks'][0]['id']}", json={"people": [w.ids["joao"]], "not_before": date.today().isoformat()}))
    ok(w.carla.patch(f"/api/research/projects/{w.p['id']}", json={"due": (date.today() + timedelta(days=60)).isoformat()}))
    with app.state.sessionmaker() as db:
        from quanta.core.models import User
        from quanta.equipment.ical import build_ics
        from quanta.research.agenda import items

        joao = db.get(User, w.ids["joao"])
        now = datetime.now(UTC)
        its = items(db, joao, app.state.settings, now - timedelta(days=90), now + timedelta(days=400))
        assert {k.split("-")[1] for k in its} == {"task", "project"}
        text = build_ics([], joao, app.state.settings, "h", research=its.items())
        assert "DTSTART;VALUE=DATE:" in text and "SUMMARY:Medir" in text
        ok(w.joao.post("/api/research/deadlines", json={"kind": "defense", "date": (date.today() + timedelta(days=20)).isoformat()}))
        n = run(db, date.today())
        assert n >= 1 and run(db, date.today()) == 0  # each one once
        assert run(db, date.today() + timedelta(days=14)) >= 1  # the next stage
    assert "deadline_soon" in kinds(w.joao)


def test_the_report_of_the_project(w):
    import io

    from pypdf import PdfReader

    pid, top = w.p["id"], w.p["page_id"]
    phase = ok(w.carla.post("/api/research/tasks?plan=true", json={"project_id": pid, "title": "Preparação", "kind": "phase"}))["task_id"]
    for n, title in enumerate(("Crescer os filmes de Fe₃O₄ por sputtering em substratos de MgO", "Medir no SQUID")):
        t = ok(w.carla.post("/api/research/tasks?plan=true", json={"project_id": pid, "title": title, "days": 5, "parent_id": phase}))["task_id"]
        if n == 0:
            ok(w.carla.patch(f"/api/research/tasks/{t}", json={"status": "done", "people": [w.ids["joao"]]}))
    ok(w.carla.post("/api/research/tasks?plan=true", json={"project_id": pid, "title": "Artigo enviado", "kind": "milestone"}))
    page(w.joao, "Medida do filme 3", top)
    secret = page(w.joao, "Segredo meu", top)
    ok(w.joao.put(f"/api/entries/{secret}/access", json={"scope": "private"}))
    inside = page(w.joao, "Dentro do segredo", secret)
    assert inside
    url = f"/api/research/projects/{pid}/report.pdf"
    r = w.joao.post(url, json={"to": "FAPES", "process": "12/2026", "results": "Tc = 118 K → ótimo 🎉\n\nε ≈ 3 μm", "pages": True, "funds": True})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages)
    for x in ("FAPES", "12/2026", "Resultados", "118 K", "Cronograma", "Preparação", "concluída", "Artigo enviado", "Medida do filme 3"):
        assert x in text, x
    assert "Segredo" not in text and "segredo" not in text and "Dificuldades" not in text
    assert w.bia.post(url, json={}).status_code == 404 and w.joao.post(url, json={"since": "2026-03-02", "until": "2026-03-01"}).status_code == 422

    g = ok(w.carla.post("/api/team/grants", json={"lab_id": w.lab, "name": "Universal", "agency": "CNPq", "number": "77", "project_id": pid, "budgets": {"material": 1000}}))
    assert g["project_id"] == pid
    text = lambda c, **kw: "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(c.post(url, json=kw).content)).pages)  # noqa: E731
    assert "R$ 1.000,00" in text(w.carla, funds=True) and "Universal" not in text(w.carla) and "Universal" not in text(w.joao, funds=True)
    import os
    if os.environ.get("SHOW"):
        open(os.environ["SHOW"], "wb").write(w.carla.post(url, json={"to": "FAPES", "process": "12/2026", "since": "2026-03-02", "done": "Crescemos 12 filmes.", "results": "Tc = 118 K → ótimo 🎉\n\nε ≈ 3 μm", "pages": True, "funds": True}).content)

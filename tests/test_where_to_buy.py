"""The cheapest combination of stores with freight, and the prices the laboratory already knows."""

import itertools
import random

from quanta.budgets import calc


def cost(items, chosen):
    by = {i["id"]: i for i in items}
    freight = {}
    for i in items:
        for s in i["offers"]:
            freight[s] = max(freight.get(s, 0), i["freight"].get(s) or 0)
    return sum(by[i]["offers"][s] for i, s in chosen) + sum(freight[s] for s in {s for _, s in chosen})


def test_the_best_combination():
    items = [{"id": 1, "offers": {"a": 10, "b": 12}, "freight": {"a": 20, "b": 5}}, {"id": 2, "offers": {"a": 30, "b": 31}, "freight": {}}]
    assert calc.best_buy(items) == [(1, "b"), (2, "b")]  # dearer things, one small freight
    assert calc.best_buy([]) == [] and calc.best_buy([{"id": 1, "offers": {}, "freight": {}}]) == []
    r = random.Random(3)
    for _ in range(60):
        items = [{"id": n, "offers": (o := {s: r.randint(5, 60) for s in r.sample("abcd", r.randint(1, 4))}), "freight": {s: r.choice((0, 8, 25)) for s in o}} for n in range(4)]
        best = min(cost(items, list(zip(range(4), p, strict=True))) for p in itertools.product(*(i["offers"] for i in items)))
        assert cost(items, calc.best_buy(items)) == best
        assert cost(items, calc.best_buy(items, cap=0)) >= best


def test_freight_and_history(admin, member):
    lab = admin.post("/api/labs", json={"name": "Física", "code": "LF"}).json()["id"]
    day = None
    for title in ("Antigo", "Novo"):
        b = admin.post("/api/budgets", json={"lab_id": lab, "title": title}).json()
        day = b["created_at"][:10]
        b = admin.post(f"/api/budgets/{b['id']}/items", json={"text": "2 un Béquer 250 mL\n1 un Agitador magnético"}).json()
        for i, offers in zip(b["items"], ((("A", 10, 20), ("B", 12, 5)), (("A", 30, None), ("B", 31, None))), strict=True):
            for who, price, freight in offers:
                data = {"kind": "site", "supplier": who, "price": price, "day": day, "url": "https://x.com/1"} | ({} if freight is None else {"freight": freight})
                r = admin.post(f"/api/budgets/items/{i['id']}/prices", data=data)
                assert r.status_code == 201
    out = r.json()
    assert [(s["supplier"], s["goods"], s["freight"]) for s in out["buy"]["stores"]] == [("B", 55, 5)] and out["buy"]["total"] == 60 and out["buy"]["unknown"] == 0
    p = out["items"][0]["prices"][1]["id"]
    out = admin.put(f"/api/budgets/prices/{p}", json={"freight": None}).json()
    assert out["items"][0]["prices"][1]["freight"] is None and out["buy"]["unknown"] == 1
    assert admin.put(f"/api/budgets/prices/{p}", json={"reason": "x"}).json()["items"][0]["prices"][1]["freight"] is None
    assert admin.put(f"/api/budgets/prices/{p}", json={"freight": 0}).json()["items"][0]["prices"][1]["freight"] == 0

    i = out["items"][0]["id"]
    had = admin.get(f"/api/budgets/items/{i}/before").json()
    assert sorted(x["price"] for x in had) == [10, 12] and {x["where"] for x in had} == {"Antigo"}
    assert member.get(f"/api/budgets/items/{i}/before").status_code == 404
    assert admin.get(f"/api/budgets/{out['id']}/paper/send.pdf").status_code == 200

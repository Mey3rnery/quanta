from test_chat import people, send  # noqa: F401


def test_what_the_phone_rings(people):
    bia, caio, ids = people["bia"], people["caio"], people["ids"]
    g = bia.post("/api/chat/groups", json={"title": "Grupo", "member_ids": [ids["caio"]]}).json()
    d = bia.post("/api/chat/direct", json={"user_id": ids["caio"]}).json()
    send(bia, d["id"], "antiga")

    def ring(**kw):
        return caio.get("/api/notifications/phone", params=kw).json()

    first = ring()  # the first time only learns where to start
    assert first["items"] == first["chats"] == [] and first["last_message"] > 0
    since = {"after": first["last"], "after_message": first["last_message"]}
    assert ring(**since)["chats"] == []
    send(bia, d["id"], "o resultado é segredo")
    send(bia, g["id"], "@caio vem aqui")
    r = ring(**since)
    assert [(c["title"], c["link"]) for c in r["chats"]] == [("bia", f"/chat/{d['id']}")]  # the group rings as a mention, once
    assert len(r["items"]) == 1 and r["items"][0]["text"] == "Grupo" and r["items"][0]["link"].startswith(f"/chat/{g['id']}?at=")
    assert "segredo" not in str(r) and "vem aqui" not in str(r)
    again = ring(after=r["last"], after_message=r["last_message"])
    assert again["items"] == again["chats"] == []
    assert bia.get("/api/notifications/phone", params=since).json()["chats"] == []

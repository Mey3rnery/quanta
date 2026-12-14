import io

import pytest
from conftest import login_as
from pypdf import PdfReader, PdfWriter


def pdf_bytes(pages=2) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=612, height=792)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


@pytest.fixture
def shared(app, admin):
    bia, caio, duda = (login_as(app, admin, n, "member") for n in ("bia", "caio", "duda"))
    conv = bia.post("/api/chat/direct", json={"user_id": caio.get("/api/auth/me").json()["id"]}).json()
    m = bia.post(f"/api/chat/conversations/{conv['id']}/messages", data={"body": "artigo"},
                 files=[("files", ("artigo.pdf", io.BytesIO(pdf_bytes()), "application/pdf"))]).json()
    return {"bia": bia, "caio": caio, "duda": duda, "att": m["attachments"][0]["id"]}


def test_annotate_reply_permissions_and_export(shared):
    bia, caio, duda, att = shared["bia"], shared["caio"], shared["duda"], shared["att"]
    url = f"/api/chat/attachments/{att}/annotations"
    hl = bia.post(url, json={"page": 1, "kind": "highlight", "data": {"x": 0.1, "y": 0.2, "w": 0.5, "h": 0.03},
                             "body": "Esta equação está errada?"}).json()
    box = caio.post(url, json={"page": 2, "kind": "rect", "color": "#E03131", "data": {"x": 0.2, "y": 0.5, "w": 0.3, "h": 0.2}}).json()
    ink = caio.post(url, json={"page": 1, "kind": "ink", "color": "#1971c2",
                               "data": {"points": [[0.1, 0.6], [0.2, 0.65], [0.3, 0.6]], "width": 3}}).json()
    note = bia.post(url, json={"page": 2, "kind": "note", "data": {"x": 0.9, "y": 0.1}, "body": "Citar Néel 1948"}).json()
    reply = caio.post(url, json={"page": 1, "kind": "reply", "parent_id": note["id"], "body": "Concordo"}).json()
    assert reply["page"] == 2  # replies live on the parent's page
    assert box["color"] == "#e03131" and ink["data"]["width"] == 3.0

    # validation
    assert bia.post(url, json={"page": 1, "kind": "highlight", "data": {"x": 3, "y": 0, "w": 1, "h": 1}}).status_code == 422
    assert bia.post(url, json={"page": 1, "kind": "note", "data": {"x": 0.5, "y": 0.5}}).status_code == 422  # empty note
    assert bia.post(url, json={"page": 1, "kind": "laser", "data": {}}).status_code == 422
    assert bia.post(url, json={"page": 1, "kind": "rect", "color": "red", "data": {"x": 0, "y": 0, "w": .1, "h": .1}}).status_code == 422
    # only members of the conversation; only authors change their own
    assert duda.get(url).status_code == 404
    assert caio.patch(f"/api/chat/annotations/{hl['id']}", json={"body": "hack"}).status_code == 403
    assert bia.patch(f"/api/chat/annotations/{hl['id']}", json={"body": "Sinal trocado na eq. 3"}).json()["body"] == "Sinal trocado na eq. 3"

    listed = caio.get(url).json()
    assert [a["kind"] for a in listed] == ["highlight", "rect", "ink", "note", "reply"]
    assert [a["mine"] for a in listed] == [False, True, True, False, True]

    # exported PDF has standard annotations with authors and texts
    r = bia.get(f"/api/chat/attachments/{att}/annotated.pdf")
    assert r.headers["content-type"] == "application/pdf" and "anotado" in r.headers["content-disposition"]
    reader = PdfReader(io.BytesIO(r.content))
    p1 = [a.get_object() for a in reader.pages[0]["/Annots"]]
    p2 = [a.get_object() for a in reader.pages[1]["/Annots"]]
    assert sorted(a["/Subtype"] for a in p1) == ["/Highlight", "/Ink"]
    assert sorted(a["/Subtype"] for a in p2) == ["/Square", "/Text"]
    hl_pdf = next(a for a in p1 if a["/Subtype"] == "/Highlight")
    assert hl_pdf["/T"] == "bia" and hl_pdf["/Contents"] == "Sinal trocado na eq. 3"
    # top-left fractions → PDF points (origin bottom-left): y=0.2 of 792 pt → 633.6
    assert abs(float(hl_pdf["/Rect"][3]) - 633.6) < 0.01 and abs(float(hl_pdf["/Rect"][0]) - 61.2) < 0.01
    sticky = next(a for a in p2 if a["/Subtype"] == "/Text")
    assert "Citar Néel 1948" in sticky["/Contents"] and "caio: Concordo" in sticky["/Contents"]

    # deleting a note removes its replies
    assert bia.delete(f"/api/chat/annotations/{note['id']}").status_code == 204
    assert [a["kind"] for a in caio.get(url).json()] == ["highlight", "rect", "ink"]


def test_annotations_only_for_pdfs(app, admin, shared):
    bia = shared["bia"]
    conv_id = bia.get("/api/chat/conversations").json()[0]["id"]
    m = bia.post(f"/api/chat/conversations/{conv_id}/messages", data={"body": "x"},
                 files=[("files", ("dados.csv", io.BytesIO(b"a,b\n1,2"), "text/csv"))]).json()
    assert bia.get(f"/api/chat/attachments/{m['attachments'][0]['id']}/annotations").status_code == 415

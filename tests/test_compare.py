import json

from quanta.notebook.compare import _both, _formulas, looks


def test_words_are_marked_and_the_formatting_survives():
    a, b = _both("# Medir **a 2 K** com $R_H$", "# Medir **a 4 K** com $R_x$ hoje")
    assert a == "<h1>Medir <strong>a <del>2</del> K</strong> com <span class=\"math inline\">R_{\\textcolor{#e03131}{H}}</span></h1>\n"
    assert b == "<h1>Medir <strong>a <ins>4</ins> K</strong> com <span class=\"math inline\">R_{\\textcolor{#2b8a3e}{x}}</span> <ins>hoje</ins></h1>\n"
    # the shape of lists, tables and code is kept
    a, b = _both("- [ ] limpar\n- medir", "- [x] limpar\n- medir\n- pesar")
    assert b.count("<li") == 3 and "checked" in b and "<ins>pesar</ins>" in b and "<del>" not in a
    _, b = _both("| T | R |\n|---|---|\n| 2 | 5 |", "| T | R |\n|---|---|\n| 2 | 6 |\n| 3 | 7 |")
    assert b.count("<tr>") == 3 and "<ins>6</ins>" in b and "<ins>7</ins>" in b
    _, b = _both("```python\nx = 1\n```", "```python\nx = <b>\n```")
    assert "<pre>" in b and "<ins>&lt;b&gt;</ins>" in b
    _, b = _both("oi", "oi <script>x</script>")
    assert "<script" not in b


def test_only_what_changed_in_a_formula_is_marked():
    a, b = _formulas(r"P = 10^{-6}\,\hbar", r"P = 10^{-7}\,\hbar")
    assert a == r"P = 10^{-{\textcolor{#e03131}{6}}}\,\hbar" and b == r"P = 10^{-{\textcolor{#2b8a3e}{7}}}\,\hbar"
    assert _formulas(r"\begin{matrix}a\end{matrix}", r"\begin{matrix}b\end{matrix}") is None  # marked as a whole
    assert _formulas("x", r"\frac{a}{b}") is None


def test_changes_of_look_are_told():
    text = lambda s="Ar", **st: [{"type": "text", "text": s, "styles": st}]  # noqa: E731
    par = lambda i, c, kids=(), **p: {"id": i, "type": "paragraph", "props": {"textColor": "default", **p}, "content": c, "children": list(kids)}  # noqa: E731
    old = [par("1", text()), par("2", text("fica")), par("3", text("muda")), par("4", text("coluna"))]
    new = [par("1", text(textColor="red"), backgroundColor="blue"), par("2", text("fica")), par("3", text("mudou"), textColor="red"),
           {"id": "l", "type": "columnList", "children": [{"id": "c", "type": "column", "children": [par("4", text("coluna"))]}]}]
    assert [(x["text"], [(c["what"], c["new"]) for c in x["changes"]]) for x in looks(old, new)] == [
        ("Ar", [("backgroundColor", "blue"), ("textColor", "Ar")]), ("coluna", [("place", "column")])]


def test_the_text_of_an_annotated_pdf_is_found(admin):
    b = [{"id": "s", "type": "sketch", "props": {"bg": "/x", "words": "supercondutividade em cupratos"}, "children": []}]
    e = admin.post("/api/entries", json={"title": "Artigo", "body": "✏️ Desenho à mão", "blocks": json.dumps(b)}).json()["id"]
    assert [x["id"] for x in admin.get("/api/entries?q=cupratos").json()] == [e]


def test_compare_revisions(admin):
    up = lambda text: admin.post("/api/notebook-files", files={"file": ("folha.json", text.encode(), "application/json")}).json()  # noqa: E731
    pen = lambda d: json.dumps([{"c": "#000", "s": 2, "a": 0.4, "d": d}])  # noqa: E731
    sketch = lambda i, ink: {"id": i, "type": "sketch", "props": {"ink": ink, "height": 340, "paper": "dots"}, "children": []}  # noqa: E731
    body = "Um parágrafo igual\n\nMedimos a 2 K o filme\n\n✏️ Desenho à mão\n\nSai daqui"
    e = admin.post("/api/entries", json={"title": "A", "body": body, "blocks": json.dumps([sketch("k", pen("1 1 1"))])}).json()["id"]
    body = "Um parágrafo igual\n\n✏️ Desenho à mão\n\nMedimos a 4 K o filme\n\n✏️ Desenho à mão"
    admin.put(f"/api/entries/{e}", json={"title": "B", "body": body, "blocks": json.dumps([sketch("n", pen("5 5 5")), sketch("k", pen("2 2 2"))])})
    r = admin.get(f"/api/entries/{e}/compare/1/2").json()
    assert [x["kind"] for x in r["rows"]] == ["same", "added", "changed", "changed", "removed"]
    assert "<ins>4</ins>" in r["rows"][2]["right"]["html"] and r["rows"][3]["left"]["drawing"]["id"] == "k"
    assert r["old"]["title"] == "A" and r["new"]["title"] == "B"
    assert admin.get(f"/api/entries/{e}/compare/1/9").status_code == 404

    # handwriting notebook: a sheet that became a file is still the same sheet; the clean one at the end doesn't count
    f = up(pen("1 1 1"))
    sheet = lambda i, **p: {"id": i, "type": "sheet", "props": {"paper": "ruled", **p}, "children": []}  # noqa: E731
    b = admin.post("/api/entries", json={"title": "C", "body": "x", "blocks": json.dumps([sheet("1", ink=pen("1 1 1")), sheet("2")])}).json()["id"]
    admin.put(f"/api/entries/{b}", json={"title": "C", "body": "x", "blocks": json.dumps(
        [sheet("1", src=f["url"], sha=f["sha256"]), sheet("2", ink=pen("3 3 3")), sheet("3")])})
    rows = admin.get(f"/api/entries/{b}/compare/1/2").json()["rows"]
    assert [x["kind"] for x in rows] == ["same", "added"] and rows[0]["left"]["drawing"]["ink"] == pen("1 1 1")

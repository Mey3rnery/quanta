"""What changed between two revisions of a page, block by block, ready to be shown side by side.

Text is compared in its Markdown copy (the same one used for search and export), drawings stroke by stroke in the browser."""

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy.orm import Session

from . import storage
from .models import NotebookFile, Revision
from .render import _md, latex_delimiters_to_dollars, render_markdown

# what the block editor writes in the Markdown copy in place of a drawing (`ink.block` in the interface's locales)
DRAWING = ("✏️ Desenho à mão", "✏️ Handwriting")
_FILE = re.compile(r"/api/notebook-files/(\d+)/([0-9a-f]{16})/")


def notebook_file(db: Session, url: str) -> NotebookFile | None:
    """A file put in a page by the editor: its address is what gives access to it."""
    m = _FILE.match(url or "")
    f = db.get(NotebookFile, int(m.group(1))) if m else None
    return f if f and f.sha256.startswith(m.group(2)) else None


def stored(db: Session, folder: Path, url: str) -> bytes | None:
    f = notebook_file(db, url)
    p = f and storage.path_for(folder, f.sha256)
    return p.read_bytes() if p and p.exists() else None


def blocks_of(rev: Revision) -> list[dict]:
    return json.loads(rev.blocks) if rev.blocks else []


def is_book(blocks: list[dict]) -> bool:
    """A handwriting notebook (frontend/src/ink/book.ts): sheets instead of text."""
    return bool(blocks) and blocks[0].get("type") == "sheet"


def sketches(blocks: list[dict]) -> list[dict]:
    """The drawing blocks of a text page, in order."""
    out = []
    for b in blocks:
        if b.get("type") == "sketch":
            out.append(b)
        out += sketches(b.get("children") or [])
    return out


# ---------------------------------------------------------------- the pieces of a page


@dataclass
class Piece:
    text: str = ""  # Markdown
    drawing: dict | None = None

    @property
    def key(self) -> tuple:
        d = self.drawing
        return ("d", d["ink"], d["paper"], d["bg"], d["title"], *d["links"]) if d else ("t", self.text.strip())


def _drawing(db: Session, folder: Path, b: dict) -> Piece:
    p = b.get("props") or {}
    ink = p.get("ink") or (stored(db, folder, p.get("src", "")) or b"").decode("utf-8", "replace")
    return Piece(drawing={"id": str(b.get("id", "")), "ink": ink, "paper": p.get("paper", "ruled"), "bg": p.get("bg", ""),
                          "height": 1131 if b.get("type") == "sheet" else p.get("height") or 340, "title": p.get("title", ""),
                          "missing": bool(p.get("src")) and not ink, "links": [str(c.get("label", "")) for c in p.get("links") or []]})


def pieces(db: Session, folder: Path, rev: Revision) -> list[Piece]:
    blocks = blocks_of(rev)
    if is_book(blocks):
        sheets = [_drawing(db, folder, b) for b in blocks]
        return [s for s in sheets if any(s.drawing[k] for k in ("ink", "bg", "title", "links", "missing"))]
    waiting = [_drawing(db, folder, b) for b in sketches(blocks)]
    source = latex_delimiters_to_dollars(rev.body)
    lines, out = source.splitlines(keepends=True), []
    for t in _md.parse(source):
        if t.level or not t.map:
            continue
        text = "".join(lines[slice(*t.map)]).strip("\n")
        out.append(waiting.pop(0) if waiting and text.strip() in DRAWING else Piece(text))
    return out + waiting


# ---------------------------------------------------------------- pairing and marking


# formulas, code, links and pictures are one word: half of a formula cannot be marked
_WORD = re.compile(r"\$\$.+?\$\$|\$[^$\n]+\$|`[^`\n]+`|!?\[[^\]\n]*\]\([^)\n]*\)|\\.|\s+|\*+|~~|\||[^\s*~|$`\[\\]+|.", re.S)
# what gives a line its shape (list, heading, table rule…) is never marked
_SHAPE = re.compile(r"^(?:[ \t]*(?:(?:[-*+]|\d+[.)]|#{1,6}|>)[ \t]+)+(?:\[[ xX]\][ \t]+)?|```.*$|~~~.*$|[ \t]*\|?[ \t:|-]*-{3,}[ \t:|-]*$)", re.M)
_OPEN, _CLOSE = "", ""


def _words(text: str) -> list[tuple[str, bool]]:
    """(word, can it be marked)"""
    out, at = [], 0
    for m in _SHAPE.finditer(text):
        out += _plain(text[at:m.start()])
        if m.group():
            out.append((m.group(), False))
        at = m.end()
    return out + _plain(text[at:])


def _plain(text: str) -> list[tuple[str, bool]]:
    return [(w, not w.isspace() and w.strip("*") != "" and w not in ("~~", "|")) for w in _WORD.findall(text)]


def _marked(words: list[tuple[str, bool]], changed: list[bool], tag: str) -> str:
    out = "".join(f"{_OPEN}{w}{_CLOSE}" if c and can else w for (w, can), c in zip(words, changed))
    out = re.sub(f"{_CLOSE}( +){_OPEN}", r"\1", out)  # words in a row make one mark
    return render_markdown(out).replace(_OPEN, f"<{tag}>").replace(_CLOSE, f"</{tag}>")


# the pieces of a formula that can get a color each; braces, ^, _ and the commands that shape it cannot
_TEX = re.compile(r"\\[a-zA-Z]+\s*|\\.|\d+(?:[.,]\d+)*|\s+|.", re.S)
_TEX_ATOM = re.compile(r"\d[\d.,]*|[A-Za-z=+\-*/<>,;:!']|\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|pi|rho|"
                       r"sigma|tau|upsilon|phi|varphi|chi|psi|omega|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega|hbar|infty|"
                       r"times|cdot|pm|mp|approx|leq|geq|neq|propto|partial|nabla|sum|int|to|rightarrow)\s*")
_TEX_WHOLE = re.compile(r"\\(begin|left|right|middle|big|Big|bigg|Bigg|text|mathrm|operatorname|unit|tag|label|color|hspace|not|rule)")


def _formulas(a: str, b: str) -> tuple[str, str] | None:
    """Two versions of a formula with only what changed in color, or None when it can't be told apart safely."""
    if _TEX_WHOLE.search(a + b):
        return None
    x, y = _TEX.findall(a), _TEX.findall(b)
    out = []
    same = SequenceMatcher(None, x, y, autojunk=False)
    if same.ratio() < 0.4:
        return None
    for toks, color, side in ((x, "#e03131", 0), (y, "#2b8a3e", 1)):
        new, done = [], 0
        for op in same.get_opcodes():
            part = toks[op[1 + 2 * side]:op[2 + 2 * side]]
            if op[0] == "equal":
                new += part
                continue
            for t in part:
                atom = _TEX_ATOM.fullmatch(t)
                done += bool(atom)
                new.append(f"{{\\textcolor{{{color}}}{{{t.strip()}}}}}" if atom else t)
        out.append(("".join(new), done))
    return (out[0][0], out[1][0]) if out[0][1] or out[1][1] else None


def _both(a: str, b: str) -> tuple[str, str]:
    """The two versions of a piece of text as HTML, with what left in <del> and what came in <ins>."""
    a, b = (re.sub(f"[{_OPEN}{_CLOSE}]", "", s) for s in (a, b))
    left, right = _words(a), _words(b)
    gone, new = [True] * len(left), [True] * len(right)
    for i, j, n in SequenceMatcher(None, [w for w, _ in left], [w for w, _ in right], autojunk=False).get_matching_blocks():
        gone[i:i + n] = new[j:j + n] = [False] * n
    # a formula and what it became: only the part that changed is marked
    mine = [[k for k, (w, _) in enumerate(words) if changed[k] and w.startswith("$")] for words, changed in ((left, gone), (right, new))]
    if len(mine[0]) == len(mine[1]):
        for i, j in zip(*mine):
            x, y = left[i][0], right[j][0]
            edge = "$$" if x.startswith("$$") else "$"
            if y.startswith("$$") == (edge == "$$") and (pair := _formulas(x.strip("$"), y.strip("$"))):
                left[i], right[j] = (edge + pair[0] + edge, True), (edge + pair[1] + edge, True)
                gone[i] = new[j] = False
    return _marked(left, gone, "del"), _marked(right, new, "ins")


def _alike(a: Piece, b: Piece) -> float:
    if a.drawing or b.drawing:
        return float(bool(a.drawing and b.drawing and a.drawing["id"] == b.drawing["id"]))
    x, y = a.text.split(), b.text.split()
    return SequenceMatcher(None, x, y, autojunk=False).ratio() if len(x) * len(y) < 4_000_000 else 0.5


def _pair(a: list[Piece], b: list[Piece]) -> list[tuple[Piece | None, Piece | None]]:
    """Puts side by side the pieces that are versions of the same one, keeping the order."""
    if len(a) * len(b) > 2500:  # nearly everything was rewritten
        return [(x, None) for x in a] + [(None, y) for y in b]
    score = [[_alike(x, y) for y in b] for x in a]
    best = [[0.0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            pair = score[i][j] + best[i + 1][j + 1] if score[i][j] >= 0.3 else 0
            best[i][j] = max(pair, best[i + 1][j], best[i][j + 1])
    out, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        if score[i][j] >= 0.3 and best[i][j] == score[i][j] + best[i + 1][j + 1]:
            out.append((a[i], b[j]))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            out.append((a[i], None))
            i += 1
        else:
            out.append((None, b[j]))
            j += 1
    return out + [(x, None) for x in a[i:]] + [(None, y) for y in b[j:]]


def compare(old: list[Piece], new: list[Piece]) -> list[dict]:
    def side(p: Piece | None, html: str | None = None) -> dict | None:
        return p and {"html": "" if p.drawing else html or render_markdown(p.text), "drawing": p.drawing}

    rows = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, [p.key for p in old], [p.key for p in new], autojunk=False).get_opcodes():
        if op == "equal":
            rows += [{"kind": "same", "left": side(p), "right": None} for p in new[j1:j2]]
            continue
        for a, b in _pair(old[i1:i2], new[j1:j2]):
            kind = "changed" if a and b else "removed" if a else "added"
            x, y = _both(a.text, b.text) if a and b and not a.drawing else (None, None)
            rows.append({"kind": kind, "left": side(a, x), "right": side(b, y)})
    return rows


# ---------------------------------------------------------------- the look: what the text doesn't tell


_STYLES = ("bold", "italic", "underline", "strike", "code", "textColor", "backgroundColor")
_CONTENT = ("ink", "src", "sha", "data", "latex", "dataset", "height")  # compared elsewhere, or no choice of anybody


def _flat(blocks: list[dict], where: str = "") -> dict[str, tuple[dict, str]]:
    out = {}
    for b in blocks:
        out[str(b.get("id"))] = (b, where)
        out |= _flat(b.get("children") or [], "column" if b.get("type") == "column" else where if b.get("type") == "columnList" else "inside")
    return out


def _plain_text(b: dict) -> str:
    def walk(c) -> str:
        if isinstance(c, str):
            return c
        if isinstance(c, list):
            return "".join(map(walk, c))
        if isinstance(c, dict):
            return c["text"] if isinstance(c.get("text"), str) else walk(c.get("content") or (c.get("props") or {}).get("label") or "")
        return ""
    return walk(b.get("content") or "").strip()


def _styles(b: dict) -> dict[str, set]:
    """style → the stretches of text that have it"""
    out: dict[str, set] = {}
    for c in b.get("content") or [] if isinstance(b.get("content"), list) else []:
        for k, v in (c.get("styles") or {}).items() if isinstance(c, dict) else ():
            if k in _STYLES and v and v != "default":
                out.setdefault(k, set()).add((c.get("text", ""), str(v)))
    return out


def looks(old: list[dict], new: list[dict]) -> list[dict]:
    """Blocks that say the same but look different: what changed in each."""
    before, out = _flat(old), []
    for key, (b, where) in _flat(new).items():
        if key not in before or b.get("type") in ("column", "columnList", "sheet"):
            continue
        a, was = before[key]
        text = _plain_text(b)
        if text != _plain_text(a):
            continue
        p, q = a.get("props") or {}, b.get("props") or {}
        changes = [{"what": "type", "old": a.get("type"), "new": b.get("type")}] if a.get("type") != b.get("type") else []
        changes += [{"what": k, "old": str(p.get(k, "")), "new": str(q.get(k, ""))}
                    for k in sorted(p.keys() | q.keys()) if k not in _CONTENT and p.get(k) != q.get(k) and a.get("type") == b.get("type")]
        s, t = _styles(a), _styles(b)
        changes += [{"what": k, "old": ", ".join(sorted(x for x, _ in s.get(k, ()))), "new": ", ".join(sorted(x for x, _ in t.get(k, ())))}
                    for k in sorted(s.keys() | t.keys()) if s.get(k) != t.get(k)]
        if where != was:
            changes.append({"what": "place", "old": was, "new": where})
        if changes:
            out.append({"id": key, "type": b.get("type"), "text": text[:160], "changes": changes})
    return out


def words_under(blocks: str) -> str:
    """The text of the PDF pages somebody wrote over, so the search finds it. (The picture doesn't have it.)"""
    if '"words"' not in blocks:
        return ""
    found = _flat(json.loads(blocks))
    return "".join("\n" + str((b.get("props") or {}).get("words") or "") for b, _ in found.values())

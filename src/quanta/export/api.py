"""Exports: Markdown, LaTeX, PDF (compiled with LaTeX when the server has it), ZIP and .eln (RO-Crate)."""

import base64
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..chat.api import attachment_header
from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..notebook import storage
from ..notebook.integrity import verify_chain
from ..notebook.access import Pages, get_entry, level
from ..notebook.compare import DRAWING, blocks_of, is_book, notebook_file, sketches, stored
from ..notebook.models import Attachment, Entry, Project
from .ink import SHEET_HEIGHT
from .ink import drawing as ink_drawing
from .ink import svg as ink_svg
from .latex import Converter, UnsafeLatex, attachment_id, esc, pictures, preamble

router = APIRouter(prefix="/api/export", dependencies=[Depends(current_user)])

IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "application/pdf": ".pdf"}


def tex_engine() -> str | None:
    """Prefer xelatex (Unicode, no Lua); lualatex is avoided because \\directlua runs code."""
    for e in ("xelatex", "pdflatex"):
        if shutil.which(e):
            return e
    return None


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "arquivo"
    return stem[:80]


def _tree(db: Session, user: User, kind: str, pid: int) -> tuple[Entry, list[Entry]]:
    """A page and the pages inside it that the person can see, in the order of the side tree."""
    if kind == "projects":
        p = db.get(Project, pid)
        if p is None:
            raise HTTPException(404, "projeto não encontrado")
        pid = p.page_id
    top = get_entry(db, user, pid)
    ids = Pages(db, user, trashed=top.trashed_at is not None).below(top.id)
    by_id = {e.id: e for e in db.scalars(select(Entry).where(Entry.id.in_(ids)))}
    return top, [by_id[i] for i in ids if i != top.id or top.head.body.strip()]


def _local(dt: datetime, tz: str) -> str:
    return dt.astimezone(ZoneInfo(tz)).strftime("%d/%m/%Y %H:%M")


# ---------------------------------------------------------------- building documents


class Doc:
    """Entries → one LaTeX document plus the attachment files it needs."""

    def __init__(self, db: Session, user: User, settings: Settings, engine: str):
        self.user = user
        self.db, self.settings, self.engine = db, settings, engine
        self.files: dict[str, Path | bytes] = {}  # name in the output → stored file, or its content

    def stored(self, url: str) -> bytes | None:
        return stored(self.db, self.settings.attachments_dir, url)

    def drawing(self, name: str, props: dict, height: float, room: float = 0.93) -> str:
        """Handwriting → PDF files next to the .tex, and the LaTeX that shows them."""
        ink = props.get("ink") or (self.stored(props.get("src", "")) or b"").decode("utf-8", "replace")
        pieces = ink_drawing(ink, height, props.get("paper", "ruled"), self.stored(props.get("bg", "")))
        files = {f"{name}-{i}.pdf": data for i, data in enumerate(pieces, 1)}
        self.files |= files
        return pictures(list(files), room)

    def drawings(self, e: Entry) -> list[str]:
        return [self.drawing(f"desenho{e.id}-{n}", b.get("props") or {}, float((b.get("props") or {}).get("height") or 340))
                for n, b in enumerate(sketches(blocks_of(e.head)), 1)]

    def sheets(self, e: Entry, offset: int) -> str:
        """A handwriting notebook (frontend/src/ink/book.ts): one sheet per page, with its links below."""
        out = []
        for n, b in enumerate(blocks_of(e.head), 1):
            p = b.get("props") or {}
            out.append("\\clearpage\n" if n > 1 else "")
            if p.get("title"):
                out.append(f"\\noindent\\textbf{{{esc(p['title'])}}}\n")
            # the first one stays below the title of the page; a title or links of the sheet also take some of the height
            room = (0.74 if n == 1 else 0.95) - (0.04 if p.get("title") else 0) - (0.08 if p.get("links") else 0)
            out.append(self.drawing(f"folha{e.id}-{n}", p, SHEET_HEIGHT, round(room, 2)))
            links = [f"{esc(str(c.get('label', '')))}" for c in p.get("links") or []]
            if links:
                out.append("{\\small Links: " + " \\textperiodcentered{} ".join(links) + "}\n")
        return "".join(out)

    def image_for(self, url: str) -> str | None:
        if (f := notebook_file(self.db, url)) and f.media_type in IMAGE_TYPES:
            name = f"img{f.id}{IMAGE_TYPES[f.media_type]}"
            self.files[name] = storage.path_for(self.settings.attachments_dir, f.sha256)
            return name
        aid = attachment_id(url)
        att = self.db.get(Attachment, aid) if aid else None
        if att is None or att.media_type not in IMAGE_TYPES or not level(self.db, self.user, att.entry):
            return None
        name = f"att{att.id}{IMAGE_TYPES[att.media_type]}"
        self.files[name] = storage.path_for(self.settings.attachments_dir, att.sha256)
        return name

    def entry_body(self, e: Entry, offset: int) -> str:
        head = e.head
        book = is_book(blocks_of(e.head))
        conv = Converter(self.image_for, self.drawings(e))
        try:
            body = self.sheets(e, offset) if book else conv.convert(head.body, heading_offset=offset)
        except UnsafeLatex as ex:
            raise HTTPException(422, f"a entrada \"{head.title}\" usa um comando LaTeX não permitido na exportação: \\{ex}") from None
        tz = self.settings.timezone
        meta = [f"criada por {esc(e.created_by.display_name)} em {_local(e.created_at, tz)}",
                f"revisão {head.number} ({esc(head.author)}, {_local(head.created_at, tz)})"]
        if e.tags:
            meta.append("etiquetas: " + esc(", ".join(t.name for t in e.tags)))
        out = "{\\small\\color{gray} " + " \\textperiodcentered{} ".join(meta) + "}\n\n" + body
        if e.attachments:
            out += "\n\\paragraph*{Anexos}\n\\begin{itemize}\n" + "".join(
                f"\\item \\texttt{{{esc(a.filename)}}} ({a.size} bytes, SHA-256 \\texttt{{{a.sha256[:16]}…}})\n" for a in e.attachments
            ) + "\\end{itemize}\n"
        n = len(e.revisions)
        out += (f"\n\\vspace{{1em}}{{\\footnotesize\\color{{gray}} Integridade: cadeia de {n} {'revisão' if n == 1 else 'revisões'}, "
                f"hash da revisão atual \\texttt{{{head.hash[:32]}…}}}}\n")
        return out


    def entry_tex(self, e: Entry) -> str:
        tex = (preamble(e.head.title or "Sem título", e.created_by.display_name, _local(e.head.created_at, self.settings.timezone), self.engine)
               + "\\begin{document}\n\\maketitle\n" + self.entry_body(e, 0) + "\\end{document}\n")
        return tex

    def tree_tex(self, top: Entry, entries: list[Entry]) -> str:
        tz = self.settings.timezone
        parts = []
        for e in entries:
            parts.append(f"\\clearpage\n\\section{{{esc(e.head.title)}}}\n" + self.entry_body(e, 1))
        tex = (preamble(top.head.title, "Quanta", datetime.now(timezone.utc).astimezone(ZoneInfo(tz)).strftime("%d/%m/%Y"), self.engine)
               + "\\begin{document}\n\\maketitle\n"
               + "\\tableofcontents\n" + "".join(parts) + "\\end{document}\n")
        return tex

    def pdf(self, tex: str) -> bytes:
        engine = tex_engine()
        if engine is None:
            raise HTTPException(501, "este servidor não tem LaTeX instalado: use a versão para imprimir ou baixe o .tex")
        with tempfile.TemporaryDirectory(prefix="quanta-tex-") as tmp:
            d = Path(tmp)
            (d / "doc.tex").write_text(tex, encoding="utf-8")
            for name, src in self.files.items():
                if isinstance(src, bytes):
                    (d / name).write_bytes(src)
                elif src.exists():
                    shutil.copyfile(src, d / name)
            env = {**os.environ, "openin_any": "p", "openout_any": "p", "shell_escape": "f", "HOME": tmp}
            cmd = [engine, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "doc.tex"]
            for _ in range(2):  # twice for the table of contents
                try:
                    r = subprocess.run(cmd, cwd=d, env=env, capture_output=True, timeout=90)
                except subprocess.TimeoutExpired:
                    raise HTTPException(504, "o LaTeX demorou demais") from None
                if r.returncode != 0:
                    log = (d / "doc.log").read_text("utf-8", "replace") if (d / "doc.log").exists() else r.stdout.decode("utf-8", "replace")
                    err = next((ln for ln in log.splitlines() if ln.startswith("!")), "erro de compilação")
                    raise HTTPException(422, f"o LaTeX não compilou: {err[:300]}")
                if "\\tableofcontents" not in tex:
                    break
            return (d / "doc.pdf").read_bytes()


def _integrity(e: Entry, settings: Settings) -> dict:
    problems = verify_chain(e.revisions)
    return {
        "entry_id": e.id, "title": e.head.title, "chain_ok": not problems, "problems": problems,
        "revisions": [{"number": r.number, "author": r.author, "created_at": r.created_at.isoformat(),
                       "prev_hash": r.prev_hash, "hash": r.hash} for r in e.revisions],
        "attachments": [{"filename": a.filename, "sha256": a.sha256, "size": a.size,
                         "present": storage.verify(settings.attachments_dir, a.sha256)} for a in e.attachments],
    }


def _drawn(db: Session, e: Entry, settings: Settings, put) -> str:
    """The Markdown of a page with its drawings in place. `put(name, svg)` keeps the picture and gives its address."""
    blocks, body = blocks_of(e.head), e.head.body
    book = is_book(blocks)
    pictures = []
    for n, b in enumerate(blocks if book else sketches(blocks), 1):
        p = b.get("props") or {}
        get = lambda k: stored(db, settings.attachments_dir, p.get(k, ""))  # noqa: B023, E731 (used right here)
        ink = p.get("ink") or (get("src") or b"").decode("utf-8", "replace")
        pictures.append("" if not ink and not p.get("bg") else f"![{'folha' if book else 'desenho'} {n}]" + "(" + put(
            f"{'folha' if book else 'desenho'}-{n}.svg", ink_svg(ink, SHEET_HEIGHT if book else float(p.get("height") or 340), p.get("paper", "ruled"), get("bg"))) + ")")
    out, k = [], 0
    for line in body.split("\n"):
        here = k < len(pictures) and (line.startswith("## ✏️ ") if book else line.strip() in DRAWING)
        out.append(f"{line}\n\n{pictures[k]}" if here and book else pictures[k] or line if here else line)
        k += here
    return "\n".join(out) + "".join(f"\n\n{x}" for x in pictures[k:] if x)


def _inside(_name: str, svg: str) -> str:
    """One file alone has nowhere else to keep its pictures."""
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def _md(e: Entry, body: str) -> str:
    h = e.head
    tags = ", ".join(t.name for t in e.tags)
    front = (f"---\ntitle: {json.dumps(h.title, ensure_ascii=False)}\n"
             f"author: {json.dumps(e.created_by.display_name, ensure_ascii=False)}\ncreated: {e.created_at.isoformat()}\n"
             f"revision: {h.number}\nhash: {h.hash}\n" + (f"tags: [{tags}]\n" if tags else "") + "---\n\n")
    return front + f"# {h.title}\n\n" + body + "\n"


def _send(content: bytes | str, filename: str, media: str) -> Response:
    return Response(content, media_type=media, headers={"Content-Disposition": attachment_header(filename)})


# ---------------------------------------------------------------- endpoints


@router.get("/capabilities")
def capabilities():
    return {"pdf": tex_engine() is not None, "engine": tex_engine()}


@router.get("/entries/{eid}.md")
def entry_md(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    e = get_entry(db, user, eid)
    return _send(_md(e, _drawn(db, e, settings, _inside)), f"{_safe_name(e.head.title)}.md", "text/markdown; charset=utf-8")


@router.get("/entries/{eid}.tex")
def entry_tex(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    e = get_entry(db, user, eid)
    return _send(Doc(db, user, settings, tex_engine() or "xelatex").entry_tex(e), f"{_safe_name(e.head.title)}.tex", "application/x-tex")


@router.get("/entries/{eid}.pdf")
def entry_pdf(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    e = get_entry(db, user, eid)
    doc = Doc(db, user, settings, tex_engine() or "xelatex")
    pdf = doc.pdf(doc.entry_tex(e))
    audit(db, user, "export.pdf", e)
    db.commit()
    return _send(pdf, f"{_safe_name(e.head.title)}.pdf", "application/pdf")


@router.get("/entries/{eid}.zip")
def entry_zip(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Everything about one entry: .md, .tex, attachments and the integrity record (hash chain)."""
    e = get_entry(db, user, eid)
    doc = Doc(db, user, settings, tex_engine() or "xelatex")
    tex = doc.entry_tex(e)
    base = _safe_name(e.head.title)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def put(name: str, svg: str) -> str:
            z.writestr(f"{base}/{name}", svg)
            return name
        z.writestr(f"{base}/{base}.md", _md(e, _drawn(db, e, settings, put)))
        z.writestr(f"{base}/{base}.tex", tex)
        for name, src in doc.files.items():
            if isinstance(src, bytes):
                z.writestr(f"{base}/{name}", src)
            elif src.exists():
                z.write(src, f"{base}/{name}")
        for a in e.attachments:
            p = storage.path_for(settings.attachments_dir, a.sha256)
            if p.exists():
                z.write(p, f"{base}/anexos/{_safe_name(a.filename)}")
        z.writestr(f"{base}/integridade.json", json.dumps(_integrity(e, settings), ensure_ascii=False, indent=2))
    audit(db, user, "export.zip", e)
    db.commit()
    return _send(buf.getvalue(), f"{base}.zip", "application/zip")


Kind = Literal["projects", "pages"]


@router.get("/{kind}/{pid}.tex")
def tree_tex(kind: Kind, pid: int, user: User = Depends(current_user), db: Session = Depends(get_db),
             settings: Settings = Depends(get_settings)):
    top, entries = _tree(db, user, kind, pid)
    tex = Doc(db, user, settings, tex_engine() or "xelatex").tree_tex(top, entries)
    return _send(tex, f"{_safe_name(top.head.title)}.tex", "application/x-tex")


@router.get("/{kind}/{pid}.pdf")
def tree_pdf(kind: Kind, pid: int, user: User = Depends(current_user), db: Session = Depends(get_db),
             settings: Settings = Depends(get_settings)):
    top, entries = _tree(db, user, kind, pid)
    doc = Doc(db, user, settings, tex_engine() or "xelatex")
    pdf = doc.pdf(doc.tree_tex(top, entries))
    audit(db, user, "export.tree_pdf", top)
    db.commit()
    return _send(pdf, f"{_safe_name(top.head.title)}.pdf", "application/pdf")


@router.get("/{kind}/{pid}.eln")
def tree_eln(kind: Kind, pid: int, user: User = Depends(current_user), db: Session = Depends(get_db),
             settings: Settings = Depends(get_settings)):
    """ELN File Format (RO-Crate 1.1 in a .zip) — opens in eLabFTW, Kadi4Mat, RSpace, Chemotion…"""
    top, entries = _tree(db, user, kind, pid)
    name = top.head.title
    root = _safe_name(name)
    now = datetime.now(timezone.utc).isoformat()
    graph: list[dict] = [
        {"@id": "ro-crate-metadata.json", "@type": "CreativeWork", "about": {"@id": "./"},
         "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"}, "dateCreated": now, "sdPublisher": {"@id": "#quanta"},
         "version": "1.0"},
        {"@id": "#quanta", "@type": "Organization", "name": "Quanta", "url": "https://github.com/Mey3rnery/quanta"},
    ]
    people: dict[int, dict] = {}
    parts = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for e in entries:
            folder = f"entry-{e.id}/"
            u = e.created_by
            people.setdefault(u.id, {"@id": f"#person-{u.id}", "@type": "Person", "name": u.display_name})
            files = []
            md_name = folder + "entry.md"

            def put(name: str, svg: str) -> str:
                z.writestr(f"{root}/{folder}{name}", svg)  # noqa: B023 (used right here)
                files.append({"@id": folder + name, "@type": "File", "name": name, "encodingFormat": "image/svg+xml",  # noqa: B023
                              "contentSize": str(len(svg.encode())), "sha256": hashlib.sha256(svg.encode()).hexdigest()})
                return name
            md = _md(e, _drawn(db, e, settings, put)).encode()
            z.writestr(f"{root}/{md_name}", md)
            files.append({"@id": md_name, "@type": "File", "name": "entry.md", "encodingFormat": "text/markdown",
                          "contentSize": str(len(md))})
            for a in e.attachments:
                src = storage.path_for(settings.attachments_dir, a.sha256)
                if not src.exists():
                    continue
                fid = folder + f"{a.id}-{_safe_name(a.filename)}"
                z.write(src, f"{root}/{fid}")
                files.append({"@id": fid, "@type": "File", "name": a.filename, "encodingFormat": a.media_type,
                              "contentSize": str(a.size), "sha256": a.sha256})
            graph += files
            graph.append({"@id": folder, "@type": "Dataset", "name": e.head.title, "text": e.head.body,
                          "dateCreated": e.created_at.isoformat(), "dateModified": e.head.created_at.isoformat(),
                          "author": {"@id": f"#person-{u.id}"}, "keywords": ", ".join(t.name for t in e.tags),
                          "identifier": e.head.hash, "hasPart": [{"@id": f["@id"]} for f in files]})
            parts.append({"@id": folder})
        graph.insert(2, {"@id": "./", "@type": "Dataset", "name": name, "description": top.head.body[:500],
                         "datePublished": now, "hasPart": parts, "license": {"@id": "https://creativecommons.org/licenses/by/4.0/"}})
        graph += list(people.values())
        z.writestr(f"{root}/ro-crate-metadata.json",
                   json.dumps({"@context": "https://w3id.org/ro/crate/1.1/context", "@graph": graph}, ensure_ascii=False, indent=1))
    audit(db, user, "export.eln", top, entries=len(entries))
    db.commit()
    return _send(buf.getvalue(), f"{root}.eln", "application/vnd.eln+zip")

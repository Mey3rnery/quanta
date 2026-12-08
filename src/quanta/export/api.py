"""Exports: Markdown, LaTeX, PDF (compiled with LaTeX when the server has it), ZIP and .eln (RO-Crate)."""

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
from ..notebook.models import Attachment, Entry, Project
from .latex import Converter, UnsafeLatex, attachment_id, esc, preamble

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


def _entry(db: Session, eid: int) -> Entry:
    e = db.get(Entry, eid)
    if e is None:
        raise HTTPException(404, "entry not found")
    return e


def _project(db: Session, pid: int) -> Project:
    p = db.get(Project, pid)
    if p is None:
        raise HTTPException(404, "project not found")
    return p


def _local(dt: datetime, tz: str) -> str:
    return dt.astimezone(ZoneInfo(tz)).strftime("%d/%m/%Y %H:%M")


# ---------------------------------------------------------------- building documents


class Doc:
    """Entries → one LaTeX document plus the attachment files it needs."""

    def __init__(self, db: Session, settings: Settings, engine: str):
        self.db, self.settings, self.engine = db, settings, engine
        self.files: dict[str, Path] = {}  # name in the output → stored file

    def image_for(self, url: str) -> str | None:
        aid = attachment_id(url)
        att = self.db.get(Attachment, aid) if aid else None
        if att is None or att.media_type not in IMAGE_TYPES:
            return None
        name = f"att{att.id}{IMAGE_TYPES[att.media_type]}"
        self.files[name] = storage.path_for(self.settings.attachments_dir, att.sha256)
        return name

    def entry_body(self, e: Entry, offset: int) -> str:
        head = e.head
        conv = Converter(self.image_for)
        try:
            body = conv.convert(head.body, heading_offset=offset)
        except UnsafeLatex as ex:
            raise HTTPException(422, f"a entrada \"{head.title}\" usa um comando LaTeX não permitido na exportação: \\{ex}") from None
        tz = self.settings.timezone
        meta = [f"\\textbf{{{esc(e.project.name)}}}", f"criada por {esc(e.created_by.display_name)} em {_local(e.created_at, tz)}",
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
        tex = (preamble(e.head.title, e.created_by.display_name, _local(e.head.created_at, self.settings.timezone), self.engine)
               + "\\begin{document}\n\\maketitle\n" + self.entry_body(e, 0) + "\\end{document}\n")
        return tex

    def project_tex(self, p: Project, entries: list[Entry]) -> str:
        tz = self.settings.timezone
        parts = []
        for e in entries:
            parts.append(f"\\clearpage\n\\section{{{esc(e.head.title)}}}\n" + self.entry_body(e, 1))
        tex = (preamble(p.name, "Quanta", datetime.now(timezone.utc).astimezone(ZoneInfo(tz)).strftime("%d/%m/%Y"), self.engine)
               + "\\begin{document}\n\\maketitle\n"
               + (esc(p.description) + "\n\n" if p.description else "") + "\\tableofcontents\n" + "".join(parts) + "\\end{document}\n")
        return tex

    def pdf(self, tex: str) -> bytes:
        engine = tex_engine()
        if engine is None:
            raise HTTPException(501, "este servidor não tem LaTeX instalado: use a versão para imprimir ou baixe o .tex")
        with tempfile.TemporaryDirectory(prefix="quanta-tex-") as tmp:
            d = Path(tmp)
            (d / "doc.tex").write_text(tex, encoding="utf-8")
            for name, src in self.files.items():
                if src.exists():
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


def _md(e: Entry, settings: Settings) -> str:
    h = e.head
    tags = ", ".join(t.name for t in e.tags)
    front = (f"---\ntitle: {json.dumps(h.title, ensure_ascii=False)}\nproject: {json.dumps(e.project.name, ensure_ascii=False)}\n"
             f"author: {json.dumps(e.created_by.display_name, ensure_ascii=False)}\ncreated: {e.created_at.isoformat()}\n"
             f"revision: {h.number}\nhash: {h.hash}\n" + (f"tags: [{tags}]\n" if tags else "") + "---\n\n")
    return front + f"# {h.title}\n\n" + h.body + "\n"


def _send(content: bytes | str, filename: str, media: str) -> Response:
    return Response(content, media_type=media, headers={"Content-Disposition": attachment_header(filename)})


# ---------------------------------------------------------------- endpoints


@router.get("/capabilities")
def capabilities():
    return {"pdf": tex_engine() is not None, "engine": tex_engine()}


@router.get("/entries/{eid}.md")
def entry_md(eid: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    e = _entry(db, eid)
    return _send(_md(e, settings), f"{_safe_name(e.head.title)}.md", "text/markdown; charset=utf-8")


@router.get("/entries/{eid}.tex")
def entry_tex(eid: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    e = _entry(db, eid)
    return _send(Doc(db, settings, tex_engine() or "xelatex").entry_tex(e), f"{_safe_name(e.head.title)}.tex", "application/x-tex")


@router.get("/entries/{eid}.pdf")
def entry_pdf(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    e = _entry(db, eid)
    doc = Doc(db, settings, tex_engine() or "xelatex")
    pdf = doc.pdf(doc.entry_tex(e))
    audit(db, user, "export.pdf", e)
    db.commit()
    return _send(pdf, f"{_safe_name(e.head.title)}.pdf", "application/pdf")


@router.get("/entries/{eid}.zip")
def entry_zip(eid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Everything about one entry: .md, .tex, attachments and the integrity record (hash chain)."""
    e = _entry(db, eid)
    doc = Doc(db, settings, tex_engine() or "xelatex")
    tex = doc.entry_tex(e)
    base = _safe_name(e.head.title)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{base}/{base}.md", _md(e, settings))
        z.writestr(f"{base}/{base}.tex", tex)
        for name, src in doc.files.items():
            if src.exists():
                z.write(src, f"{base}/{name}")
        for a in e.attachments:
            p = storage.path_for(settings.attachments_dir, a.sha256)
            if p.exists():
                z.write(p, f"{base}/anexos/{_safe_name(a.filename)}")
        z.writestr(f"{base}/integridade.json", json.dumps(_integrity(e, settings), ensure_ascii=False, indent=2))
    audit(db, user, "export.zip", e)
    db.commit()
    return _send(buf.getvalue(), f"{base}.zip", "application/zip")


def _project_entries(db: Session, p: Project) -> list[Entry]:
    return sorted(db.scalars(select(Entry).where(Entry.project_id == p.id)), key=lambda e: e.created_at)


@router.get("/projects/{pid}.tex")
def project_tex(pid: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = _project(db, pid)
    tex = Doc(db, settings, tex_engine() or "xelatex").project_tex(p, _project_entries(db, p))
    return _send(tex, f"{_safe_name(p.name)}.tex", "application/x-tex")


@router.get("/projects/{pid}.pdf")
def project_pdf(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    p = _project(db, pid)
    doc = Doc(db, settings, tex_engine() or "xelatex")
    pdf = doc.pdf(doc.project_tex(p, _project_entries(db, p)))
    audit(db, user, "export.project_pdf", p)
    db.commit()
    return _send(pdf, f"{_safe_name(p.name)}.pdf", "application/pdf")


@router.get("/projects/{pid}.eln")
def project_eln(pid: int, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """ELN File Format (RO-Crate 1.1 in a .zip) — opens in eLabFTW, Kadi4Mat, RSpace, Chemotion…"""
    p = _project(db, pid)
    entries = _project_entries(db, p)
    root = _safe_name(p.name)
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
            md = _md(e, settings).encode()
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
        graph.insert(2, {"@id": "./", "@type": "Dataset", "name": p.name, "description": p.description,
                         "datePublished": now, "hasPart": parts, "license": {"@id": "https://creativecommons.org/licenses/by/4.0/"}})
        graph += list(people.values())
        z.writestr(f"{root}/ro-crate-metadata.json",
                   json.dumps({"@context": "https://w3id.org/ro/crate/1.1/context", "@graph": graph}, ensure_ascii=False, indent=1))
    audit(db, user, "export.eln", p, entries=len(entries))
    db.commit()
    return _send(buf.getvalue(), f"{root}.eln", "application/vnd.eln+zip")

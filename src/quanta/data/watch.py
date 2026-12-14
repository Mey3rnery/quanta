"""Watched folders: the instrument saves a file and the chart is here, with who measured and on what.

The rules are the same whether this server reads the folder or a bridge (a small program on the instrument's computer) sends
the files: look at the whole list every few seconds (system events are lost on network shares), and take a file only when it
stopped changing. A bridge keeps nothing: it sends the list, is told what to send, and after a network failure just goes on."""

import fnmatch
import hashlib
import io
import logging
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, UTC
from pathlib import Path
from typing import Literal

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings
from ..core.models import User
from ..core.tls import lan_ip
from ..db import utcnow
from ..equipment.models import Booking, Equipment
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import Lab, LabMembership
from ..notebook import storage
from .api import ingest
from .models import Dataset, WatchedFile, WatchedFolder

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/watch", dependencies=[Depends(current_user)])
bridge_router = APIRouter(prefix="/api/bridge")  # token of the folder, no session

MAX_FILES = 20_000
TOGETHER = 120  # files of one calculation go in together: wait this long (s) for the ones still changing
BRIDGE = "quanta-ponte"
IGNORED = ("*.tmp", "*.temp", "*.part", "*.partial", "*.crdownload", "*.lock", "*.lck", "*.bak", "*.swp", "~*", ".*", "*~",
           "thumbs.db", "desktop.ini", BRIDGE + "*")
DATASET_FIELDS = ("filename", "sha256", "size", "reader", "kind", "columns", "meta", "error", "measured_at")


def _sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


# ---------------------------------------------------------------- the rules


def wanted_name(path: str, pattern: str) -> bool:
    parts = path.lower().split("/")
    if any(p.startswith(".") or p == "$recycle.bin" for p in parts) or any(fnmatch.fnmatchcase(parts[-1], i) for i in IGNORED):
        return False
    rules = [r for r in re.split(r"[,;\s]+", pattern.lower()) if r]
    return not rules or any(fnmatch.fnmatchcase(parts[-1], r if set(r) & set("*?") else "*." + r.lstrip(".")) for r in rules)


def look(db: Session, f: WatchedFolder, files: list[tuple[str, int, int]], limit: int, skew: int = 0,
         now: datetime | None = None) -> list[WatchedFile]:
    """Compare the list [(path, size, mtime)] with what is known; → the files to send now."""
    now = now or utcnow()
    known = {r.path: r for r in db.scalars(select(WatchedFile).where(WatchedFile.folder_id == f.id))}
    here, out = set(), []
    for path, size, mtime in files:
        if len(path) > 1000 or not wanted_name(path, f.pattern):
            continue
        here.add(path)
        r = known.get(path)
        if r is None:
            r = WatchedFile(folder_id=f.id, path=path, size=size, mtime=mtime, since=now, skew=skew,
                            state="waiting" if f.started or f.take_old else "old")
            db.add(r)
        elif (r.size, r.mtime) != (size, mtime):
            r.size, r.mtime, r.since, r.state, r.error, r.skew = size, mtime, now, "waiting", "", skew
        if r.state != "waiting" or size == 0 or (now - r.since).total_seconds() < f.quiet:
            continue
        if size > limit:
            r.state, r.error, r.updated_at = "error", f"arquivo maior que o limite de {limit >> 20} MB", now
            continue
        out.append(r)
    for path, r in known.items():  # gone before being finished: a temporary file
        if path not in here and r.state == "waiting":
            db.delete(r)
    f.started, f.last_seen, f.error = True, now, ""
    return out


def receive(settings: Settings, r: WatchedFile, raw: bytes) -> bool:
    """Keep the bytes; they become data in `flush`. False: it changed on the way, the next look deals with it."""
    if len(raw) != r.size:
        return False
    r.sha256, _ = storage.store(settings.attachments_dir, io.BytesIO(raw))
    r.state, r.error, r.updated_at = "received", "", utcnow()
    return True


def _when(r: WatchedFile) -> datetime | None:
    try:
        return datetime.fromtimestamp(r.mtime + r.skew, UTC)
    except (ValueError, OverflowError, OSError):
        return None


def _whose(db: Session, f: WatchedFolder, r: WatchedFile) -> tuple[User | None, Booking | None]:
    """A subfolder with the name of someone in the lab is theirs; otherwise whoever had the equipment booked at that time;
    otherwise whoever set the folder up."""
    person = None
    if "/" in r.path:
        first = r.path.split("/")[0].lower()
        person = db.scalar(select(User).join(LabMembership, LabMembership.user_id == User.id)
                           .where(LabMembership.lab_id == f.lab_id, func.lower(User.username) == first, User.active.is_(True)))
    booking, at = None, _when(r)
    if f.equipment_id and at:
        q = select(Booking).where(Booking.equipment_id == f.equipment_id, Booking.status == "approved", Booking.start <= at,
                                  Booking.end >= at - timedelta(minutes=15))
        if person:
            q = q.where(Booking.user_id == person.id)
        booking = db.scalar(q.order_by(Booking.start.desc()).limit(1))
    owner = person or (booking.user if booking else None) or f.user
    if owner is None:  # who set it up is gone
        owner = db.scalar(select(User).join(LabMembership, LabMembership.user_id == User.id)
                          .where(LabMembership.lab_id == f.lab_id, LabMembership.role == "head").limit(1))
    return owner, booking


def _grew(settings: Settings, d: Dataset | None, raw: bytes) -> bool:
    """The same measurement with more points (a log still being written), and not another one saved over the same name."""
    if d is None or not 0 < d.size < len(raw):
        return False
    p = storage.path_for(settings.attachments_dir, d.sha256)
    return p.is_file() and raw.startswith(p.read_bytes())


def flush(db: Session, settings: Settings, f: WatchedFolder, now: datetime | None = None) -> int:
    """Received files → data. Files of the same subfolder go together, so that a calculation is read as one. Commits."""
    now = now or utcnow()
    ready = list(db.scalars(select(WatchedFile).where(WatchedFile.folder_id == f.id, WatchedFile.state == "received").order_by(WatchedFile.id)))
    if not ready:
        return 0
    changing = {r.path.rpartition("/")[0] for r in db.scalars(select(WatchedFile).where(
        WatchedFile.folder_id == f.id, WatchedFile.state == "waiting", WatchedFile.size > 0))}
    groups: dict[str, list[WatchedFile]] = {}
    for r in ready:
        groups.setdefault(r.path.rpartition("/")[0], []).append(r)
    n = 0
    for parent, rows in groups.items():
        if parent in changing and (now - min(r.updated_at for r in rows)).total_seconds() < TOGETHER:
            continue
        while rows:
            part, size = [], 0
            while rows and len(part) < 200 and (not part or size + rows[0].size < 300 << 20):
                size += rows[0].size
                part.append(rows.pop(0))
            ids = [r.id for r in part]
            try:
                _take(db, settings, f, part)
                db.commit()
                n += len(ids)
            except Exception as e:  # one bad file must not stop the folder
                db.rollback()
                log.warning("watched folder %s: %s", f.id, e)
                for r in db.scalars(select(WatchedFile).where(WatchedFile.id.in_(ids))):
                    if len(ids) == 1:
                        r.state, r.error = "error", f"não deu para ler: {e}"[:300]
                db.commit()
                if len(ids) > 1:  # find out which one it was
                    for i in ids:
                        try:
                            _take(db, settings, f, [db.get(WatchedFile, i)])
                            db.commit()
                            n += 1
                        except Exception as e1:
                            db.rollback()
                            r = db.get(WatchedFile, i)
                            r.state, r.error = "error", f"não deu para ler: {e1}"[:300]
                            db.commit()
    return n


def _take(db: Session, settings: Settings, f: WatchedFolder, rows: list[WatchedFile]) -> None:
    batches: dict[tuple, tuple[User, Booking | None, list[tuple[WatchedFile, bytes]]]] = {}
    for r in rows:
        r.updated_at = utcnow()
        same = db.scalar(select(WatchedFile).where(WatchedFile.folder_id == f.id, WatchedFile.id != r.id, WatchedFile.sha256 == r.sha256,
                                                   WatchedFile.state == "done", WatchedFile.dataset_id.is_not(None)).limit(1))
        if same:  # copied or renamed
            r.state, r.dataset_id = "done", same.dataset_id
            db.flush()
            continue
        raw = storage.path_for(settings.attachments_dir, r.sha256).read_bytes()
        owner, booking = _whose(db, f, r)
        if owner is None:
            raise ValueError("a pasta não tem responsável")
        old = db.get(Dataset, r.dataset_id) if r.dataset_id else None
        if _grew(settings, old, raw):
            new = ingest(db, owner, settings, [(r.path.rpartition("/")[2][:255], raw)])
            if len(new) == 1 and not new[0].error:
                new[0].measured_at = _when(r)
                for k in DATASET_FIELDS:
                    setattr(old, k, getattr(new[0], k))
                if not old.plot or any(i >= len(old.columns) for i in [old.plot.get("x", 0), *old.plot.get("y", [])]):
                    old.plot = new[0].plot
                db.delete(new[0])
                r.state = "done"
                audit(db, owner, "data.grew", old)
                db.flush()
                continue
            for d in new:
                db.delete(d)
            db.flush()
        key = (owner.id, booking.id if booking else None)
        batches.setdefault(key, (owner, booking, []))[2].append((r, raw))
    for owner, booking, got in batches.values():
        out = ingest(db, owner, settings, [(r.path.rpartition("/")[2][:255], raw) for r, raw in got],
                     lab_id=f.lab_id if f.share else None, equipment_id=f.equipment_id, booking_id=booking.id if booking else None)
        byname: dict[str, Dataset] = {}
        for d in out:
            byname.setdefault(d.filename, d)
        for r, _ in got:
            d = byname.get(r.path.rpartition("/")[2][:255]) or (out[0] if out else None)  # read into another one (PDOS…)
            r.state, r.dataset_id = "done", d.id if d else None
        at = max((w for w in (_when(r) for r, _ in got) if w), default=None)
        times = {r.path.rpartition("/")[2][:255]: _when(r) for r, _ in got}
        for d in out:
            d.measured_at = times.get(d.filename) or at
        db.flush()


# ---------------------------------------------------------------- folders this server reads


def listing(root: Path) -> list[tuple[str, int, int]]:
    """Links are not followed: they could lead out of the folder."""
    if not root.is_dir():
        raise OSError("a pasta não foi encontrada (o compartilhamento está montado?)")
    os.listdir(root)  # os.walk hides "permission denied"
    out = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for n in names:
            p = Path(base) / n
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                s = p.stat()
                path = p.relative_to(root).as_posix()
                path.encode()  # names that are not UTF-8 can't be kept
            except (OSError, UnicodeError):
                continue
            out.append((path, s.st_size, int(s.st_mtime)))
            if len(out) > MAX_FILES:
                raise OSError(f"a pasta tem mais de {MAX_FILES} arquivos: escolha uma subpasta")
    return out


def scan(db: Session, settings: Settings, f: WatchedFolder, now: datetime | None = None) -> None:
    root = Path(f.path)
    try:
        files = listing(root)
    except OSError as e:
        said = {2: "a pasta não foi encontrada", 13: "o Quanta não tem permissão para ler a pasta"}.get(e.errno or 0, str(e))
        if f.error != said[:300]:
            f.error = said[:300]
            db.commit()
        return
    for r in look(db, f, files, settings.max_upload_mb << 20, now=now):
        try:
            receive(settings, r, (root / r.path).read_bytes())
        except OSError:
            continue  # open in another program: next time
    db.commit()


def run_once(db: Session, settings: Settings, now: datetime | None = None, due=lambda f: True) -> None:
    for fid in list(db.scalars(select(WatchedFolder.id).where(WatchedFolder.active.is_(True)))):
        f = db.get(WatchedFolder, fid)
        if f is None:
            continue
        try:
            if f.mode == "server" and due(f):
                scan(db, settings, f, now)
            flush(db, settings, f, now)
        except Exception as e:
            db.rollback()
            log.warning("watched folder %s: %s", fid, e)


def start_watch_worker(app, every_seconds: int = 10) -> threading.Event:
    stop = threading.Event()
    # a bridge asks every 10 s: it would hide everything else in the terminal
    logging.getLogger("uvicorn.access").addFilter(lambda r: "/api/bridge/check" not in r.getMessage() or " 200" not in r.getMessage())
    after: dict[int, float] = {}

    def loop():
        while not stop.wait(every_seconds):
            try:
                with app.state.sessionmaker() as db:
                    took = {}

                    def due(f):
                        took[f.id] = time.monotonic()
                        return took[f.id] >= after.get(f.id, 0)

                    run_once(db, app.state.settings, due=due)
                    for fid, t in took.items():  # a big or slow folder is looked at less often
                        if t >= after.get(fid, 0):
                            after[fid] = time.monotonic() + 5 * (time.monotonic() - t)
            except Exception as e:
                log.warning("watched folders: %s", e)

    threading.Thread(target=loop, name="quanta-watch", daemon=True).start()
    return stop


# ---------------------------------------------------------------- bridges


def _folder_for_token(authorization: str = Header(""), db: Session = Depends(get_db)) -> WatchedFolder:
    token = authorization.removeprefix("Bearer ").strip()
    f = db.scalar(select(WatchedFolder).where(WatchedFolder.token_hash == _sha(token))) if token else None
    if f is None:
        raise HTTPException(401, "esta ponte foi desligada")
    return f


async def _body(request: Request, settings: Settings = Depends(get_settings)) -> bytes:
    limit, parts, size = (settings.max_upload_mb << 20) + 1, [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(413, "file too large")
        parts.append(chunk)
    return b"".join(parts)


# plain text, one file per line: the bridge must also run where there is no JSON (PowerShell 2, Windows 7)
@bridge_router.post("/check", response_class=PlainTextResponse)
def check(now: int, f: WatchedFolder = Depends(_folder_for_token), raw: bytes = Depends(_body), db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)):
    """Lines "size <tab> mtime <tab> path" → the paths to send, one per line."""
    if not f.active:
        return ""
    files = []
    try:
        for line in raw.decode("utf-8").split("\n"):
            if line.strip():
                size, mtime, path = line.rstrip("\r").split("\t", 2)
                files.append((path.replace("\\", "/").lstrip("/"), int(size), int(mtime)))
    except ValueError:
        raise HTTPException(422, "bad list")
    if len(files) > MAX_FILES:
        f.error = f"a pasta tem mais de {MAX_FILES} arquivos: ponha a ponte numa subpasta"
        db.commit()
        return ""
    skew = int(utcnow().timestamp()) - now
    out = [r.path for r in look(db, f, files, settings.max_upload_mb << 20, skew=0 if abs(skew) < 60 else skew)]
    db.commit()
    return "\n".join(out[:50])


@bridge_router.post("/file", response_class=PlainTextResponse)
def send(path: str, f: WatchedFolder = Depends(_folder_for_token), raw: bytes = Depends(_body), db: Session = Depends(get_db),
         settings: Settings = Depends(get_settings)):
    r = db.scalar(select(WatchedFile).where(WatchedFile.folder_id == f.id, WatchedFile.path == path, WatchedFile.state == "waiting"))
    if r is None or not f.active:
        return "no"
    ok = receive(settings, r, raw)
    db.commit()
    return "ok" if ok else "changed"


# ---------------------------------------------------------------- setting up


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    lab_id: int
    equipment_id: int | None = None
    mode: Literal["server", "bridge"] = "bridge"
    path: str = Field("", max_length=1000)
    pattern: str = Field("", max_length=300)
    quiet: int = Field(30, ge=5, le=86400)
    share: bool = True
    take_old: bool = False


class FolderPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    equipment_id: int | None = None
    pattern: str | None = Field(None, max_length=300)
    quiet: int | None = Field(None, ge=5, le=86400)
    share: bool | None = None
    active: bool | None = None


class BridgeIn(BaseModel):
    system: Literal["windows", "python"]
    server: str = Field(max_length=300, pattern=r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$")


def _get(db: Session, fid: int, user: User, staff: bool = False) -> WatchedFolder:
    f = db.get(WatchedFolder, fid)
    if f is None or not (user.can("admin") or lab_role(f.lab, user)):
        raise HTTPException(404, "folder not found")
    if staff and not is_lab_staff(f.lab, user):
        raise HTTPException(403, "só o chefe do laboratório, um técnico ou um administrador pode fazer isto")
    return f


def _out(db: Session, f: WatchedFolder, user: User) -> dict:
    counts = dict(db.execute(select(WatchedFile.state, func.count()).where(WatchedFile.folder_id == f.id).group_by(WatchedFile.state)).all())
    eq = db.get(Equipment, f.equipment_id) if f.equipment_id else None
    return {
        "id": f.id, "name": f.name, "lab_id": f.lab_id, "lab_code": f.lab.code, "equipment_id": f.equipment_id,
        "equipment": eq.name if eq else None, "mode": f.mode, "path": f.path if user.can("admin") else "", "pattern": f.pattern, "quiet": f.quiet,
        "share": f.share, "active": f.active, "last_seen": f.last_seen, "error": f.error, "counts": counts,
        "can_edit": is_lab_staff(f.lab, user), "owner": f.user.display_name if f.user else None,
    }


def _check_equipment(db: Session, lab_id: int, equipment_id: int | None) -> None:
    eq = db.get(Equipment, equipment_id) if equipment_id else None
    if equipment_id and (eq is None or eq.lab_id != lab_id):
        raise HTTPException(422, "o equipamento não é deste laboratório")


@router.get("")
def folders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(WatchedFolder).order_by(WatchedFolder.name)
    if not user.can("admin"):
        q = q.where(WatchedFolder.lab_id.in_(select(LabMembership.lab_id).where(LabMembership.user_id == user.id)))
    return [_out(db, f, user) for f in db.scalars(q)]


@router.get("/address")
def address():
    """This server on the local network: "localhost" means nothing to the instrument's computer."""
    return {"ip": lan_ip()}


@router.post("", status_code=201)
def create(data: FolderIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    lab = db.get(Lab, data.lab_id)
    if lab is None or not is_lab_staff(lab, user):
        raise HTTPException(403, "só o chefe do laboratório, um técnico ou um administrador pode fazer isto")
    _check_equipment(db, lab.id, data.equipment_id)
    path = ""
    if data.mode == "server":
        # it makes this server read its own disk: not for everyone who runs a lab
        if not user.can("admin"):
            raise HTTPException(403, "só um administrador pode escolher uma pasta do servidor")
        p = Path(data.path.strip().strip('"')).expanduser()
        if not data.path.strip() or not p.is_absolute():
            raise HTTPException(422, "escreva o caminho completo da pasta, por exemplo /home/lab/medidas")
        p, own = p.resolve(), settings.data_dir.resolve()
        if p == own or own in p.parents or p in own.parents:
            raise HTTPException(422, "esta pasta contém os dados do próprio Quanta: escolha outra")
        try:
            listing(p)
        except OSError as e:
            raise HTTPException(422, "o Quanta não tem permissão para ler esta pasta" if e.errno == 13 else str(e))
        path = str(p)
    f = WatchedFolder(**data.model_dump(exclude={"path"}), path=path, user_id=user.id)
    db.add(f)
    db.flush()
    audit(db, user, "watch.create", f, mode=f.mode, path=path)
    db.commit()
    return _out(db, f, user)


@router.patch("/{fid}")
def change(fid: int, data: FolderPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = _get(db, fid, user, staff=True)
    got = data.model_dump(exclude_unset=True)
    _check_equipment(db, f.lab_id, got.get("equipment_id"))
    for k, v in got.items():
        if v is not None or k == "equipment_id":
            setattr(f, k, v)
    audit(db, user, "watch.change", f, **got)
    db.commit()
    return _out(db, f, user)


@router.delete("/{fid}", status_code=204)
def remove(fid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Stops watching. What already came in stays, and so do the files in the folder."""
    f = _get(db, fid, user, staff=True)
    audit(db, user, "watch.delete", f, name=f.name)
    for r in db.scalars(select(WatchedFile).where(WatchedFile.folder_id == f.id)):
        db.delete(r)
    db.flush()
    db.delete(f)
    db.commit()


@router.get("/{fid}/files")
def files(fid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = _get(db, fid, user)
    rows = db.execute(select(WatchedFile, Dataset).outerjoin(Dataset, Dataset.id == WatchedFile.dataset_id)
                      .where(WatchedFile.folder_id == f.id, WatchedFile.state != "old")
                      .order_by(WatchedFile.updated_at.desc(), WatchedFile.id.desc()).limit(100)).all()
    from .api import can_see
    staff = is_lab_staff(f.lab, user)
    out = []
    for r, d in rows:
        seen = d is not None and can_see(d, user)
        if not f.share and not staff and not seen:  # what is private shows its name to nobody else
            continue
        out.append({"id": r.id, "path": r.path, "size": r.size, "state": r.state, "error": r.error, "updated_at": r.updated_at,
                    "dataset": {"id": d.id, "title": d.title, "kind": d.kind, "unread": bool(d.error), "owner": d.owner.display_name if d.owner else None} if seen else None})
    return out


@router.post("/{fid}/again")
def again(fid: int, what: Literal["old", "error"] = "old", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Bring in what was already there on the first look, or try again what failed."""
    f = _get(db, fid, user, staff=True)
    for r in db.scalars(select(WatchedFile).where(WatchedFile.folder_id == f.id, WatchedFile.state == what)):
        r.state, r.error, r.since, r.updated_at = "waiting", "", utcnow() - timedelta(seconds=f.quiet), utcnow()
    db.commit()
    return _out(db, f, user)


@router.post("/{fid}/bridge")
def bridge(fid: int, data: BridgeIn, user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """The program for the instrument's computer, ready to run: it watches the folder where it is put. Each one made turns the
    one before off, since the key is inside."""
    f = _get(db, fid, user, staff=True)
    if f.mode != "bridge":
        raise HTTPException(422, "esta pasta é lida pelo próprio servidor")
    token = "qp_" + secrets.token_urlsafe(24)
    f.token_hash = _sha(token)
    audit(db, user, "watch.bridge", f, system=data.system)
    db.commit()
    cert, pin = "", ""
    own = settings.data_dir / "https-cert.pem"
    if data.server.startswith("https:") and own.is_file():  # the certificate made here is not known by any computer
        cert = own.read_text().strip()
        pin = x509.load_pem_x509_certificate(cert.encode()).fingerprint(hashes.SHA256()).hex().upper()
    name = BRIDGE + (".bat" if data.system == "windows" else ".py")
    text = (Path(__file__).parent / "bridge" / name).read_text(encoding="ascii")
    for k, v in {"@SERVER@": data.server, "@TOKEN@": token, "@PIN@": pin, "@CERT@": cert}.items():
        text = text.replace(k, v)
    return {"filename": name, "text": text.replace("\n", "\r\n") if data.system == "windows" else text}

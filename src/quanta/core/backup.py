"""Backups: one .zip with the database, the attached files and the encryption key.

- The server makes one by itself every QUANTA_BACKUP_HOURS (default 24; 0 = off) in <data dir>/backups, keeping the
  last QUANTA_BACKUP_KEEP (default 7). Admins can also make and download one from the interface.
- Restoring is done with the server stopped: `quanta restore arquivo.zip` (cli.py). The current data is moved aside,
  never deleted.
- SQLite only: the copy uses SQLite's own backup API, so it is consistent even while people are using the app. With
  PostgreSQL use pg_dump (and copy the attachments folder and secret.key).
"""

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import threading
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from .. import __version__
from ..config import Settings

log = logging.getLogger("uvicorn.error")
NAME_FMT = "quanta-%Y%m%d-%H%M%S.zip"


class BackupError(Exception):
    pass


def backups_dir(settings: Settings) -> Path:
    d = settings.data_dir / "backups"
    d.mkdir(exist_ok=True)
    return d


def sqlite_path(settings: Settings) -> Path:
    if not settings.database_url.startswith("sqlite:///"):
        raise BackupError("o backup pela interface só funciona com SQLite; no PostgreSQL use pg_dump "
                          "e copie a pasta attachments e o arquivo secret.key")
    return Path(settings.database_url.removeprefix("sqlite:///"))


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_lock = threading.Lock()


def make_backup(settings: Settings) -> Path:
    """Write a new backup zip in the backups folder and return its path."""
    db_path = sqlite_path(settings)
    with _lock:
        out = backups_dir(settings) / datetime.now(UTC).strftime(NAME_FMT)
        tmp_zip = out.with_suffix(".zip.part")
        with tempfile.TemporaryDirectory(dir=settings.data_dir) as td:
            snap = Path(td) / "quanta.sqlite3"
            src, dst = sqlite3.connect(db_path), sqlite3.connect(snap)
            try:
                src.backup(dst)  # consistent snapshot, even with the app running
                revision = dst.execute("SELECT version_num FROM alembic_version").fetchone()
            finally:
                src.close()
                dst.close()
            files = {"quanta.sqlite3": snap}
            # hub.key: with it, another computer can take the hub's place and the devices find it by themselves
            for name in ("secret.key", "hub.key"):
                if (key := settings.data_dir / name).exists():
                    files[name] = key
            att = settings.attachments_dir
            for p in sorted(att.rglob("*")) if att.exists() else []:
                if p.is_file():
                    files["attachments/" + p.relative_to(att).as_posix()] = p
            manifest = {
                "quanta": __version__, "created_at": datetime.now(UTC).isoformat(),
                "schema": revision[0] if revision else None,
                "files": {name: {"sha256": _sha(p), "size": p.stat().st_size} for name, p in files.items()},
            }
            with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                z.writestr("manifest.json", json.dumps(manifest, indent=1))
                for name, p in files.items():
                    # attachments are mostly already compressed (images, PDFs, zips): store them as they are
                    z.write(p, name, compress_type=zipfile.ZIP_DEFLATED if name == "quanta.sqlite3" else zipfile.ZIP_STORED)
        os.replace(tmp_zip, out)
    return out


def keep_before_update(settings: Settings) -> Path | None:
    """A new version is about to change the database: keep it as it was. One copy for each version left behind."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from ..db import MIGRATIONS_DIR

    if not settings.is_sqlite or not (db_path := sqlite_path(settings)).is_file():
        return None
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    src = sqlite3.connect(db_path)
    try:
        try:
            found = src.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.OperationalError:
            return None
        if found is None or found[0] == ScriptDirectory.from_config(cfg).get_current_head():
            return None
        out = backups_dir(settings) / f"antes-de-atualizar-{found[0]}.sqlite3"
        if not out.exists():
            part = out.with_suffix(".part")
            part.unlink(missing_ok=True)
            dst = sqlite3.connect(part)
            try:
                src.backup(dst)
            finally:
                dst.close()
            part.replace(out)
        return out
    finally:
        src.close()


def list_backups(settings: Settings) -> list[dict]:
    out = []
    for p in sorted(backups_dir(settings).glob("quanta-*.zip"), reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "created_at": datetime.fromtimestamp(st.st_mtime, UTC)})
    return out


def backup_file(settings: Settings, name: str) -> Path:
    p = backups_dir(settings) / name
    if "/" in name or "\\" in name or not name.startswith("quanta-") or not name.endswith(".zip") or not p.is_file():
        raise BackupError("backup não encontrado")
    return p


def prune(settings: Settings, keep: int) -> None:
    for p in sorted(backups_dir(settings).glob("quanta-*.zip"), reverse=True)[keep:]:
        p.unlink(missing_ok=True)


def check(zip_path: Path) -> dict:
    """Read the manifest and check every file's hash. Raises BackupError when something doesn't match."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            manifest = json.loads(z.read("manifest.json"))
            for name, info in manifest["files"].items():
                h = hashlib.sha256()
                with z.open(name) as f:
                    for chunk in iter(lambda: f.read(1 << 20), b""):
                        h.update(chunk)
                if h.hexdigest() != info["sha256"]:
                    raise BackupError(f"{name}: conteúdo diferente do registrado (backup corrompido)")
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as e:
        raise BackupError(f"não é um backup do Quanta: {e}") from e
    return manifest


def restore(settings: Settings, zip_path: Path) -> Path:
    """Put a backup in place (server stopped). The current data goes to a folder next to it; returns that folder."""
    manifest = check(zip_path)
    db_path = sqlite_path(settings)
    aside = settings.data_dir / datetime.now(UTC).strftime("antes-da-restauracao-%Y%m%d-%H%M%S")
    aside.mkdir()
    for p in (db_path, db_path.with_name(db_path.name + "-wal"), db_path.with_name(db_path.name + "-shm"),
              settings.data_dir / "secret.key", settings.data_dir / "hub.key", settings.attachments_dir):
        if p.exists():
            shutil.move(str(p), aside / p.name)
    settings.attachments_dir.mkdir()
    with zipfile.ZipFile(zip_path) as z:
        for name in manifest["files"]:
            target = (db_path if name == "quanta.sqlite3" else settings.data_dir / name).resolve()
            if settings.data_dir.resolve() not in target.parents and target != db_path.resolve():
                raise BackupError(f"caminho inválido no backup: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(name) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            if name in ("secret.key", "hub.key"):
                os.chmod(target, 0o600)
    return aside


def start_backup_worker(app) -> threading.Event:
    stop = threading.Event()
    hours = float(os.environ.get("QUANTA_BACKUP_HOURS", "24"))
    keep = int(os.environ.get("QUANTA_BACKUP_KEEP", "7"))
    settings = app.state.settings
    if hours <= 0 or not settings.database_url.startswith("sqlite:///"):
        return stop

    def due() -> bool:
        last = list_backups(settings)
        return not last or (datetime.now(UTC) - last[0]["created_at"]).total_seconds() >= hours * 3600

    def loop():
        while not stop.wait(600):  # look every 10 min; the first one 10 min after start
            try:
                if due():
                    p = make_backup(settings)
                    prune(settings, keep)
                    log.info("backup: %s", p.name)
            except Exception as e:  # noqa: BLE001
                log.warning("backup failed: %s", e)

    threading.Thread(target=loop, name="quanta-backup", daemon=True).start()
    return stop

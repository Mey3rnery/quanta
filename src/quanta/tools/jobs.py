"""Calculations run on this server (RASPA3 through raspalib, VAMPIRE when its executable is installed).

Each job is a program started in its own folder, in the background. When it ends, its output files go through the
same path as an upload (data.api.ingest), so the result shows up in "Dados e medidas" as if the person had sent it.
Jobs live in memory: restarting the server forgets the ones still running (the folder stays on disk).
"""

import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path
from typing import Callable

MAX_RUNNING = 2


@dataclass
class Job:
    id: str
    user_id: int
    kind: str
    title: str
    folder: Path
    total: int
    status: str = "running"  # running | done | error | cancelled
    error: str = ""
    datasets: list[int] = field(default_factory=list)
    started: float = field(default_factory=time.time)
    ended: float | None = None
    proc: subprocess.Popen | None = None
    progress_fn: Callable[[Path], int] | None = None

    def out(self) -> dict:
        done = self.progress_fn(self.folder) if self.progress_fn and self.status == "running" else self.total
        log = ""
        p = self.folder / "run.log"
        if p.exists():
            log = p.read_text("utf-8", "replace")[-3000:]
        return {"id": self.id, "kind": self.kind, "title": self.title, "status": self.status, "error": self.error,
                "datasets": self.datasets, "done": min(done, self.total), "total": self.total,
                "elapsed": round((self.ended or time.time()) - self.started), "log": log}


JOBS: dict[str, Job] = {}
_lock = threading.Lock()


def vampire_executable() -> str | None:
    return os.environ.get("QUANTA_VAMPIRE") or shutil.which("vampire-serial") or shutil.which("vampire")


def raspa_problem() -> str:
    """Empty when RASPA3 can run here; "missing" without raspalib; "opencl" when it is here but the system lacks the OpenCL loader, which it
    needs even to run on the processor (it usually comes with the programs of the graphics card)."""
    try:
        import raspalib  # noqa: F401
    except ImportError as e:
        return "opencl" if "opencl" in str(e).lower() or (os.name == "nt" and find_spec("raspalib")) else "missing"
    return ""


def running(user_id: int | None = None) -> list[Job]:
    return [j for j in JOBS.values() if j.status == "running" and (user_id is None or j.user_id == user_id)]


def start(*, user_id: int, kind: str, title: str, root: Path, files: dict[str, str], cmd: list[str], total: int,
          collect: Callable[[Path], list[tuple[str, bytes]]], progress: Callable[[Path], int],
          finish: Callable[[Job, list[tuple[str, bytes]]], list[int]]) -> Job:
    with _lock:
        if len(running()) >= MAX_RUNNING:
            raise RuntimeError(f"já há {MAX_RUNNING} cálculos rodando neste servidor; espere um terminar")
        jid = uuid.uuid4().hex[:12]
        folder = root / jid
        folder.mkdir(parents=True)
        for name, text in files.items():
            (folder / name).write_text(text, "utf-8")
        job = Job(jid, user_id, kind, title, folder, total, progress_fn=progress)
        JOBS[jid] = job
    log = open(folder / "run.log", "w")
    job.proc = subprocess.Popen(cmd, cwd=folder, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def wait():
        code = job.proc.wait()
        log.close()
        if job.status == "cancelled":
            job.ended = time.time()
            return
        try:
            outs = collect(folder)
            if code != 0 and not outs:
                tail = (folder / "run.log").read_text("utf-8", "replace").strip().splitlines()[-3:]
                raise RuntimeError(f"o programa terminou com erro (código {code}): " + " | ".join(tail))
            job.datasets = finish(job, outs)
            job.status = "done"
        except Exception as e:  # noqa: BLE001 — shown to the person on the page
            job.status, job.error = "error", str(e)[:500]
        job.ended = time.time()

    threading.Thread(target=wait, daemon=True).start()
    return job


def cancel(job: Job) -> None:
    if job.status == "running" and job.proc:
        job.status = "cancelled"
        job.proc.terminate()


def python() -> str:
    return sys.executable

"""Computing hours: resources, accounts, quotas, jobs (typed in or imported from the scheduler), usage."""

import csv
import hashlib
import io
import re
import secrets
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..chat.api import attachment_header
from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings, send_notifications_later
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import Lab
from .models import ComputeAccount, ComputeJob, ComputeQuota, ComputeResource

router = APIRouter(prefix="/api/compute", dependencies=[Depends(current_user)])
ingest_router = APIRouter(prefix="/api/compute")  # token auth, no session


def _sha(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


# ---------------------------------------------------------------- months


def month_bounds(month: str, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """'2026-12' → [start, end) in the lab's time zone (jobs count in the month they end)."""
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise HTTPException(422, "month must be YYYY-MM")
    y, m = map(int, month.split("-"))
    start = datetime(y, m, 1, tzinfo=tz)
    end = datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=tz)
    return start, end


def this_month(tz: ZoneInfo) -> str:
    return datetime.now(tz).strftime("%Y-%m")


# ---------------------------------------------------------------- helpers


def _res(db: Session, rid: int) -> ComputeResource:
    r = db.get(ComputeResource, rid)
    if r is None:
        raise HTTPException(404, "resource not found")
    return r


def _staff(r_or_lab, user: User) -> None:
    lab = r_or_lab.lab if isinstance(r_or_lab, ComputeResource) else r_or_lab
    if not is_lab_staff(lab, user):
        raise HTTPException(403, "only the lab head, a lab technician or an admin can do this")


def _member(lab: Lab, user: User) -> bool:
    return user.can("admin") or lab_role(lab, user) is not None


def _jobs(db: Session, r: ComputeResource, start: datetime, end: datetime) -> list[ComputeJob]:
    return list(db.scalars(select(ComputeJob).where(ComputeJob.resource_id == r.id, ComputeJob.end >= start, ComputeJob.end < end)))


def _usage_of(jobs: list[ComputeJob], user_id: int | None) -> tuple[float, float]:
    mine = [j for j in jobs if j.user_id == user_id]
    return sum(j.core_hours for j in mine), sum(j.gpu_hours for j in mine)


def _res_out(db: Session, r: ComputeResource, user: User, tz: ZoneInfo, token: str | None = None) -> dict:
    start, end = month_bounds(this_month(tz), tz)
    jobs = _jobs(db, r, start, end)
    q = db.scalar(select(ComputeQuota).where(ComputeQuota.resource_id == r.id, ComputeQuota.user_id == user.id))
    my_core, my_gpu = _usage_of(jobs, user.id)
    acct = db.scalar(select(ComputeAccount).where(ComputeAccount.resource_id == r.id, ComputeAccount.user_id == user.id))
    return {
        "id": r.id, "lab_id": r.lab_id, "lab_code": r.lab.code, "name": r.name, "kind": r.kind, "hostname": r.hostname,
        "scheduler": r.scheduler, "cores": r.cores, "gpus": r.gpus, "gpu_model": r.gpu_model, "memory_gb": r.memory_gb,
        "monthly_core_hours": r.monthly_core_hours, "allocation_ends": r.allocation_ends, "equipment_id": r.equipment_id,
        "description": r.description, "active": r.active, "last_ingest_at": r.last_ingest_at, "has_token": bool(r.token_hash),
        "can_manage": is_lab_staff(r.lab, user),
        "month": {"core_hours": round(sum(j.core_hours for j in jobs), 2), "gpu_hours": round(sum(j.gpu_hours for j in jobs), 2),
                  "jobs": len(jobs)},
        "me": {"core_hours": round(my_core, 2), "gpu_hours": round(my_gpu, 2),
               "quota_core_hours": q.core_hours if q else None, "quota_gpu_hours": q.gpu_hours if q else None,
               "remote_username": acct.remote_username if acct else None},
        "token": token,
    }


# ---------------------------------------------------------------- schemas


class ResourceIn(BaseModel):
    lab_id: int
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["cluster", "server", "workstation", "gpu", "cloud", "external"] = "cluster"
    hostname: str = Field("", max_length=200)
    scheduler: Literal["slurm", "pbs", "sge", "lsf", "none"] = "slurm"
    cores: int | None = Field(None, ge=1)
    gpus: int | None = Field(None, ge=0)
    gpu_model: str = Field("", max_length=80)
    memory_gb: float | None = Field(None, gt=0)
    monthly_core_hours: float | None = Field(None, gt=0)
    allocation_ends: datetime | None = None
    equipment_id: int | None = None
    description: str = ""
    active: bool = True


class ManualJobIn(BaseModel):
    """'I ran 3 days on 64 cores' — hours or start/end."""

    name: str = Field("", max_length=200)
    cores: int = Field(1, ge=1, le=10_000_000)
    gpus: int = Field(0, ge=0, le=100_000)
    start: datetime | None = None
    end: datetime | None = None
    hours: float | None = Field(None, gt=0, le=24 * 366)
    account: str = Field("", max_length=80)
    project_id: int | None = None
    note: str = Field("", max_length=500)
    user_id: int | None = None  # staff can log for someone else

    @model_validator(mode="after")
    def _when(self):
        if self.end is None:
            self.end = utcnow()
        if self.start is None:
            if self.hours is None:
                raise ValueError("give `hours` or `start`")
            self.start = self.end - timedelta(hours=self.hours)
        for d in (self.start, self.end):
            if d.tzinfo is None:
                raise ValueError("dates must include a time zone")
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class JobIn(BaseModel):
    job_id: str = Field(min_length=1, max_length=80)
    user: str = Field("", max_length=80)
    name: str = Field("", max_length=200)
    account: str = Field("", max_length=80)
    start: datetime
    end: datetime
    cores: int = Field(1, ge=1)
    gpus: int = Field(0, ge=0)
    state: str = Field("COMPLETED", max_length=20)


class IngestIn(BaseModel):
    jobs: list[JobIn] = Field(max_length=20000)


class QuotaIn(BaseModel):
    user_id: int
    core_hours: float | None = Field(None, ge=0)
    gpu_hours: float | None = Field(None, ge=0)


class AccountIn(BaseModel):
    remote_username: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._@-]+$")
    user_id: int | None = None  # staff map someone else; default: me


# ---------------------------------------------------------------- resources


def tzof(settings: Settings) -> ZoneInfo:
    return ZoneInfo(settings.timezone)


@router.get("/resources")
def list_resources(include_inactive: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    stmt = select(ComputeResource).order_by(ComputeResource.name)
    if not include_inactive:
        stmt = stmt.where(ComputeResource.active.is_(True))
    return [_res_out(db, r, user, tzof(settings)) for r in db.scalars(stmt)]


@router.post("/resources", status_code=201)
def create_resource(data: ResourceIn, user: User = Depends(current_user), db: Session = Depends(get_db),
                    settings: Settings = Depends(get_settings)):
    lab = db.get(Lab, data.lab_id)
    if lab is None:
        raise HTTPException(404, "lab not found")
    _staff(lab, user)
    r = ComputeResource(**data.model_dump())
    db.add(r)
    db.flush()
    audit(db, user, "compute.create", r)
    db.commit()
    return _res_out(db, r, user, tzof(settings))


@router.put("/resources/{rid}")
def update_resource(rid: int, data: ResourceIn, user: User = Depends(current_user), db: Session = Depends(get_db),
                    settings: Settings = Depends(get_settings)):
    r = _res(db, rid)
    _staff(r, user)
    if data.lab_id != r.lab_id:
        raise HTTPException(422, "resources can't change lab")
    for k, v in data.model_dump().items():
        setattr(r, k, v)
    db.commit()
    return _res_out(db, r, user, tzof(settings))


@router.delete("/resources/{rid}", status_code=204)
def delete_resource(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _res(db, rid)
    _staff(r, user)
    audit(db, user, "compute.delete", r, name=r.name)
    db.delete(r)
    db.commit()


@router.post("/resources/{rid}/token")
def new_token(rid: int, user: User = Depends(current_user), db: Session = Depends(get_db),
              settings: Settings = Depends(get_settings)):
    """Key for the cron script that sends finished jobs from the scheduler."""
    r = _res(db, rid)
    _staff(r, user)
    token = "qc_" + secrets.token_urlsafe(24)
    r.token_hash = _sha(token)
    audit(db, user, "compute.token", r)
    db.commit()
    return _res_out(db, r, user, tzof(settings), token=token)


# ---------------------------------------------------------------- accounts and quotas


@router.get("/resources/{rid}/accounts")
def accounts(rid: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(ComputeAccount).where(ComputeAccount.resource_id == rid))
    return [{"id": a.id, "remote_username": a.remote_username, "user": {"id": a.user.id, "name": a.user.display_name}} for a in rows]


@router.post("/resources/{rid}/accounts", status_code=201)
def add_account(rid: int, data: AccountIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Link a cluster login to a person; jobs already imported under that login are re-attributed."""
    r = _res(db, rid)
    uid = data.user_id or user.id
    if uid != user.id:
        _staff(r, user)
    elif not _member(r.lab, user):
        raise HTTPException(403, "only members of the lab can link a login")
    existing = db.scalar(select(ComputeAccount).where(ComputeAccount.resource_id == r.id,
                                                       ComputeAccount.remote_username == data.remote_username))
    if existing and existing.user_id != uid and not is_lab_staff(r.lab, user):
        raise HTTPException(409, "this login is already linked to someone else")
    if existing:
        existing.user_id = uid
    else:
        db.add(ComputeAccount(resource_id=r.id, user_id=uid, remote_username=data.remote_username))
    for j in db.scalars(select(ComputeJob).where(ComputeJob.resource_id == r.id, ComputeJob.remote_user == data.remote_username)):
        j.user_id = uid
    db.commit()
    return accounts(rid, db)


@router.delete("/accounts/{aid}", status_code=204)
def delete_account(aid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = db.get(ComputeAccount, aid)
    if a is None:
        raise HTTPException(404, "account not found")
    if a.user_id != user.id:
        _staff(_res(db, a.resource_id), user)
    db.delete(a)
    db.commit()


@router.get("/resources/{rid}/quotas")
def quotas(rid: int, db: Session = Depends(get_db)):
    rows = db.scalars(select(ComputeQuota).where(ComputeQuota.resource_id == rid))
    return [{"user": {"id": q.user.id, "name": q.user.display_name}, "core_hours": q.core_hours, "gpu_hours": q.gpu_hours} for q in rows]


@router.put("/resources/{rid}/quotas")
def set_quota(rid: int, data: QuotaIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = _res(db, rid)
    _staff(r, user)
    if db.get(User, data.user_id) is None:
        raise HTTPException(422, "user not found")
    q = db.scalar(select(ComputeQuota).where(ComputeQuota.resource_id == r.id, ComputeQuota.user_id == data.user_id))
    if data.core_hours is None and data.gpu_hours is None:
        if q:
            db.delete(q)
    else:
        if q is None:
            q = ComputeQuota(resource_id=r.id, user_id=data.user_id)
            db.add(q)
        q.core_hours, q.gpu_hours, q.alerted = data.core_hours, data.gpu_hours, ""
    db.commit()
    return quotas(rid, db)


# ---------------------------------------------------------------- jobs


def _job_out(j: ComputeJob) -> dict:
    return {"id": j.id, "resource_id": j.resource_id, "job_id": j.job_id, "name": j.name, "account": j.account,
            "project_id": j.project_id, "user": {"id": j.user.id, "name": j.user.display_name} if j.user else None,
            "remote_user": j.remote_user, "start": j.start, "end": j.end, "cores": j.cores, "gpus": j.gpus,
            "core_hours": round(j.core_hours, 3), "gpu_hours": round(j.gpu_hours, 3), "state": j.state,
            "source": j.source, "note": j.note}


@router.get("/jobs")
def list_jobs(resource_id: int | None = None, month: str | None = None, mine: bool = False, user_id: int | None = None,
              user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    tz = tzof(settings)
    start, end = month_bounds(month or this_month(tz), tz)
    stmt = select(ComputeJob).where(ComputeJob.end >= start, ComputeJob.end < end)
    if resource_id:
        stmt = stmt.where(ComputeJob.resource_id == resource_id)
    if mine:
        stmt = stmt.where(ComputeJob.user_id == user.id)
    elif user_id:
        stmt = stmt.where(ComputeJob.user_id == user_id)
    return [_job_out(j) for j in db.scalars(stmt.order_by(ComputeJob.end.desc()).limit(3000))]


@router.post("/resources/{rid}/jobs", status_code=201)
def log_usage(rid: int, data: ManualJobIn, _n=Depends(send_notifications_later), user: User = Depends(current_user),
              db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Typed-in usage: servers without a scheduler, or an external HPC center."""
    r = _res(db, rid)
    if not _member(r.lab, user):
        raise HTTPException(403, "only members of the lab can log computing time")
    uid = data.user_id or user.id
    if uid != user.id:
        _staff(r, user)
    hours = (data.end - data.start).total_seconds() / 3600
    j = ComputeJob(resource_id=r.id, user_id=uid, name=data.name, account=data.account, project_id=data.project_id,
                   start=data.start, end=data.end, cores=data.cores, gpus=data.gpus, core_hours=data.cores * hours,
                   gpu_hours=data.gpus * hours, source="manual", note=data.note)
    db.add(j)
    db.flush()
    check_quotas(db, r, tzof(settings))
    db.commit()
    return _job_out(j)


@router.delete("/jobs/{jid}", status_code=204)
def delete_job(jid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = db.get(ComputeJob, jid)
    if j is None:
        raise HTTPException(404, "job not found")
    r = _res(db, j.resource_id)
    if not (j.source == "manual" and j.user_id == user.id) and not is_lab_staff(r.lab, user):
        raise HTTPException(403, "only who logged it (or lab staff) can remove it")
    db.delete(j)
    db.commit()


# ---------------------------------------------------------------- automatic import


def _resource_for_token(db: Session, authorization: str) -> ComputeResource:
    token = authorization.removeprefix("Bearer ").strip()
    r = db.scalar(select(ComputeResource).where(ComputeResource.token_hash == _sha(token))) if token else None
    if r is None:
        raise HTTPException(401, "invalid compute token")
    return r


def upsert_jobs(db: Session, r: ComputeResource, jobs: list[JobIn]) -> dict:
    """Idempotent: the same job sent twice (cron overlap) is updated, not duplicated."""
    logins = {a.remote_username: a.user_id for a in db.scalars(select(ComputeAccount).where(ComputeAccount.resource_id == r.id))}
    new = updated = 0
    unknown = set()
    for x in jobs:
        if x.end <= x.start:
            continue
        hours = (x.end - x.start).total_seconds() / 3600
        j = db.scalar(select(ComputeJob).where(ComputeJob.resource_id == r.id, ComputeJob.job_id == x.job_id))
        if j is None:
            j = ComputeJob(resource_id=r.id, job_id=x.job_id, source="auto")
            db.add(j)
            new += 1
        else:
            updated += 1
        uid = logins.get(x.user)
        if uid is None and x.user:
            unknown.add(x.user)
        j.user_id, j.remote_user, j.name, j.account = uid, x.user, x.name, x.account
        j.start, j.end, j.cores, j.gpus, j.state = x.start, x.end, x.cores, x.gpus, x.state
        j.core_hours, j.gpu_hours = x.cores * hours, x.gpus * hours
    r.last_ingest_at = utcnow()
    return {"new": new, "updated": updated, "unknown_users": sorted(unknown)}


@ingest_router.post("/ingest")
def ingest(data: IngestIn, request: Request, _n=Depends(send_notifications_later), authorization: str = Header(""),
           db: Session = Depends(get_db)):
    """Finished jobs as JSON (any scheduler):  Authorization: Bearer <resource token>."""
    r = _resource_for_token(db, authorization)
    for x in data.jobs:
        if x.start.tzinfo is None or x.end.tzinfo is None:
            raise HTTPException(422, "job times must include a time zone")
    out = upsert_jobs(db, r, data.jobs)
    check_quotas(db, r, ZoneInfo(request.app.state.settings.timezone))
    db.commit()
    return out


GPU_RE = re.compile(r"gres/gpu(?::[^=,]+)?=(\d+)")


def parse_sacct(text: str, tz: ZoneInfo) -> list[JobIn]:
    """Output of
    sacct -a -X -P -n --format=JobID,User,JobName,Account,Start,End,AllocCPUS,AllocTRES,State
    (pipe-separated; times in the cluster's local time). Running/pending jobs are skipped."""
    out = []
    for line in text.splitlines():
        cols = line.strip().split("|")
        if len(cols) < 9 or not cols[0]:
            continue
        jid, usr, name, acct, start, end, cpus, tres, state = cols[:9]
        if end in ("Unknown", "None", "") or start in ("Unknown", "None", ""):
            continue
        try:
            s = datetime.fromisoformat(start).replace(tzinfo=tz)
            e = datetime.fromisoformat(end).replace(tzinfo=tz)
            n = int(cpus or 1)
        except ValueError:
            continue
        m = GPU_RE.search(tres)
        out.append(JobIn(job_id=jid, user=usr, name=name[:200], account=acct[:80], start=s, end=e, cores=max(n, 1),
                         gpus=int(m.group(1)) if m else 0, state=state.split()[0][:20] if state else "COMPLETED"))
    return out


@ingest_router.post("/ingest/sacct")
def ingest_sacct(request: Request, text: str = Body(..., media_type="text/plain"), _n=Depends(send_notifications_later),
                 authorization: str = Header(""), db: Session = Depends(get_db)):
    """`sacct ... | curl --data-binary @- -H "Authorization: Bearer …" …/api/compute/ingest/sacct`"""
    r = _resource_for_token(db, authorization)
    tz = ZoneInfo(request.app.state.settings.timezone)
    jobs = parse_sacct(text, tz)
    out = upsert_jobs(db, r, jobs)
    check_quotas(db, r, tz)
    db.commit()
    return {**out, "parsed": len(jobs)}


# ---------------------------------------------------------------- usage and reports


@router.get("/usage")
def usage(resource_id: int, month: str | None = None, by: Literal["user", "account"] = "user",
          db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    tz = tzof(settings)
    r = _res(db, resource_id)
    month = month or this_month(tz)
    start, end = month_bounds(month, tz)
    jobs = _jobs(db, r, start, end)
    quotas_by = {q.user_id: q for q in db.scalars(select(ComputeQuota).where(ComputeQuota.resource_id == r.id))}
    groups: dict = defaultdict(lambda: {"core_hours": 0.0, "gpu_hours": 0.0, "jobs": 0})
    names = {}
    for j in jobs:
        key = (j.user_id or f"@{j.remote_user}") if by == "user" else (j.account or "—")
        g = groups[key]
        g["core_hours"] += j.core_hours
        g["gpu_hours"] += j.gpu_hours
        g["jobs"] += 1
        names[key] = (j.user.display_name if j.user else f"{j.remote_user} (?)") if by == "user" else key
    if by == "user":  # people with a quota appear even with zero use
        for uid, q in quotas_by.items():
            if uid not in groups:
                groups[uid]
                names[uid] = q.user.display_name
    rows = []
    for key, g in groups.items():
        q = quotas_by.get(key) if isinstance(key, int) else None
        rows.append({"key": str(key), "name": names[key], "user_id": key if isinstance(key, int) else None,
                     "core_hours": round(g["core_hours"], 2), "gpu_hours": round(g["gpu_hours"], 2), "jobs": g["jobs"],
                     "quota_core_hours": q.core_hours if q else None, "quota_gpu_hours": q.gpu_hours if q else None})
    rows.sort(key=lambda x: -x["core_hours"])
    # last 12 months of the whole resource, for the trend
    history = []
    y, m = map(int, month.split("-"))
    for k in range(11, -1, -1):
        mm = (m - 1 - k) % 12 + 1
        yy = y + (m - 1 - k) // 12
        label = f"{yy:04d}-{mm:02d}"
        s, e = month_bounds(label, tz)
        js = _jobs(db, r, s, e)
        history.append({"month": label, "core_hours": round(sum(j.core_hours for j in js), 2),
                        "gpu_hours": round(sum(j.gpu_hours for j in js), 2)})
    return {"month": month, "rows": rows, "total_core_hours": round(sum(x["core_hours"] for x in rows), 2),
            "total_gpu_hours": round(sum(x["gpu_hours"] for x in rows), 2), "allocation": r.monthly_core_hours,
            "history": history}


@router.get("/usage.csv")
def usage_csv(resource_id: int, month: str | None = None, db: Session = Depends(get_db),
              settings: Settings = Depends(get_settings)):
    """Per-person and per-account report (for reports to funding agencies and HPC centers)."""
    u = usage(resource_id, month, "user", db, settings)
    a = usage(resource_id, month, "account", db, settings)
    r = _res(db, resource_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"{r.name} — uso em {u['month']}"])
    w.writerow(["pessoa", "core-horas", "GPU-horas", "jobs", "cota core-h"])
    for x in u["rows"]:
        w.writerow([x["name"], x["core_hours"], x["gpu_hours"], x["jobs"], x["quota_core_hours"] or ""])
    w.writerow([])
    w.writerow(["conta/projeto", "core-horas", "GPU-horas", "jobs"])
    for x in a["rows"]:
        w.writerow([x["name"], x["core_hours"], x["gpu_hours"], x["jobs"]])
    w.writerow([])
    w.writerow(["total", u["total_core_hours"], u["total_gpu_hours"]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": attachment_header(f"computacao_{r.name}_{u['month']}.csv")})


# ---------------------------------------------------------------- quota alerts


def check_quotas(db: Session, r: ComputeResource, tz: ZoneInfo) -> int:
    """Warn a person (and lab staff at 100 %) once per month at 80 % and 100 % of the quota."""
    month = this_month(tz)
    start, end = month_bounds(month, tz)
    jobs = None
    n = 0
    for q in db.scalars(select(ComputeQuota).where(ComputeQuota.resource_id == r.id, ComputeQuota.core_hours.is_not(None))):
        if not q.core_hours:
            continue
        if jobs is None:
            jobs = _jobs(db, r, start, end)
        used, _ = _usage_of(jobs, q.user_id)
        pct = used / q.core_hours * 100
        level = 100 if pct >= 100 else 80 if pct >= 80 else 0
        prev = int(q.alerted.split(":")[1]) if q.alerted.startswith(month + ":") else 0
        if level > prev:
            people = [q.user] + (r.lab.users_with("head") if level == 100 else [])
            notify(db, people, f"compute.quota{level}", "/compute", lab=r.lab.code, resource=r.name, user=q.user.display_name,
                   used=f"{used:.0f}", quota=f"{q.core_hours:.0f}")
            q.alerted = f"{month}:{level}"
            n += 1
    return n


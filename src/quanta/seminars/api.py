"""Seminars: schedule, attendance, slides, speaker rotation, reminders; they flow into everyone's calendar."""

from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import audit, current_user, get_db, get_settings, send_notifications_later
from ..core.models import User
from ..core.notify import notify
from ..db import utcnow
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import Lab, LabMembership
from ..notebook import storage
from ..notebook.render import render_markdown
from .models import Seminar, SeminarAttendance, SeminarFile

router = APIRouter(prefix="/api/seminars", dependencies=[Depends(current_user)])
Kind = Literal["seminar", "journal_club", "group_meeting", "defense", "qualifying", "course", "colloquium", "other"]


# ---------------------------------------------------------------- who sees / attends


def visible(s: Seminar, user: User) -> bool:
    return s.open or user.can("admin") or lab_role(s.lab, user) is not None


def can_edit(s: Seminar, user: User) -> bool:
    return user.id in (s.created_by_id, s.speaker_id) or is_lab_staff(s.lab, user)


def attendees(db: Session, s: Seminar) -> list[User]:
    """Lab members unless they said no; plus anyone who said yes (open seminars); plus the speaker."""
    answers = {a.user_id: a.status for a in db.scalars(select(SeminarAttendance).where(SeminarAttendance.seminar_id == s.id))}
    people = {m.user.id: m.user for m in s.lab.memberships if m.user.active and answers.get(m.user_id) != "no"}
    for uid, st in answers.items():
        if st == "yes" and uid not in people:
            u = db.get(User, uid)
            if u:
                people[uid] = u
    if s.speaker and s.speaker.id not in people:
        people[s.speaker.id] = s.speaker
    return list(people.values())


def seminars_for(db: Session, user: User, start: datetime, end: datetime) -> list[Seminar]:
    """Seminars that belong in this person's calendar."""
    my_labs = select(LabMembership.lab_id).where(LabMembership.user_id == user.id)
    said = {a.seminar_id: a.status for a in db.scalars(select(SeminarAttendance).where(SeminarAttendance.user_id == user.id))}
    rows = db.scalars(select(Seminar).where(
        Seminar.status == "scheduled", Seminar.end > start, Seminar.start < end,
        or_(Seminar.lab_id.in_(my_labs), Seminar.open.is_(True), Seminar.speaker_id == user.id)))
    out = []
    for s in rows:
        st = said.get(s.id)
        member = any(m.user_id == user.id for m in s.lab.memberships)
        if s.speaker_id == user.id or st == "yes" or (member and st != "no"):
            out.append(s)
    return out


def speaker_label(s: Seminar) -> str:
    name = s.speaker.display_name if s.speaker else s.speaker_name
    return f"{name} ({s.speaker_affiliation})" if s.speaker_affiliation and name else name


def _out(db: Session, s: Seminar, user: User) -> dict:
    mine = db.scalar(select(SeminarAttendance.status).where(SeminarAttendance.seminar_id == s.id, SeminarAttendance.user_id == user.id))
    member = lab_role(s.lab, user) is not None
    return {
        "id": s.id, "lab_id": s.lab_id, "lab_code": s.lab.code, "kind": s.kind, "title": s.title,
        "speaker": {"id": s.speaker.id, "name": s.speaker.display_name} if s.speaker else None,
        "speaker_name": s.speaker_name, "speaker_affiliation": s.speaker_affiliation, "speaker_label": speaker_label(s),
        "start": s.start, "end": s.end, "location": s.location, "online_url": s.online_url, "abstract": s.abstract, "abstract_html": render_markdown(s.abstract) if s.abstract else "",
        "open": s.open, "status": s.status, "can_edit": can_edit(s, user),
        "attending": mine or ("yes" if member or s.speaker_id == user.id else None),
        "attendees": len(attendees(db, s)),
        "files": [{"id": f.id, "kind": f.kind, "filename": f.filename, "size": f.size} for f in s.files],
        "created_by": s.created_by.display_name if s.created_by else None,
    }


def _get(db: Session, sid: int, user: User) -> Seminar:
    s = db.get(Seminar, sid)
    if s is None or not visible(s, user):
        raise HTTPException(404, "seminar not found")
    return s


def _when(s: Seminar, tz: str) -> str:
    from zoneinfo import ZoneInfo

    return s.start.astimezone(ZoneInfo(tz)).strftime("%d/%m %H:%M")


# ---------------------------------------------------------------- schemas


class SeminarIn(BaseModel):
    lab_id: int
    kind: Kind = "seminar"
    title: str = Field(min_length=1, max_length=300)
    speaker_id: int | None = None
    speaker_name: str = Field("", max_length=200)
    speaker_affiliation: str = Field("", max_length=200)
    start: datetime
    end: datetime
    location: str = Field("", max_length=200)
    online_url: str = Field("", max_length=500, pattern=r"^(https?://\S+)?$")
    abstract: str = Field("", max_length=50_000)
    open: bool = False

    @model_validator(mode="after")
    def _check(self):
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("times must include a time zone")
        if self.end <= self.start:
            raise ValueError("end must be after start")
        if self.end - self.start > timedelta(days=7):
            raise ValueError("a seminar can't last more than a week")
        return self


class RsvpIn(BaseModel):
    status: Literal["yes", "no"]


# ---------------------------------------------------------------- endpoints


@router.get("")
def list_seminars(lab_id: int | None = None, past: bool = False, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    now = utcnow()
    stmt = select(Seminar)
    stmt = stmt.where(Seminar.end < now).order_by(Seminar.start.desc()) if past else stmt.where(Seminar.end >= now).order_by(Seminar.start)
    if lab_id:
        stmt = stmt.where(Seminar.lab_id == lab_id)
    return [_out(db, s, user) for s in db.scalars(stmt.limit(300)) if visible(s, user)]


@router.post("", status_code=201)
def create(data: SeminarIn, _n=Depends(send_notifications_later), user: User = Depends(current_user),
           db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    lab = db.get(Lab, data.lab_id)
    if lab is None:
        raise HTTPException(404, "lab not found")
    if not (user.can("admin") or lab_role(lab, user)):
        raise HTTPException(403, "only members of the lab can schedule its seminars")
    if data.speaker_id is None and not data.speaker_name.strip():
        raise HTTPException(422, "who is speaking? choose a person or type a name")
    if data.speaker_id and db.get(User, data.speaker_id) is None:
        raise HTTPException(422, "speaker not found")
    s = Seminar(**data.model_dump(), created_by_id=user.id)
    db.add(s)
    db.flush()
    notify(db, [u for u in attendees(db, s) if u.id != user.id], "seminar.new", f"/seminars/{s.id}",
           lab=lab.code, title=s.title, speaker=speaker_label(s), when=_when(s, settings.timezone), location=s.location or s.online_url)
    audit(db, user, "seminar.create", s)
    db.commit()
    return _out(db, s, user)


@router.get("/rotation")
def rotation(lab_id: int, kind: Kind = "journal_club", user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Whose turn is it? Lab members ordered by the last time they presented this kind of meeting."""
    lab = db.get(Lab, lab_id)
    if lab is None or not (user.can("admin") or lab_role(lab, user)):
        raise HTTPException(404, "lab not found")
    last: dict[int, datetime] = {}
    count: dict[int, int] = {}
    for s in db.scalars(select(Seminar).where(Seminar.lab_id == lab_id, Seminar.kind == kind, Seminar.status == "scheduled",
                                              Seminar.speaker_id.is_not(None))):
        count[s.speaker_id] = count.get(s.speaker_id, 0) + 1
        if s.speaker_id not in last or s.start > last[s.speaker_id]:
            last[s.speaker_id] = s.start
    people = [m.user for m in lab.memberships if m.user.active]
    never = datetime.min.replace(tzinfo=utcnow().tzinfo)
    people.sort(key=lambda u: (last.get(u.id, never), u.display_name.lower()))
    return [{"user": {"id": u.id, "name": u.display_name}, "last": last.get(u.id), "times": count.get(u.id, 0)} for u in people]


@router.get("/{sid}")
def get_one(sid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _out(db, _get(db, sid, user), user)


@router.put("/{sid}")
def update(sid: int, data: SeminarIn, _n=Depends(send_notifications_later), user: User = Depends(current_user),
           db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    s = _get(db, sid, user)
    if not can_edit(s, user):
        raise HTTPException(403, "only who scheduled it, the speaker or lab staff can change it")
    if data.lab_id != s.lab_id:
        raise HTTPException(422, "seminars can't change lab")
    moved = (data.start, data.end, data.location) != (s.start, s.end, s.location)
    for k, v in data.model_dump().items():
        setattr(s, k, v)
    s.updated_at = utcnow()
    if moved:
        s.reminded_at = None
        notify(db, [u for u in attendees(db, s) if u.id != user.id], "seminar.changed", f"/seminars/{s.id}",
               lab=s.lab.code, title=s.title, when=_when(s, settings.timezone), location=s.location or s.online_url)
    db.commit()
    return _out(db, s, user)


@router.post("/{sid}/cancel")
def cancel(sid: int, _n=Depends(send_notifications_later), user: User = Depends(current_user), db: Session = Depends(get_db),
           settings: Settings = Depends(get_settings)):
    s = _get(db, sid, user)
    if not can_edit(s, user):
        raise HTTPException(403, "only who scheduled it, the speaker or lab staff can cancel it")
    if s.status == "cancelled":
        return _out(db, s, user)
    people = attendees(db, s)
    s.status = "cancelled"
    notify(db, [u for u in people if u.id != user.id], "seminar.cancelled", f"/seminars/{s.id}",
           lab=s.lab.code, title=s.title, when=_when(s, settings.timezone))
    audit(db, user, "seminar.cancel", s)
    db.commit()
    return _out(db, s, user)


@router.delete("/{sid}", status_code=204)
def delete(sid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _get(db, sid, user)
    if not can_edit(s, user):
        raise HTTPException(403, "only who scheduled it, the speaker or lab staff can delete it")
    db.delete(s)
    db.commit()


@router.post("/{sid}/rsvp")
def rsvp(sid: int, data: RsvpIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = _get(db, sid, user)
    a = db.scalar(select(SeminarAttendance).where(SeminarAttendance.seminar_id == s.id, SeminarAttendance.user_id == user.id))
    if a is None:
        db.add(SeminarAttendance(seminar_id=s.id, user_id=user.id, status=data.status))
    else:
        a.status = data.status
    db.commit()
    return _out(db, s, user)


@router.post("/{sid}/files", status_code=201)
def add_file(sid: int, file: UploadFile, kind: Literal["slides", "paper", "other"] = "slides",
             user: User = Depends(current_user), db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    s = _get(db, sid, user)
    if not can_edit(s, user):
        raise HTTPException(403, "only who scheduled it, the speaker or lab staff can attach files")
    sha, size = storage.store(settings.attachments_dir, file.file)
    name = (file.filename or "arquivo").replace("\\", "/").rsplit("/", 1)[-1][:255]
    s.files.append(SeminarFile(kind=kind, filename=name, sha256=sha, size=size, uploaded_by_id=user.id,
                               media_type=file.content_type or "application/octet-stream"))
    db.commit()
    return _out(db, s, user)


@router.get("/files/{fid}")
def get_file(fid: int, user: User = Depends(current_user), db: Session = Depends(get_db),
             settings: Settings = Depends(get_settings)):
    f = db.get(SeminarFile, fid)
    if f is None:
        raise HTTPException(404, "file not found")
    _get(db, f.seminar_id, user)
    inline = f.media_type in ("application/pdf", "image/png", "image/jpeg")
    return FileResponse(storage.path_for(settings.attachments_dir, f.sha256), filename=f.filename,
                        media_type=f.media_type if inline else "application/octet-stream",
                        content_disposition_type="inline" if inline else "attachment",
                        headers={"X-Content-Type-Options": "nosniff"})


@router.delete("/files/{fid}", status_code=204)
def delete_file(fid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = db.get(SeminarFile, fid)
    if f is None:
        raise HTTPException(404, "file not found")
    s = _get(db, f.seminar_id, user)
    if not can_edit(s, user):
        raise HTTPException(403, "not allowed")
    db.delete(f)
    db.commit()


# ---------------------------------------------------------------- reminders


def send_reminders(db: Session, settings: Settings, now: datetime | None = None) -> int:
    """One reminder, about a day before (sent by the hourly worker)."""
    now = now or utcnow()
    n = 0
    for s in db.scalars(select(Seminar).where(Seminar.status == "scheduled", Seminar.reminded_at.is_(None),
                                              Seminar.start > now, Seminar.start <= now + timedelta(hours=24))):
        notify(db, attendees(db, s), "seminar.reminder", f"/seminars/{s.id}", lab=s.lab.code, title=s.title,
               speaker=speaker_label(s), when=_when(s, settings.timezone), location=s.location or s.online_url)
        s.reminded_at = now
        n += 1
    db.commit()
    return n

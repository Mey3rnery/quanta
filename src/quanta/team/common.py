"""Shared by the group-management modules: who may do what, and the optional file of a record."""

from datetime import date as Day
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.deps import send_notifications_later
from ..core.models import User
from ..labs.api import is_lab_staff, lab_role
from ..labs.models import Lab, LabMembership
from ..notebook import storage


def mails(request: Request, background: BackgroundTasks) -> None:
    """E-mails go out after any request that may have queued a notification."""
    if request.method != "GET":
        send_notifications_later(request, background)


def today_in(settings: Settings) -> Day:
    return datetime.now(ZoneInfo(settings.timezone)).date()


def person(u: User | None) -> dict | None:
    return {"id": u.id, "name": u.display_name, "username": u.username} if u else None


def lab_for(db: Session, user: User, lab_id: int, staff: bool = False) -> Lab:
    lab = db.get(Lab, lab_id)
    if lab is None or not (user.can("admin") or lab_role(lab, user)):
        raise HTTPException(404, "laboratório não encontrado")
    if staff and not is_lab_staff(lab, user):
        raise HTTPException(403, "só o técnico ou o chefe do laboratório pode fazer isso")
    return lab


def my_labs(db: Session, user: User, staff: bool = False) -> list[Lab]:
    """Laboratories the person belongs to (or runs). Being the server's admin doesn't put anyone in a laboratory."""
    stmt = select(Lab).join(LabMembership).where(LabMembership.user_id == user.id)
    if staff:
        stmt = stmt.where(LabMembership.role.in_(("head", "technician")))
    return list(db.scalars(stmt.order_by(Lab.code)))


def member_of(db: Session, lab: Lab, user_id: int) -> User:
    m = next((m for m in lab.memberships if m.user_id == user_id and m.user.active), None)
    if m is None:
        raise HTTPException(422, "essa pessoa não é deste laboratório")
    return m.user


def staff_of(lab: Lab) -> list[User]:
    return lab.users_with("technician", "head")


def keep_file(row, file: UploadFile | None, settings: Settings) -> bool:
    if file is None or not file.filename:
        return False
    row.sha256, _ = storage.store(settings.attachments_dir, file.file)
    row.filename = file.filename.replace("\\", "/").rsplit("/", 1)[-1][:255]
    row.media_type = (file.content_type or "application/octet-stream")[:100]
    return True


def send_file(row, settings: Settings) -> FileResponse:
    if row is None or not row.sha256:
        raise HTTPException(404, "arquivo não encontrado")
    inline = row.media_type in ("application/pdf", "image/png", "image/jpeg", "image/webp")
    return FileResponse(storage.path_for(settings.attachments_dir, row.sha256), filename=row.filename,
                        media_type=row.media_type if inline else "application/octet-stream",
                        content_disposition_type="inline" if inline else "attachment", headers={"X-Content-Type-Options": "nosniff"})



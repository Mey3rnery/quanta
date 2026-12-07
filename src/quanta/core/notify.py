"""Notifications: stored in the database for the in-app bell, and e-mailed when SMTP is set.

Each notification stores a `kind` plus parameters, not rendered text, so the web UI can
show it in the reader's language. E-mails are rendered here with the same idea.
"""

import logging
import smtplib
import ssl
import threading
from datetime import datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..config import Settings
from ..db import utcnow
from .models import Notification, User

log = logging.getLogger("uvicorn.error")
_delivery_lock = threading.Lock()  # background tasks may overlap; never double-send

# Subject / body templates for e-mails. The web UI has its own copy in the locale files.
EMAIL_TEXT: dict[str, dict[str, tuple[str, str]]] = {
    "pt-BR": {
        "booking.requested": (
            "Pedido de reserva: {equipment}",
            "{user} pediu para usar {equipment} ({lab}) de {start} até {end}.\n"
            "Motivo: {purpose}\n\nAprove ou recuse em:",
        ),
        "booking.approved": (
            "Reserva aprovada: {equipment}",
            "Sua reserva de {equipment} de {start} até {end} foi aprovada por {by}.",
        ),
        "booking.rejected": (
            "Reserva recusada: {equipment}",
            "Sua reserva de {equipment} de {start} até {end} foi recusada por {by}.\n"
            "Observação: {note}",
        ),
        "booking.cancelled": (
            "Reserva cancelada: {equipment}",
            "A reserva de {equipment} ({user}) de {start} até {end} foi cancelada por {by}.\n"
            "Observação: {note}",
        ),
        "booking.head_info": (
            "[{lab}] Nova reserva: {equipment}",
            "Para seu conhecimento: {user} vai usar {equipment} de {start} até {end} "
            "(aprovado por {by}).\nMotivo: {purpose}",
        ),
        "training.granted": (
            "Você foi habilitado em {equipment}",
            "{by} registrou que você tem treinamento para usar {equipment}.",
        ),
    },
    "en": {
        "booking.requested": (
            "Booking request: {equipment}",
            "{user} asked to use {equipment} ({lab}) from {start} to {end}.\n"
            "Purpose: {purpose}\n\nApprove or reject at:",
        ),
        "booking.approved": (
            "Booking approved: {equipment}",
            "Your booking of {equipment} from {start} to {end} was approved by {by}.",
        ),
        "booking.rejected": (
            "Booking rejected: {equipment}",
            "Your booking of {equipment} from {start} to {end} was rejected by {by}.\nNote: {note}",
        ),
        "booking.cancelled": (
            "Booking cancelled: {equipment}",
            "The booking of {equipment} ({user}) from {start} to {end} was cancelled by {by}.\n"
            "Note: {note}",
        ),
        "booking.head_info": (
            "[{lab}] New booking: {equipment}",
            "For your information: {user} will use {equipment} from {start} to {end} "
            "(approved by {by}).\nPurpose: {purpose}",
        ),
        "training.granted": (
            "You are now authorized on {equipment}",
            "{by} recorded that you are trained to use {equipment}.",
        ),
    },
}


def notify(db: Session, users: list[User], kind: str, link: str = "", **params) -> list[Notification]:
    """Queue a notification for each user (deduplicated). Caller commits."""
    out, seen = [], set()
    for u in users:
        if u is None or u.id in seen or not u.active or u.peer_id is not None:
            continue
        seen.add(u.id)
        n = Notification(user_id=u.id, kind=kind, link=link, params=_jsonable(params))
        db.add(n)
        out.append(n)
    return out


def _jsonable(params: dict) -> dict:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in params.items()}


def _fmt_dt(value: str, settings: Settings, locale: str) -> str:
    dt = datetime.fromisoformat(value).astimezone(ZoneInfo(settings.timezone))
    return dt.strftime("%d/%m/%Y %H:%M" if locale == "pt-BR" else "%Y-%m-%d %H:%M")


def render_email(n: Notification, user: User, settings: Settings) -> tuple[str, str]:
    texts = EMAIL_TEXT.get(user.locale, EMAIL_TEXT["en"])
    subject_t, body_t = texts.get(n.kind, ("{kind}", "{kind}"))
    params = {"kind": n.kind, "note": "-", "purpose": "-", **n.params}
    for key in ("start", "end"):
        if key in params:
            params[key] = _fmt_dt(params[key], settings, user.locale)
    params = {k: (v if v not in ("", None) else "-") for k, v in params.items()}
    body = body_t.format_map(_Default(params))
    if n.link:
        body += f"\n{settings.public_url}{n.link}"
    body += "\n\n— Quanta"
    return "Quanta: " + subject_t.format_map(_Default(params)), body


class _Default(dict):
    def __missing__(self, key):
        return "-"


def send_email(settings: Settings, to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    ctx = ssl.create_default_context()
    if settings.smtp_security == "ssl":
        server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ctx, timeout=20)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
        if settings.smtp_security == "starttls":
            server.starttls(context=ctx)
    with server:
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


def deliver_pending_emails(factory: sessionmaker[Session], settings: Settings) -> int:
    """Send every not-yet-emailed notification. Run after the request commits."""
    if not settings.email_enabled:
        return 0
    with _delivery_lock:
        return _deliver(factory, settings)


def _deliver(factory: sessionmaker[Session], settings: Settings) -> int:
    sent = 0
    with factory() as db:
        rows = db.execute(
            select(Notification, User)
            .join(User, User.id == Notification.user_id)
            .where(Notification.emailed_at.is_(None))
            .order_by(Notification.id)
            .limit(200)
        ).all()
        for n, user in rows:
            if user.email:
                try:
                    send_email(settings, user.email, *render_email(n, user, settings))
                    sent += 1
                except Exception as e:  # network/auth problems must not break the app
                    log.warning("e-mail to %s failed: %s", user.email, e)
                    continue
            n.emailed_at = utcnow()  # also marks users without an address as done
        db.commit()
    return sent

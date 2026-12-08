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
        "entry.mentioned": (
            "{by} citou você: {title}",
            "{by} citou você na entrada \"{title}\" do caderno.",
        ),
        "entry.commented": (
            "Comentário na sua entrada: {title}",
            "{by} comentou a sua entrada \"{title}\".",
        ),
        "entry.witness_requested": (
            "Pedido de assinatura como testemunha: {title}",
            "{by} assinou a entrada \"{title}\" do caderno e pediu que você a leia e assine como testemunha.",
        ),
        "entry.witnessed": (
            "Entrada assinada pela testemunha: {title}",
            "{by} assinou como testemunha a entrada \"{title}\".",
        ),
        "entry.witness_declined": (
            "Testemunha recusou: {title}",
            "{by} recusou assinar a entrada \"{title}\" como testemunha.\nMotivo: {note}",
        ),
        "maintenance.due_soon": (
            "[{lab}] Manutenção chegando: {equipment}",
            "O plano \"{plan}\" de {equipment} vence em breve (data: {due}; horas restantes: {hours_left}).",
        ),
        "maintenance.overdue": (
            "[{lab}] Manutenção vencida: {equipment}",
            "O plano \"{plan}\" de {equipment} está vencido (data: {due}; horas restantes: {hours_left}).",
        ),
        "ticket.opened": (
            "[{lab}] Problema reportado: {equipment}",
            "{user} reportou um problema em {equipment} (gravidade: {severity}):\n{title}",
        ),
        "ticket.updated": (
            "Chamado atualizado: {title}",
            "O chamado \"{title}\" de {equipment} mudou para: {status} ({user}).",
        ),
        "ticket.resolved": (
            "Chamado resolvido: {title}",
            "O problema \"{title}\" de {equipment} foi resolvido por {user}.",
        ),
        "ticket.comment": (
            "Novo comentário: {title}",
            "{user} comentou no chamado \"{title}\" de {equipment}.",
        ),
        "sensor.warn": (
            "[{lab}] Atenção: {channel} em {equipment}",
            "{channel} de {equipment} saiu da faixa normal: {value} {unit}.",
        ),
        "sensor.alarm": (
            "[{lab}] ALARME: {channel} em {equipment}",
            "{channel} de {equipment} passou do limite de alarme: {value} {unit}.",
        ),
        "sensor.late": (
            "[{lab}] Leitura pendente: {channel} em {equipment}",
            "A leitura de {channel} ({equipment}) deveria ser feita a cada {hours} h e está atrasada. Registre o valor no Quanta.",
        ),
        "cryo.requested": (
            "[{lab}] Pedido de {gas}: {amount}",
            "{user} pediu {amount} de {gas} para {when}.",
        ),
        "cryo.delivered": (
            "[{lab}] {gas} entregue: {amount}",
            "{user} marcou seu pedido de {gas} como entregue ({amount}).",
        ),
        "gas.return_soon": ("[{lab}] Devolver cilindro {code} ({gas})", "O cilindro alugado {code} ({gas}) deve ser devolvido até {date}."),
        "gas.return_overdue": ("[{lab}] Devolução atrasada: {code} ({gas})", "O cilindro alugado {code} ({gas}) deveria ter sido devolvido em {date}."),
        "gas.test_soon": ("[{lab}] Inspeção do cilindro {code}", "O teste/inspeção de {code} ({gas}) vence em {date}."),
        "gas.test_overdue": ("[{lab}] Inspeção vencida: {code}", "O teste/inspeção de {code} ({gas}) venceu em {date}. Não use até regularizar."),
        "compute.quota80": ("[{lab}] 80% da cota em {resource}", "{user} já usou {used} de {quota} core-horas este mês em {resource}."),
        "compute.quota100": ("[{lab}] Cota esgotada em {resource}", "{user} usou {used} core-horas este mês em {resource} (cota: {quota})."),
        "seminar.new": ("[{lab}] Seminário: {title}", "{speaker} — {title}\n{when} · {location}"),
        "seminar.changed": ("[{lab}] Seminário alterado: {title}", "Novo horário/local: {when} · {location}"),
        "seminar.cancelled": ("[{lab}] Cancelado: {title}", "O seminário de {when} foi cancelado."),
        "seminar.reminder": ("[{lab}] Amanhã/hoje: {title}", "{speaker} — {title}\n{when} · {location}"),
        "sensor.recovered": (
            "[{lab}] Normalizado: {channel} em {equipment}",
            "{channel} de {equipment} voltou ao normal: {value} {unit}.",
        ),
        "equipment.unavailable": (
            "[{lab}] {equipment} fora de serviço",
            "{equipment} foi colocado fora de serviço por {by}: {note}\nVocê tem uma reserva nele; "
            "aguarde contato do técnico ou cancele a reserva.",
        ),
        "inventory.leak_test_soon": ("[{lab}] Teste de fuga: {item}", "O teste de fuga da fonte {item} ({code}) vence em breve."),
        "inventory.leak_test_overdue": ("[{lab}] Teste de fuga vencido: {item}", "O teste de fuga da fonte {item} ({code}) está vencido."),
        "inventory.low": (
            "[{lab}] Estoque baixo: {item}",
            "{item} ({code}) está abaixo do mínimo: restam {quantity}.",
        ),
        "inventory.expiring": (
            "[{lab}] Validade próxima: {item}",
            "{item} ({code}) vence em {expiry}.",
        ),
        "inventory.expired": (
            "[{lab}] Vencido: {item}",
            "{item} ({code}) venceu em {expiry}. Verifique o descarte.",
        ),
        "inventory.order_requested": (
            "[{lab}] Pedido de compra: {item}",
            "{user} pediu a compra de {item}. Veja as cotações e aprove ou recuse no Quanta.",
        ),
        "inventory.order_status": (
            "[{lab}] Pedido {status_pt}: {item}",
            "Seu pedido de compra de {item} foi marcado como {status_pt} por {by}.",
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
        "entry.mentioned": (
            "{by} mentioned you: {title}",
            "{by} mentioned you in the notebook entry \"{title}\".",
        ),
        "entry.commented": (
            "Comment on your entry: {title}",
            "{by} commented on your entry \"{title}\".",
        ),
        "entry.witness_requested": (
            "Asked to witness: {title}",
            "{by} signed the notebook entry \"{title}\" and asks you to read it and sign as a witness.",
        ),
        "entry.witnessed": (
            "Entry signed by the witness: {title}",
            "{by} signed the entry \"{title}\" as a witness.",
        ),
        "entry.witness_declined": (
            "Witness declined: {title}",
            "{by} declined to sign the entry \"{title}\" as a witness.\nReason: {note}",
        ),
        "maintenance.due_soon": (
            "[{lab}] Maintenance coming up: {equipment}",
            "Plan \"{plan}\" for {equipment} is due soon (date: {due}; hours left: {hours_left}).",
        ),
        "maintenance.overdue": (
            "[{lab}] Maintenance overdue: {equipment}",
            "Plan \"{plan}\" for {equipment} is overdue (date: {due}; hours left: {hours_left}).",
        ),
        "ticket.opened": (
            "[{lab}] Problem reported: {equipment}",
            "{user} reported a problem on {equipment} (severity: {severity}):\n{title}",
        ),
        "ticket.updated": (
            "Ticket updated: {title}",
            "Ticket \"{title}\" for {equipment} changed to: {status} ({user}).",
        ),
        "ticket.resolved": (
            "Ticket resolved: {title}",
            "The problem \"{title}\" on {equipment} was resolved by {user}.",
        ),
        "ticket.comment": (
            "New comment: {title}",
            "{user} commented on ticket \"{title}\" for {equipment}.",
        ),
        "sensor.warn": (
            "[{lab}] Warning: {channel} on {equipment}",
            "{channel} on {equipment} left its normal range: {value} {unit}.",
        ),
        "sensor.alarm": (
            "[{lab}] ALARM: {channel} on {equipment}",
            "{channel} on {equipment} crossed its alarm limit: {value} {unit}.",
        ),
        "sensor.late": (
            "[{lab}] Reading due: {channel} on {equipment}",
            "{channel} ({equipment}) should be read every {hours} h and is overdue. Record the value in Quanta.",
        ),
        "cryo.requested": (
            "[{lab}] {gas} request: {amount}",
            "{user} asked for {amount} of {gas} for {when}.",
        ),
        "cryo.delivered": (
            "[{lab}] {gas} delivered: {amount}",
            "{user} marked your {gas} request as delivered ({amount}).",
        ),
        "gas.return_soon": ("[{lab}] Return cylinder {code} ({gas})", "Rented cylinder {code} ({gas}) is due back by {date}."),
        "gas.return_overdue": ("[{lab}] Return overdue: {code} ({gas})", "Rented cylinder {code} ({gas}) was due back on {date}."),
        "gas.test_soon": ("[{lab}] Cylinder {code} inspection", "The test/inspection of {code} ({gas}) is due on {date}."),
        "gas.test_overdue": ("[{lab}] Inspection overdue: {code}", "The test/inspection of {code} ({gas}) expired on {date}. Don't use it until renewed."),
        "compute.quota80": ("[{lab}] 80% of quota on {resource}", "{user} has used {used} of {quota} core-hours this month on {resource}."),
        "compute.quota100": ("[{lab}] Quota used up on {resource}", "{user} used {used} core-hours this month on {resource} (quota: {quota})."),
        "seminar.new": ("[{lab}] Seminar: {title}", "{speaker} — {title}\n{when} · {location}"),
        "seminar.changed": ("[{lab}] Seminar changed: {title}", "New time/place: {when} · {location}"),
        "seminar.cancelled": ("[{lab}] Cancelled: {title}", "The seminar on {when} was cancelled."),
        "seminar.reminder": ("[{lab}] Coming up: {title}", "{speaker} — {title}\n{when} · {location}"),
        "sensor.recovered": (
            "[{lab}] Back to normal: {channel} on {equipment}",
            "{channel} on {equipment} is back to normal: {value} {unit}.",
        ),
        "equipment.unavailable": (
            "[{lab}] {equipment} out of service",
            "{equipment} was taken out of service by {by}: {note}\nYou have a booking on it; "
            "wait for the technician or cancel the booking.",
        ),
        "inventory.leak_test_soon": ("[{lab}] Leak test: {item}", "The leak test of source {item} ({code}) is due soon."),
        "inventory.leak_test_overdue": ("[{lab}] Leak test overdue: {item}", "The leak test of source {item} ({code}) is overdue."),
        "inventory.low": (
            "[{lab}] Low stock: {item}",
            "{item} ({code}) is below the minimum: {quantity} left.",
        ),
        "inventory.expiring": (
            "[{lab}] Expiring soon: {item}",
            "{item} ({code}) expires on {expiry}.",
        ),
        "inventory.expired": (
            "[{lab}] Expired: {item}",
            "{item} ({code}) expired on {expiry}. Check disposal.",
        ),
        "inventory.order_requested": (
            "[{lab}] Purchase request: {item}",
            "{user} asked to buy {item}. Check the quotes and approve or decline it in Quanta.",
        ),
        "inventory.order_status": (
            "[{lab}] Order {status_en}: {item}",
            "Your purchase request for {item} was marked as {status_en} by {by}.",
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
    for key in ("start", "end", "due"):
        if params.get(key):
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

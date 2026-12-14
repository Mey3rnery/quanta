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
        "entry.shared": (
            "{by} compartilhou uma página com você: {title}",
            "{by} compartilhou a página \"{title}\" do caderno com você.",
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
        "entry.given": ("{by} passou páginas do caderno para você", "{by} passou {n} página(s) do caderno para você, começando por \"{title}\". Agora elas são suas; quem escreveu cada versão continua registrado."),
        "booking.freed": ("Vagou: {equipment}", "O horário que você esperava em {equipment} ({lab}), de {start} até {end}, ficou livre. Quem reservar primeiro fica com ele."),
        "chat.mention": ("{by} falou com você no chat", "{by} citou você em {where}:\n{text}"),
        "project.added": ("{by} colocou você no projeto {title}", "{by} colocou você na equipe do projeto \"{title}\". A equipe vê as páginas do caderno que ficam dentro dele; o resto do seu caderno continua privado."),
        "task.assigned": ("Tarefa para você: {title}", "{by} passou a você a tarefa \"{title}\"."),
        "task.review": ("Para revisar: {title}", "{by} terminou \"{title}\" e espera a sua revisão."),
        "task.done": ("Concluída: {title}", "{by} concluiu \"{title}\"."),
        "mentorship.asked": ("{by} quer registrar uma orientação com você", "{by} registrou uma orientação com você. Aceite ou recuse em:"),
        "mentorship.added": ("{by} registrou que orienta você", "{by} registrou que orienta você. Isso não abre o seu caderno: só o que está num projeto em comum ou o que você compartilhar."),
        "mentorship.accepted": ("{by} aceitou a orientação", "{by} aceitou a orientação."),
        "mentorship.ended": ("{by} encerrou a orientação", "{by} encerrou a orientação registrada no Quanta."),
        "deadline.added": ("Novo prazo: {date}", "{by} marcou um prazo para você em {date}: {title}."),
        "meeting.added": ("Reunião com {by}: {start}", "{by} marcou uma reunião de orientação para {start}."),
        "review.asked": ("{by} pediu a sua revisão: {title}", "{by} enviou a página \"{title}\" para você ler e aprovar ou pedir mudanças."),
        "review.approved": ("Aprovada: {title}", "{by} aprovou a página \"{title}\"."),
        "review.changes": ("Mudanças pedidas: {title}", "{by} leu \"{title}\" e pediu mudanças."),
        "training.asked": ("[{lab}] Pedido de treinamento: {equipment}", "{user} pediu treinamento em {equipment}."),
        "training.refused": ("Pedido de treinamento recusado: {equipment}", "{by} recusou o seu pedido de treinamento em {equipment}.\nObservação: {note}"),
        "notice.posted": ("[{lab}] {title}", "{by} publicou um aviso no mural: {title}"),
        "loan.added": ("Empréstimo em seu nome: {what}", "{by} registrou que {what} está com você. Devolver até: {date}"),
        "checklist.in": ("[{lab}] Boas-vindas: sua lista de chegada", "{by} preparou a lista do que fazer na sua chegada ao laboratório."),
        "checklist.out": ("[{lab}] Sua lista de saída", "{by} preparou a lista do que falta antes da sua saída do laboratório."),
        "checklist.complete": ("[{lab}] Lista completa: {user}", "Todos os itens da lista de {user} foram feitos."),
        "handover.received": ("[{lab}] {n} coisas passaram para você", "{by} passou para o seu nome {n} itens ou equipamentos."),
        "incident.reported": ("[{lab}] Ocorrência de segurança registrada", "{user} registrou uma ocorrência de segurança. Veja no Quanta."),
        "document.must_read": ("[{lab}] Leitura obrigatória: {title}", "Leia o documento \"{title}\" e confirme a leitura."),
        "deadline_soon": ("{what_pt} de {user}: {date}", "Faltam {days} dias. {title}"),
        "deadline_late": ("Prazo vencido: {what_pt} de {user}", "O prazo era {date}. {title}"),
        "task_soon": ("Tarefa até {date}: {title}", "A tarefa \"{title}\" termina em {date}."),
        "task_late": ("Tarefa atrasada: {title}", "A tarefa \"{title}\" deveria ter terminado em {date}."),
        "training_soon": ("Treinamento vence em {date}: {title}", "O seu treinamento em {title} vence em {date}."),
        "training_late": ("Treinamento vencido: {title}", "O seu treinamento em {title} venceu em {date}."),
        "document_soon": ("[{lab}] Vence em {date}: {title}", "O documento \"{title}\" vence em {date}."),
        "document_late": ("[{lab}] Documento vencido: {title}", "O documento \"{title}\" venceu em {date}."),
        "loan_soon": ("Devolver até {date}: {title}", "O empréstimo de {title} termina em {date}."),
        "loan_late": ("Devolução atrasada: {title}", "{title} deveria ter sido devolvido em {date}."),
        "grant_soon": ("A verba {title} termina em {date}", "Faltam {days} dias para o fim da verba \"{title}\". Confira o saldo."),
        "quote_late": ("Sem resposta de {who}: {title}", "{who} não respondeu ao pedido de cotação \"{title}\" até {date}. Mande um lembrete ou peça a outro fornecedor."),
        "grant_late": ("A verba {title} terminou", "A verba \"{title}\" terminou em {date}."),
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
        "entry.shared": (
            "{by} shared a page with you: {title}",
            "{by} shared the notebook page \"{title}\" with you.",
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
        "entry.given": ("{by} passed notebook pages to you", "{by} passed {n} notebook page(s) to you, starting with \"{title}\". They are yours now; who wrote each version stays recorded."),
        "booking.freed": ("Free again: {equipment}", "The time you were waiting for at {equipment} ({lab}), from {start} to {end}, is free. The first to book gets it."),
        "chat.mention": ("{by} mentioned you in the chat", "{by} mentioned you in {where}:\n{text}"),
        "project.added": ("{by} added you to the project {title}", "{by} added you to the team of \"{title}\". The team sees the notebook pages kept inside it; the rest of your notebook stays private."),
        "task.assigned": ("Task for you: {title}", "{by} assigned you the task \"{title}\"."),
        "task.review": ("To review: {title}", "{by} finished \"{title}\" and is waiting for your review."),
        "task.done": ("Done: {title}", "{by} completed \"{title}\"."),
        "mentorship.asked": ("{by} wants to register an advising relationship", "{by} registered an advising relationship with you. Accept or decline at:"),
        "mentorship.added": ("{by} registered as your advisor", "{by} registered as your advisor. This doesn't open your notebook: only what is in a shared project or what you share."),
        "mentorship.accepted": ("{by} accepted the advising relationship", "{by} accepted the advising relationship."),
        "mentorship.ended": ("{by} ended the advising relationship", "{by} ended the advising relationship registered in Quanta."),
        "deadline.added": ("New deadline: {date}", "{by} set a deadline for you on {date}: {title}."),
        "meeting.added": ("Meeting with {by}: {start}", "{by} scheduled an advising meeting for {start}."),
        "review.asked": ("{by} asked for your review: {title}", "{by} sent you the page \"{title}\" to read and approve or ask for changes."),
        "review.approved": ("Approved: {title}", "{by} approved the page \"{title}\"."),
        "review.changes": ("Changes requested: {title}", "{by} read \"{title}\" and asked for changes."),
        "training.asked": ("[{lab}] Training request: {equipment}", "{user} asked for training on {equipment}."),
        "training.refused": ("Training request declined: {equipment}", "{by} declined your training request for {equipment}.\nNote: {note}"),
        "notice.posted": ("[{lab}] {title}", "{by} posted a notice: {title}"),
        "loan.added": ("Loan in your name: {what}", "{by} recorded that you have {what}. Return by: {date}"),
        "checklist.in": ("[{lab}] Welcome: your arrival list", "{by} prepared the list of what to do as you join the laboratory."),
        "checklist.out": ("[{lab}] Your departure list", "{by} prepared the list of what is left to do before you leave the laboratory."),
        "checklist.complete": ("[{lab}] List complete: {user}", "Every item on the list of {user} is done."),
        "handover.received": ("[{lab}] {n} things are now yours", "{by} handed you {n} items or instruments."),
        "incident.reported": ("[{lab}] Safety incident reported", "{user} reported a safety incident. See it in Quanta."),
        "document.must_read": ("[{lab}] Required reading: {title}", "Read the document \"{title}\" and confirm that you read it."),
        "deadline_soon": ("{what_en}, {user}: {date}", "{days} days left. {title}"),
        "deadline_late": ("Overdue: {what_en}, {user}", "It was due on {date}. {title}"),
        "task_soon": ("Task due {date}: {title}", "The task \"{title}\" is due on {date}."),
        "task_late": ("Overdue task: {title}", "The task \"{title}\" was due on {date}."),
        "training_soon": ("Training expires on {date}: {title}", "Your training on {title} expires on {date}."),
        "training_late": ("Training expired: {title}", "Your training on {title} expired on {date}."),
        "document_soon": ("[{lab}] Expires on {date}: {title}", "The document \"{title}\" expires on {date}."),
        "document_late": ("[{lab}] Document expired: {title}", "The document \"{title}\" expired on {date}."),
        "loan_soon": ("Return by {date}: {title}", "The loan of {title} ends on {date}."),
        "loan_late": ("Overdue loan: {title}", "{title} should have been returned on {date}."),
        "grant_soon": ("The fund {title} ends on {date}", "{days} days left until the fund \"{title}\" ends. Check what is left."),
        "quote_late": ("No answer from {who}: {title}", "{who} did not answer the quote request \"{title}\" by {date}. Send a reminder or ask somebody else."),
        "grant_late": ("The fund {title} has ended", "The fund \"{title}\" ended on {date}."),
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


def render(n: Notification, user: User, settings: Settings) -> tuple[str, str]:
    """Title and text, in the person's language."""
    texts = EMAIL_TEXT.get(user.locale, EMAIL_TEXT["en"])
    subject_t, body_t = texts.get(n.kind, ("{kind}", "{kind}"))
    params = {"kind": n.kind, "note": "-", "purpose": "-", **n.params}
    for key in ("start", "end", "due"):
        if params.get(key):
            params[key] = _fmt_dt(params[key], settings, user.locale)
    params = {k: (v if v not in ("", None) else "-") for k, v in params.items()}
    return subject_t.format_map(_Default(params)), body_t.format_map(_Default(params))


def render_email(n: Notification, user: User, settings: Settings) -> tuple[str, str]:
    subject, body = render(n, user, settings)
    if n.link:
        body += f"\n{settings.public_url}{n.link}"
    body += "\n\n— Quanta"
    return "Quanta: " + subject, body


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

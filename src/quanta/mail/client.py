"""IMAP/SMTP access for one account. Stateless: each API call opens its own connection."""

import base64
import email
import imaplib
import ipaddress
import re
import smtplib
import socket
import ssl
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from email import policy
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, make_msgid, parsedate_to_datetime

import nh3

TIMEOUT = 20
PAGE = 50

# ---------------------------------------------------------------- provider presets

PRESETS = {
    "gmail.com": ("Gmail", "imap.gmail.com", 993, "ssl", "smtp.gmail.com", 587, "starttls", False),
    "googlemail.com": ("Gmail", "imap.gmail.com", 993, "ssl", "smtp.gmail.com", 587, "starttls", False),
    "outlook.com": ("Outlook", "outlook.office365.com", 993, "ssl", "smtp-mail.outlook.com", 587, "starttls", True),
    "hotmail.com": ("Outlook", "outlook.office365.com", 993, "ssl", "smtp-mail.outlook.com", 587, "starttls", True),
    "live.com": ("Outlook", "outlook.office365.com", 993, "ssl", "smtp-mail.outlook.com", 587, "starttls", True),
    "yahoo.com": ("Yahoo", "imap.mail.yahoo.com", 993, "ssl", "smtp.mail.yahoo.com", 465, "ssl", True),
    "yahoo.com.br": ("Yahoo", "imap.mail.yahoo.com", 993, "ssl", "smtp.mail.yahoo.com", 465, "ssl", True),
    "icloud.com": ("iCloud", "imap.mail.me.com", 993, "ssl", "smtp.mail.me.com", 587, "starttls", True),
    "me.com": ("iCloud", "imap.mail.me.com", 993, "ssl", "smtp.mail.me.com", 587, "starttls", True),
}


def suggest(address: str) -> dict:
    """Server settings guess from the e-mail domain (institutions: imap.<domain>)."""
    domain = address.rsplit("@", 1)[-1].lower().strip()
    if domain in PRESETS:
        name, ih, ip, isec, sh, sp, ssec, save = PRESETS[domain]
    else:
        name, ih, ip, isec, sh, sp, ssec, save = domain, f"imap.{domain}", 993, "ssl", f"smtp.{domain}", 587, "starttls", True
    return {"provider": name, "imap_host": ih, "imap_port": ip, "imap_security": isec,
            "smtp_host": sh, "smtp_port": sp, "smtp_security": ssec, "save_sent": save}


# ---------------------------------------------------------------- safety


class MailError(Exception):
    pass


def check_host(host: str, allow_private: bool) -> None:
    """Refuse to connect to loopback/private addresses (people could probe the lab network)."""
    if allow_private:
        return
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise MailError(f"server {host!r} not found") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise MailError(f"server {host!r} is on a private network; an admin can allow this")


# ---------------------------------------------------------------- IMAP modified UTF-7 (RFC 3501 §5.1.3)


def imap_utf7_decode(s: str) -> str:
    def dec(m: re.Match) -> str:
        chunk = m.group(1)
        if chunk == "":
            return "&"
        b = chunk.replace(",", "/")
        b += "=" * (-len(b) % 4)
        return base64.b64decode(b).decode("utf-16-be")

    return re.sub(r"&([A-Za-z0-9+,]*)-", dec, s)


def imap_utf7_encode(s: str) -> str:
    out, buf = [], []

    def flush():
        if buf:
            b = base64.b64encode("".join(buf).encode("utf-16-be")).decode().rstrip("=").replace("/", ",")
            out.append(f"&{b}-")
            buf.clear()

    for ch in s:
        if 0x20 <= ord(ch) <= 0x7E:
            flush()
            out.append("&-" if ch == "&" else ch)
        else:
            buf.append(ch)
    flush()
    return "".join(out)


def quote_folder(name: str) -> str:
    enc = imap_utf7_encode(name)
    return '"' + enc.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ---------------------------------------------------------------- connections


@dataclass
class Account:
    email: str
    display_name: str
    username: str
    password: str
    imap_host: str
    imap_port: int
    imap_security: str
    smtp_host: str
    smtp_port: int
    smtp_security: str
    save_sent: bool


def _ctx() -> ssl.SSLContext:
    return ssl.create_default_context()


@contextmanager
def imap(acc: Account):
    try:
        if acc.imap_security == "ssl":
            conn = imaplib.IMAP4_SSL(acc.imap_host, acc.imap_port, ssl_context=_ctx(), timeout=TIMEOUT)
        else:
            conn = imaplib.IMAP4(acc.imap_host, acc.imap_port, timeout=TIMEOUT)
            if acc.imap_security == "starttls":
                conn.starttls(ssl_context=_ctx())
        conn.login(acc.username, acc.password)
    except imaplib.IMAP4.error as e:
        raise MailError(f"IMAP login failed: {_txt(e)}") from None
    except (OSError, ssl.SSLError) as e:
        raise MailError(f"can't reach IMAP server {acc.imap_host}:{acc.imap_port}: {e}") from None
    try:
        yield conn
    except imaplib.IMAP4.error as e:
        raise MailError(f"IMAP error: {_txt(e)}") from None
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def _txt(e: Exception) -> str:
    s = str(e)
    return s[2:-1] if s.startswith("b'") else s


def smtp_send(acc: Account, msg: EmailMessage) -> None:
    try:
        if acc.smtp_security == "ssl":
            server = smtplib.SMTP_SSL(acc.smtp_host, acc.smtp_port, context=_ctx(), timeout=TIMEOUT)
        else:
            server = smtplib.SMTP(acc.smtp_host, acc.smtp_port, timeout=TIMEOUT)
            if acc.smtp_security == "starttls":
                server.starttls(context=_ctx())
        with server:
            if acc.username and server.has_extn("auth"):
                server.login(acc.username, acc.password)
            server.send_message(msg)  # Bcc is used for the envelope and not transmitted
    except smtplib.SMTPAuthenticationError as e:
        raise MailError(f"SMTP login failed: {e.smtp_error.decode(errors='replace')}") from None
    except (smtplib.SMTPException, OSError) as e:
        raise MailError(f"sending failed: {e}") from None


def post(acc: Account, msg: EmailMessage) -> None:
    """Sends and, where the server doesn't do it by itself, keeps a copy among the sent ones."""
    smtp_send(acc, msg)
    if acc.save_sent:
        try:
            with imap(acc) as c:
                if sent := find_special(c, "sent"):
                    append(c, sent, msg)
        except MailError:
            pass  # sent anyway; keeping a copy is best effort


def answers(c: imaplib.IMAP4, message_id: str, sender: str, since: datetime) -> list[int]:
    """Messages in the inbox that answer one I sent; failing that, anything from that address since then."""
    select(c, "INBOX")
    found: set[int] = set()
    mid, sender = (re.sub(r'[\\"\r\n]', "", x) for x in (message_id, sender))
    for field in ("References", "In-Reply-To"):
        typ, data = c.uid("SEARCH", "HEADER", field, f'"{mid}"')
        found |= {int(x) for x in (data[0] or b"").split()}
    if not found and sender.isascii():
        day = f"{since.day}-{('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[since.month - 1]}-{since.year}"
        typ, data = c.uid("SEARCH", "FROM", f'"{sender}"', "SINCE", day)
        found = {int(x) for x in (data[0] or b"").split()}
    return sorted(found)


def test_connection(acc: Account) -> None:
    with imap(acc) as c:
        c.select("INBOX", readonly=True)
    # SMTP login check without sending
    try:
        if acc.smtp_security == "ssl":
            server = smtplib.SMTP_SSL(acc.smtp_host, acc.smtp_port, context=_ctx(), timeout=TIMEOUT)
        else:
            server = smtplib.SMTP(acc.smtp_host, acc.smtp_port, timeout=TIMEOUT)
            if acc.smtp_security == "starttls":
                server.starttls(context=_ctx())
        with server:
            if acc.username and server.has_extn("auth"):
                server.login(acc.username, acc.password)
    except smtplib.SMTPAuthenticationError:
        raise MailError("SMTP login failed (check the password; Gmail needs an app password)") from None
    except (smtplib.SMTPException, OSError) as e:
        raise MailError(f"can't reach SMTP server {acc.smtp_host}:{acc.smtp_port}: {e}") from None


# ---------------------------------------------------------------- folders

SPECIAL = {"\\Sent": "sent", "\\Trash": "trash", "\\Drafts": "drafts", "\\Junk": "junk", "\\Archive": "archive", "\\All": "all", "\\Flagged": "flagged"}
_LIST_RE = re.compile(r'\((?P<flags>[^)]*)\) (?P<delim>"[^"]*"|NIL) (?P<name>.+)$')
_GUESS = {"sent": ("sent", "enviad"), "trash": ("trash", "lixeira", "deleted", "excluíd", "lixo"),
          "drafts": ("draft", "rascunho"), "junk": ("junk", "spam"), "archive": ("archive", "arquiv")}


def list_folders(c: imaplib.IMAP4) -> list[dict]:
    typ, data = c.list()
    out = []
    for raw in data or []:
        if not raw:
            continue
        line = raw.decode() if isinstance(raw, bytes) else raw
        m = _LIST_RE.match(line)
        if not m:
            continue
        flags = m.group("flags").split()
        if "\\Noselect" in flags or "\\NonExistent" in flags:
            continue
        name = m.group("name").strip()
        if name.startswith('"') and name.endswith('"'):
            name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        display = imap_utf7_decode(name)
        special = next((SPECIAL[f] for f in flags if f in SPECIAL), None)
        if name.upper() == "INBOX":
            special = "inbox"
        if special is None:  # servers without SPECIAL-USE: guess by name
            low = display.lower()
            special = next((k for k, words in _GUESS.items() if any(w in low for w in words)), None)
        delim = m.group("delim").strip('"')
        out.append({"name": display, "special": special,
                    "label": display.split(delim)[-1] if delim and delim != "NIL" else display})
    order = {"inbox": 0, "drafts": 1, "sent": 2, "archive": 3, "junk": 4, "trash": 5}
    return sorted(out, key=lambda f: (order.get(f["special"], 9), f["name"].lower()))


def find_special(c: imaplib.IMAP4, kind: str) -> str | None:
    return next((f["name"] for f in list_folders(c) if f["special"] == kind), None)


def unseen_count(c: imaplib.IMAP4, folder: str = "INBOX") -> int:
    typ, data = c.status(quote_folder(folder), "(UNSEEN)")
    m = re.search(rb"UNSEEN (\d+)", data[0] or b"")
    return int(m.group(1)) if m else 0


# ---------------------------------------------------------------- listing & reading


def _decode(v) -> str:
    if v is None:
        return ""
    try:
        return str(make_header(decode_header(str(v))))
    except Exception:
        return str(v)


def _addrs(v: str) -> list[dict]:
    return [{"name": _decode(n), "email": a} for n, a in getaddresses([v or ""]) if a]


def select(c: imaplib.IMAP4, folder: str, readonly: bool = True) -> int:
    typ, data = c.select(quote_folder(folder), readonly=readonly)
    if typ != "OK":
        raise MailError(f"folder {folder!r} not found")
    return int(data[0] or 0)


def search_uids(c: imaplib.IMAP4, query: str | None) -> list[int]:
    if query:
        q = query.replace("\\", "").replace('"', "")
        try:
            typ, data = c.uid("SEARCH", "CHARSET", "UTF-8", "TEXT", f'"{q}"'.encode())
        except imaplib.IMAP4.error:
            typ, data = c.uid("SEARCH", "TEXT", f'"{q.encode("ascii", "ignore").decode()}"')
    else:
        typ, data = c.uid("SEARCH", "ALL")
    return sorted((int(x) for x in (data[0] or b"").split()), reverse=True)


_FETCH_HDRS = "(UID FLAGS INTERNALDATE RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE CONTENT-TYPE)])"


def _internaldate(meta: bytes | str) -> str | None:
    """Arrival time on the server: used when a message has no Date header."""
    b = meta if isinstance(meta, bytes) else meta.encode()
    t = imaplib.Internaldate2tuple(b)
    return datetime.fromtimestamp(time.mktime(t)).astimezone().isoformat() if t else None


def list_messages(c: imaplib.IMAP4, folder: str, page: int, query: str | None) -> dict:
    select(c, folder)
    uids = search_uids(c, query)
    chunk = uids[(page - 1) * PAGE : page * PAGE]
    items = []
    if chunk:
        typ, data = c.uid("FETCH", ",".join(map(str, chunk)), _FETCH_HDRS)
        for part in data:
            if not isinstance(part, tuple):
                continue
            meta_b, raw = part
            meta = meta_b.decode()
            uid = int(re.search(r"UID (\d+)", meta).group(1))
            flags = re.search(r"FLAGS \(([^)]*)\)", meta)
            flags = flags.group(1).split() if flags else []
            size = re.search(r"RFC822\.SIZE (\d+)", meta)
            h = email.message_from_bytes(raw, policy=policy.compat32)
            try:
                date = parsedate_to_datetime(h.get("Date")).isoformat()
            except Exception:
                date = _internaldate(meta_b)
            items.append({
                "uid": uid, "subject": _decode(h.get("Subject")) or "", "from": _addrs(h.get("From", "")),
                "to": _addrs(h.get("To", "")), "date": date, "seen": "\\Seen" in flags,
                "flagged": "\\Flagged" in flags, "size": int(size.group(1)) if size else 0,
                "has_attachments": "multipart/mixed" in (h.get("Content-Type") or "").lower(),
            })
    items.sort(key=lambda m: m["uid"], reverse=True)
    return {"total": len(uids), "page": page, "page_size": PAGE, "messages": items}


def fetch_raw(c: imaplib.IMAP4, folder: str, uid: int, mark_seen: bool = True) -> bytes:
    select(c, folder, readonly=not mark_seen)
    typ, data = c.uid("FETCH", str(uid), "(INTERNALDATE BODY.PEEK[])")
    part = next((p for p in data if isinstance(p, tuple)), None)
    if part is None:
        raise MailError("message not found")
    raw = part[1]
    if b"\nDate:" not in raw.split(b"\r\n\r\n", 1)[0].replace(b"\r\n", b"\n") and not raw.startswith(b"Date:"):
        # no Date header: add the server's arrival time so every view has a date
        when = _internaldate(part[0])
        if when:
            raw = f"Date: {format_datetime(datetime.fromisoformat(when))}\r\n".encode() + raw
    if mark_seen:
        c.uid("STORE", str(uid), "+FLAGS", "(\\Seen)")
    return raw


def set_flags(c: imaplib.IMAP4, folder: str, uid: int, seen: bool | None, flagged: bool | None) -> None:
    select(c, folder, readonly=False)
    for flag, on in (("\\Seen", seen), ("\\Flagged", flagged)):
        if on is not None:
            c.uid("STORE", str(uid), "+FLAGS" if on else "-FLAGS", f"({flag})")


def move(c: imaplib.IMAP4, folder: str, uid: int, target: str) -> None:
    select(c, folder, readonly=False)
    caps = {x.decode() if isinstance(x, bytes) else x for x in c.capabilities}
    typ = c.uid("MOVE", str(uid), quote_folder(target))[0] if "MOVE" in caps else "NO"
    if typ != "OK":  # servers without MOVE (RFC 6851): copy + delete
        typ, _ = c.uid("COPY", str(uid), quote_folder(target))
        if typ != "OK":
            raise MailError(f"can't move to {target!r}")
        c.uid("STORE", str(uid), "+FLAGS", "(\\Deleted)")
        c.expunge()


def append(c: imaplib.IMAP4, folder: str, msg: EmailMessage) -> None:
    c.append(quote_folder(folder), "(\\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())


# ---------------------------------------------------------------- parsing & sanitizing

ALLOWED_TAGS = set(nh3.ALLOWED_TAGS) | {"font", "center", "span", "div", "table", "thead", "tbody", "tfoot", "tr", "td", "th", "img", "hr", "br", "u", "s", "small", "big", "sub", "sup"}
ALLOWED_ATTRS = {
    "*": {"style", "align", "valign", "width", "height", "bgcolor", "color", "dir", "title"},
    "a": {"href"},
    "img": {"src", "alt", "width", "height"},
    "font": {"face", "size", "color"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "table": {"border", "cellpadding", "cellspacing"},
}


def sanitize_html(html: str, cid_url) -> tuple[str, bool]:
    """Strip scripts/forms/handlers; point cid: images to our endpoint; block remote images.

    Returns (html, had_remote_images). Remote images are kept as data-src so the UI can show
    them on request (they are often tracking pixels).
    """
    clean = nh3.clean(html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS,
                      url_schemes={"http", "https", "mailto", "cid", "data"}, link_rel="noopener noreferrer")
    remote = False

    def img(m: re.Match) -> str:
        nonlocal remote
        src = m.group(2)
        if src.lower().startswith("cid:"):
            return f'{m.group(1)}"{cid_url(src[4:])}"'
        if src.lower().startswith(("http://", "https://")):
            remote = True
            return f'{m.group(1)}"" data-remote-src="{src}"'
        return m.group(0)

    clean = re.sub(r'(<img\b[^>]*?\bsrc=)"([^"]*)"', img, clean, flags=re.I)
    return clean, remote


def parse(raw: bytes, cid_url) -> dict:
    msg = email.message_from_bytes(raw, policy=policy.default)
    html_part = msg.get_body(preferencelist=("html",))
    text_part = msg.get_body(preferencelist=("plain",))
    html, remote = ("", False)
    if html_part is not None:
        html, remote = sanitize_html(html_part.get_content(), cid_url)
    attachments = []
    for i, part in enumerate(_attachment_parts(msg)):
        attachments.append({
            "index": i, "filename": _decode(part.get_filename()) or f"anexo-{i + 1}",
            "content_type": part.get_content_type(), "size": len(part.get_payload(decode=True) or b""),
        })
    try:
        date = parsedate_to_datetime(msg.get("Date")).isoformat()
    except Exception:
        date = None
    return {
        "subject": str(msg.get("Subject", "")), "from": _addrs(str(msg.get("From", ""))),
        "to": _addrs(str(msg.get("To", ""))), "cc": _addrs(str(msg.get("Cc", ""))),
        "reply_to": _addrs(str(msg.get("Reply-To", ""))), "date": date,
        "message_id": str(msg.get("Message-ID", "")), "references": str(msg.get("References", "")),
        "text": text_part.get_content() if text_part is not None else "",
        "html": html, "remote_images": remote, "attachments": attachments,
    }


def _attachment_parts(msg: EmailMessage):
    for part in msg.walk():
        if part.is_multipart():
            continue
        disp = part.get_content_disposition()
        if disp == "attachment" or (part.get_filename() and disp != "inline"):
            yield part
        elif disp == "inline" and part.get_filename() and not part.get("Content-ID"):
            yield part


def attachment(raw: bytes, index: int) -> tuple[str, str, bytes]:
    msg = email.message_from_bytes(raw, policy=policy.default)
    parts = list(_attachment_parts(msg))
    if not 0 <= index < len(parts):
        raise MailError("attachment not found")
    p = parts[index]
    return _decode(p.get_filename()) or f"anexo-{index + 1}", p.get_content_type(), p.get_payload(decode=True) or b""


def inline_by_cid(raw: bytes, cid: str) -> tuple[str, bytes]:
    msg = email.message_from_bytes(raw, policy=policy.default)
    for part in msg.walk():
        if (part.get("Content-ID") or "").strip("<>") == cid:
            return part.get_content_type(), part.get_payload(decode=True) or b""
    raise MailError("inline image not found")


# ---------------------------------------------------------------- composing


def build(acc: Account, to: list[str], cc: list[str], bcc: list[str], subject: str, text: str, html: str | None,
          files: list[tuple[str, str, bytes]], in_reply_to: str = "", references: str = "") -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = f"{acc.display_name} <{acc.email}>" if acc.display_name else acc.email
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    if bcc:
        msg["Bcc"] = ", ".join(bcc)
    msg["Subject"] = subject
    msg["Date"] = format_datetime(datetime.now().astimezone())
    msg["Message-ID"] = make_msgid(domain=acc.email.rsplit("@", 1)[-1])
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = (references + " " + in_reply_to).strip()
    msg["X-Mailer"] = "Quanta"
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    for name, ctype, data in files:
        maintype, _, subtype = (ctype or "application/octet-stream").partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=name)
    return msg

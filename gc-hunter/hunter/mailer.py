"""Envio (SMTP) e leitura de respostas (IMAP)."""
import email
import email.utils
import imaplib
import re
import smtplib
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.message import EmailMessage

from . import db
from .config import settings


def send(msg_row: dict) -> str:
    """Envia uma mensagem da tabela `messages`; devolve o Message-ID."""
    m = EmailMessage()
    m["From"] = email.utils.formataddr((f"{settings.sender_name} | {settings.sender_title}", settings.email_user))
    m["To"] = msg_row["to_email"]
    m["Subject"] = msg_row["subject"]
    domain = settings.email_user.split("@")[-1] or "localhost"
    message_id = email.utils.make_msgid(domain=domain)
    m["Message-ID"] = message_id
    refs = _thread_refs(msg_row["company_id"])
    if refs:
        m["In-Reply-To"] = msg_row.get("in_reply_to") or refs[-1]
        m["References"] = " ".join(refs)
    m.set_content(msg_row["body"])
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as s:
        s.starttls()
        s.login(settings.email_user, settings.email_password)
        s.send_message(m)
    return message_id


def _thread_refs(cid: int) -> list[str]:
    return [r["message_id"] for r in db.q(
        "SELECT message_id FROM messages WHERE company_id=? AND message_id IS NOT NULL ORDER BY id", cid)]


def _decode(v) -> str:
    return str(make_header(decode_header(v))) if v else ""


def _plain_body(msg: email.message.Message) -> str:
    part = None
    if msg.is_multipart():
        for p in msg.walk():
            if p.get_content_type() == "text/plain" and "attachment" not in str(p.get("Content-Disposition")):
                part = p
                break
        if part is None:
            for p in msg.walk():
                if p.get_content_type() == "text/html":
                    part = p
                    break
    else:
        part = msg
    if part is None:
        return ""
    raw = part.get_payload(decode=True) or b""
    text = raw.decode(part.get_content_charset() or "utf-8", errors="replace")
    if part.get_content_type() == "text/html":
        text = re.sub(r"<br\s*/?>|</p>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", "", text)
    return strip_quoted(text)


def strip_quoted(text: str) -> str:
    """Remove o histórico citado ("Em seg., ... escreveu:" / linhas com >)."""
    out = []
    for line in text.splitlines():
        if re.match(r"^\s*(Em .+escreveu:|On .+wrote:|-----Original Message-----|De: .+)$", line):
            break
        if line.startswith(">"):
            continue
        out.append(line)
    return "\n".join(out).strip()


def match_company(from_addr: str, in_reply_to: str, references: str) -> dict | None:
    ids = re.findall(r"<[^>]+>", f"{in_reply_to} {references}")
    for mid in ids:
        row = db.q1("SELECT company_id FROM messages WHERE message_id=?", mid)
        if row:
            return db.company(row["company_id"])
    addr = from_addr.lower()
    row = db.q1("SELECT id FROM companies WHERE lower(contact_email)=?", addr)
    if not row and "@" in addr:
        row = db.q1("SELECT id FROM companies WHERE domain=? AND status IN ('contacted','replied','meeting')",
                    addr.split("@", 1)[1])
    return db.company(row["id"]) if row else None


def fetch_replies(days: int = 4) -> list[tuple[int, int]]:
    """Lê a caixa de entrada; grava respostas de empresas conhecidas. Retorna [(company_id, message_id)]."""
    seen = set(db.kv_get("seen_message_ids", []))
    since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
    found = []
    with imaplib.IMAP4_SSL(settings.imap_host) as im:
        im.login(settings.email_user, settings.email_password)
        im.select("INBOX", readonly=True)  # não marca nada como lido
        _, data = im.search(None, f'(SINCE "{since}")')
        for num in data[0].split():
            _, hdr = im.fetch(num, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
            mid_hdr = email.message_from_bytes(hdr[0][1]).get("Message-ID", "").strip()
            if not mid_hdr or mid_hdr in seen:
                continue
            _, raw = im.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(raw[0][1])
            seen.add(mid_hdr)
            from_addr = email.utils.parseaddr(msg.get("From", ""))[1]
            if from_addr.lower() == settings.email_user.lower():
                continue
            c = match_company(from_addr, msg.get("In-Reply-To", ""), msg.get("References", ""))
            if not c:
                continue
            inbound = db.add_message(
                company_id=c["id"], direction="in", kind="inbound", status="received",
                to_email=from_addr, subject=_decode(msg.get("Subject")), body=_plain_body(msg),
                message_id=mid_hdr, in_reply_to=msg.get("In-Reply-To", ""),
            )
            found.append((c["id"], inbound))
    db.kv_set("seen_message_ids", list(seen)[-3000:])
    return found

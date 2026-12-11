"""Banco SQLite: empresas, mensagens (outbox + conversas), atividades e estado."""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    domain TEXT UNIQUE,
    website TEXT,
    category TEXT,
    description TEXT,
    instagram TEXT,
    tiktok TEXT,
    source TEXT,                 -- onde o agente achou
    status TEXT DEFAULT 'new',   -- new | researched | qualified | disqualified | contacted | replied | meeting | partner | lost | do_not_contact
    score INTEGER,
    score_reason TEXT,
    signals TEXT,                -- JSON list
    hook TEXT,                   -- o detalhe específico usado no e-mail
    contact_name TEXT,
    contact_role TEXT,
    contact_email TEXT,
    email_source TEXT,           -- URL pública onde o e-mail apareceu ('' = palpite)
    email_verified INTEGER DEFAULT 0,
    instagram_dm TEXT,           -- rascunho de DM pra mandar manualmente
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    company_id INTEGER REFERENCES companies(id),
    direction TEXT,              -- out | in
    kind TEXT,                   -- first | followup | reply | inbound
    status TEXT,                 -- pending | approved | sent | rejected | received | failed
    to_email TEXT,
    subject TEXT,
    body TEXT,
    intent TEXT,                 -- p/ inbound: interested | meeting | question | not_now | not_interested | unsubscribe | ooo | other
    message_id TEXT,             -- Message-ID do e-mail
    in_reply_to TEXT,
    created_at TEXT,
    sent_at TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY,
    at TEXT,
    level TEXT,                  -- info | good | warn
    text TEXT
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE INDEX IF NOT EXISTS idx_msg_company ON messages(company_id);
CREATE INDEX IF NOT EXISTS idx_msg_status ON messages(status);
"""

_lock = threading.RLock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def tx():
    with _lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init():
    with tx() as c:
        c.executescript(SCHEMA)


def q(sql: str, *args) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def q1(sql: str, *args) -> dict | None:
    rows = q(sql, *args)
    return rows[0] if rows else None


def ex(sql: str, *args) -> int:
    with tx() as c:
        cur = c.execute(sql, args)
        return cur.lastrowid


# ── helpers ───────────────────────────────────────────────

def log(text: str, level: str = "info"):
    ex("INSERT INTO activity(at, level, text) VALUES (?,?,?)", now(), level, text)
    print(f"[{level}] {text}", flush=True)


def kv_get(key: str, default=None):
    row = q1("SELECT value FROM kv WHERE key=?", key)
    return json.loads(row["value"]) if row else default


def kv_set(key: str, value):
    ex("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
       key, json.dumps(value, ensure_ascii=False))


def normalize_domain(url_or_domain: str) -> str:
    d = (url_or_domain or "").strip().lower()
    for p in ("https://", "http://"):
        if d.startswith(p):
            d = d[len(p):]
    d = d.split("/")[0].split("?")[0]
    if d.startswith("www."):
        d = d[4:]
    return d


def upsert_company(**fields) -> int | None:
    """Insere empresa nova; retorna id, ou None se o domínio já existe."""
    domain = normalize_domain(fields.get("domain") or fields.get("website") or "")
    if not domain:
        return None
    if q1("SELECT id FROM companies WHERE domain=?", domain):
        return None
    fields["domain"] = domain
    fields.setdefault("created_at", now())
    fields["updated_at"] = now()
    cols = ",".join(fields)
    marks = ",".join("?" * len(fields))
    return ex(f"INSERT INTO companies({cols}) VALUES({marks})", *fields.values())


def update_company(cid: int, **fields):
    fields["updated_at"] = now()
    sets = ",".join(f"{k}=?" for k in fields)
    ex(f"UPDATE companies SET {sets} WHERE id=?", *fields.values(), cid)


def add_message(**fields) -> int:
    fields.setdefault("created_at", now())
    cols = ",".join(fields)
    marks = ",".join("?" * len(fields))
    return ex(f"INSERT INTO messages({cols}) VALUES({marks})", *fields.values())


def update_message(mid: int, **fields):
    sets = ",".join(f"{k}=?" for k in fields)
    ex(f"UPDATE messages SET {sets} WHERE id=?", *fields.values(), mid)


def company(cid: int) -> dict | None:
    c = q1("SELECT * FROM companies WHERE id=?", cid)
    if c:
        c["signals_list"] = json.loads(c["signals"] or "[]")
    return c


def thread(cid: int) -> list[dict]:
    return q("SELECT * FROM messages WHERE company_id=? ORDER BY id", cid)


def known_domains() -> list[str]:
    return [r["domain"] for r in q("SELECT domain FROM companies")]


def stats() -> dict:
    today = datetime.now(timezone.utc).date().isoformat()
    return {
        "companies": q1("SELECT COUNT(*) n FROM companies")["n"],
        "qualified": q1("SELECT COUNT(*) n FROM companies WHERE status IN ('qualified','contacted','replied','meeting','partner')")["n"],
        "sent": q1("SELECT COUNT(*) n FROM messages WHERE direction='out' AND status='sent'")["n"],
        "sent_today": q1("SELECT COUNT(*) n FROM messages WHERE direction='out' AND status='sent' AND kind='first' AND sent_at >= ?", today)["n"],
        "conversations": q1("SELECT COUNT(DISTINCT company_id) n FROM messages WHERE direction='in'")["n"],
        "meetings": q1("SELECT COUNT(*) n FROM companies WHERE status IN ('meeting','partner')")["n"],
        "waiting_you": q1("SELECT COUNT(*) n FROM messages WHERE status='pending'")["n"],
    }

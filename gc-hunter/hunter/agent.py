"""O ciclo do agente: acorda → responde quem respondeu → envia a fila → procura mais."""
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db, mailer, prospect, writer
from .config import settings

_cycle_lock = threading.Lock()
RESEARCH_PER_CYCLE = 6


def _local_now() -> datetime:
    return datetime.now(ZoneInfo(settings.timezone))


def in_send_window() -> bool:
    start, end = (int(x) for x in settings.send_hours.split("-"))
    now = _local_now()
    return now.weekday() < 5 and start <= now.hour < end


def _step(name: str, fn):
    try:
        fn()
    except Exception as e:  # um passo com erro não derruba o ciclo
        db.log(f"Erro em '{name}': {type(e).__name__}: {e}", "warn")


# ── passos ────────────────────────────────────────────────

def check_replies():
    if not settings.email_ready:
        return
    for cid, inbound_id in mailer.fetch_replies():
        # resposta chegou: cancela follow-ups pendentes dessa empresa
        db.ex("UPDATE messages SET status='rejected', error='cancelado: respondeu' "
              "WHERE company_id=? AND kind='followup' AND status IN ('pending','approved')", cid)
        writer.handle_inbound(cid, inbound_id)


def send_queue():
    if not settings.email_ready:
        return
    queue = db.q("SELECT m.*, c.status AS cstatus FROM messages m JOIN companies c ON c.id=m.company_id "
                 "WHERE m.status='approved' AND m.direction='out' ORDER BY m.kind='first', m.id")
    for m in queue:
        if m["cstatus"] == "do_not_contact":
            db.update_message(m["id"], status="rejected", error="empresa pediu para não receber")
            continue
        # Respostas a quem escreveu pra gente saem a qualquer hora; prospecção só no horário comercial.
        if m["kind"] != "reply" and not in_send_window():
            continue
        if m["kind"] == "first" and db.stats()["sent_today"] >= settings.daily_send_limit:
            continue
        try:
            message_id = mailer.send(m)
            db.update_message(m["id"], status="sent", sent_at=db.now(), message_id=message_id)
            if m["kind"] in ("first", "followup") and m["cstatus"] in ("qualified", "contacted"):
                db.update_company(m["company_id"], status="contacted")
            db.log(f"Enviado: {m['subject']} → {m['to_email']}", "good")
        except Exception as e:
            db.update_message(m["id"], status="failed", error=str(e))
            db.log(f"Falha ao enviar para {m['to_email']}: {e}", "warn")
        time.sleep(2)


def schedule_followups():
    now = datetime.now(timezone.utc)
    for c in db.q("SELECT * FROM companies WHERE status='contacted'"):
        msgs = db.thread(c["id"])
        if any(m["direction"] == "in" for m in msgs):
            continue
        if any(m["status"] in ("pending", "approved") for m in msgs):
            continue
        first = next((m for m in msgs if m["kind"] == "first" and m["sent_at"]), None)
        if not first:
            continue
        n_done = sum(1 for m in msgs if m["kind"] == "followup" and m["status"] == "sent")
        if n_done >= len(settings.followup_days):
            db.update_company(c["id"], status="lost")
            continue
        due = datetime.fromisoformat(first["sent_at"]) + timedelta(days=settings.followup_days[n_done])
        if now >= due:
            writer.followup(c["id"], n_done + 1)
            db.log(f"Follow-up {n_done + 1} preparado para {c['name']}")


def work_pipeline():
    # 1) pesquisa empresas novas
    for c in db.q("SELECT id FROM companies WHERE status='new' ORDER BY id LIMIT ?", RESEARCH_PER_CYCLE):
        _step("pesquisar", lambda cid=c["id"]: prospect.research(cid))
    # 2) escreve pra quem foi qualificado e tem e-mail
    rows = db.q("SELECT c.id FROM companies c WHERE c.status='qualified' AND c.contact_email != '' "
                "AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.company_id=c.id AND m.kind='first') "
                "ORDER BY c.score DESC LIMIT 10")
    for r in rows:
        _step("escrever", lambda cid=r["id"]: writer.first_email(cid))
    # 3) se a fila tá baixa, sai procurando mais
    pipeline = db.q1("SELECT COUNT(*) n FROM companies WHERE status IN ('new','qualified')")["n"]
    if pipeline < settings.target_pipeline:
        _step("procurar", prospect.discover)


def cycle():
    if not _cycle_lock.acquire(blocking=False):
        db.log("Ciclo anterior ainda rodando; pulando.", "warn")
        return
    try:
        settings.autopilot = db.kv_get("autopilot", settings.autopilot)
        db.kv_set("last_cycle_at", db.now())
        db.log("Acordei.")
        _step("ler respostas", check_replies)
        _step("enviar fila", send_queue)
        _step("follow-ups", schedule_followups)
        _step("pipeline", work_pipeline)
        _step("enviar fila", send_queue)
        db.log("Dormindo até o próximo ciclo.")
    finally:
        nxt = ""
        if auto_loop_on():
            nxt = (datetime.now(timezone.utc) + timedelta(minutes=settings.cycle_minutes)).isoformat(timespec="seconds")
        db.kv_set("next_cycle_at", nxt)
        _cycle_lock.release()


def auto_loop_on() -> bool:
    return bool(db.kv_get("auto_loop", settings.auto_loop))


def run_forever(stop: threading.Event | None = None, force: bool = False):
    """Roda um ciclo a cada CYCLE_MINUTES, mas só enquanto o modo automático estiver ligado.

    `force=True` (comando `run`) ignora o interruptor e roda sempre.
    """
    stop = stop or threading.Event()
    while not stop.is_set():
        if force or auto_loop_on():
            cycle()
        else:
            db.kv_set("next_cycle_at", "")
        # acorda a cada minuto pra perceber se o modo automático foi ligado/desligado
        waited = 0
        while waited < settings.cycle_minutes * 60 and not stop.is_set():
            stop.wait(60)
            waited += 60
            if not force and not auto_loop_on():
                break

"""Painel web: Hoje, Descobrir, Empresas, Outbox (aprovar), Conversas, Ajustes."""
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from . import agent, db, profile, prospect
from .config import settings

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
_stop = threading.Event()


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    # O laço sempre existe, mas só roda ciclos se o modo automático estiver ligado.
    threading.Thread(target=agent.run_forever, args=(_stop,), daemon=True).start()
    yield
    _stop.set()


app = FastAPI(title="GC Hunter", lifespan=lifespan)


def page(request: Request, name: str, **ctx):
    ctx.update(
        request=request,
        active=name,
        stats=db.stats(),
        autopilot=db.kv_get("autopilot", settings.autopilot),
        auto_loop=agent.auto_loop_on(),
        next_cycle=db.kv_get("next_cycle_at", ""),
        settings=settings,
    )
    return templates.TemplateResponse(request, f"{name}.html", ctx)


def bg(fn, *args):
    threading.Thread(target=lambda: agent._step(fn.__name__, lambda: fn(*args)), daemon=True).start()


@app.get("/", response_class=HTMLResponse)
def today(request: Request):
    activity = db.q("SELECT * FROM activity ORDER BY id DESC LIMIT 40")
    hot = db.q("SELECT * FROM companies WHERE status IN ('replied','meeting') ORDER BY updated_at DESC LIMIT 8")
    return page(request, "today", activity=activity, hot=hot)


@app.get("/discover", response_class=HTMLResponse)
def discover_page(request: Request):
    recent = db.q("SELECT * FROM companies ORDER BY id DESC LIMIT 30")
    return page(request, "discover", recent=recent, queries=db.kv_get("queries_used", [])[-15:][::-1])


@app.post("/discover/run")
def discover_run(focus: str = Form(""), n: int = Form(12)):
    bg(prospect.discover, n, focus)
    return RedirectResponse("/discover", 303)


@app.get("/companies", response_class=HTMLResponse)
def companies(request: Request, status: str = ""):
    if status:
        rows = db.q("SELECT * FROM companies WHERE status=? ORDER BY score DESC NULLS LAST, id DESC", status)
    else:
        rows = db.q("SELECT * FROM companies ORDER BY score DESC NULLS LAST, id DESC")
    return page(request, "companies", rows=rows, status=status)


@app.get("/companies/{cid}", response_class=HTMLResponse)
def company_detail(request: Request, cid: int):
    return page(request, "company", c=db.company(cid), thread=db.thread(cid))


@app.post("/companies/{cid}/research")
def company_research(cid: int):
    bg(prospect.research, cid)
    return RedirectResponse(f"/companies/{cid}", 303)


@app.post("/companies/{cid}/update")
def company_update(cid: int, contact_email: str = Form(""), contact_name: str = Form(""), status: str = Form("")):
    fields = {"contact_email": contact_email.strip().lower(), "contact_name": contact_name.strip()}
    if status:
        fields["status"] = status
    db.update_company(cid, **fields)
    return RedirectResponse(f"/companies/{cid}", 303)


@app.post("/companies/{cid}/write")
def company_write(cid: int):
    from . import writer
    bg(writer.first_email, cid)
    return RedirectResponse("/outbox", 303)


@app.get("/outbox", response_class=HTMLResponse)
def outbox(request: Request):
    rows = db.q("SELECT m.*, c.name, c.domain, c.score, c.hook, c.email_verified, c.email_source, c.instagram_dm "
                "FROM messages m JOIN companies c ON c.id=m.company_id "
                "WHERE m.direction='out' AND m.status IN ('pending','approved','failed') ORDER BY m.status='pending' DESC, m.id")
    sent = db.q("SELECT m.*, c.name FROM messages m JOIN companies c ON c.id=m.company_id "
                "WHERE m.direction='out' AND m.status='sent' ORDER BY m.sent_at DESC LIMIT 20")
    return page(request, "outbox", rows=rows, sent=sent)


@app.post("/outbox/{mid}/{action}")
def outbox_action(mid: int, action: str, subject: str = Form(None), body: str = Form(None),
                  to_email: str = Form(None)):
    fields = {}
    if subject is not None:
        fields["subject"] = subject
    if body is not None:
        fields["body"] = body
    if to_email is not None:
        fields["to_email"] = to_email.strip()
    if action == "approve":
        fields["status"] = "approved"
    elif action == "reject":
        fields["status"] = "rejected"
    if fields:
        db.update_message(mid, **fields)
    if action == "approve":
        bg(agent.send_queue)
    return RedirectResponse("/outbox", 303)


@app.get("/conversations", response_class=HTMLResponse)
def conversations(request: Request):
    rows = db.q("SELECT c.*, (SELECT MAX(id) FROM messages m WHERE m.company_id=c.id) last_msg FROM companies c "
                "WHERE EXISTS (SELECT 1 FROM messages m WHERE m.company_id=c.id AND m.direction='in') "
                "ORDER BY last_msg DESC")
    threads = {r["id"]: db.thread(r["id"]) for r in rows}
    return page(request, "conversations", rows=rows, threads=threads)


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    return page(request, "settings", profile=profile.get())


@app.post("/settings/autopilot")
def toggle_autopilot():
    db.kv_set("autopilot", not db.kv_get("autopilot", settings.autopilot))
    settings.autopilot = db.kv_get("autopilot")
    db.log(f"Autopilot {'LIGADO' if settings.autopilot else 'desligado'}.", "warn")
    return RedirectResponse("/settings", 303)


@app.post("/settings/auto-loop")
def toggle_auto_loop():
    on = not agent.auto_loop_on()
    db.kv_set("auto_loop", on)
    if not on:
        db.kv_set("next_cycle_at", "")
    db.log(f"Modo {'automático LIGADO: ciclo a cada ' + str(settings.cycle_minutes) + ' min' if on else 'manual: só roda quando você clicar'}.", "warn")
    return RedirectResponse("/settings", 303)


@app.post("/settings/train")
def train(site: str = Form("")):
    bg(profile.train, site or None)
    return RedirectResponse("/settings", 303)


@app.post("/cycle")
def run_cycle():
    threading.Thread(target=agent.cycle, daemon=True).start()
    return RedirectResponse("/", 303)

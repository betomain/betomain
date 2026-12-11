"""Testa o fluxo completo sem gastar API nem mandar e-mail de verdade."""
import json
import os
import sys
from pathlib import Path

import httpx2 as httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    from hunter.config import settings
    monkeypatch.setattr(settings, "db_path", tmp_path / "t.db")
    monkeypatch.setattr(settings, "email_user", "eu@ugc.test")
    monkeypatch.setattr(settings, "email_password", "x")
    monkeypatch.setattr(settings, "autopilot", False)
    from hunter import agent, db
    monkeypatch.setattr(agent, "in_send_window", lambda: True)
    db.init()
    return settings


def fake_ask(system, prompt, schema, **kw):
    from hunter import prospect, writer
    if schema is prospect.Discovery:
        return prospect.Discovery(queries_used=["apps de ia brasil 2026"], candidates=[
            prospect.Candidate(name="Falafácil", website="https://falafacil.app", category="IA de idiomas",
                               description="app que corrige seu inglês falando", instagram="@falafacil",
                               tiktok="", why_fit="produto rende esquete", source_url="https://news.test/x"),
            prospect.Candidate(name="BetZord", website="https://betzord.bet", category="apostas",
                               description="casa de apostas", instagram="", tiktok="", why_fit="",
                               source_url="https://news.test/y"),
        ])
    if schema is prospect.Research:
        bet = "BetZord" in prompt
        return prospect.Research(
            is_active=True, disqualified=bet, disqualify_reason="apostas" if bet else "",
            summary="App de IA que treina conversação em inglês.", signals=["TikTok com 4 posts"],
            hook="o TikTok de vocês tem 4 vídeos e nenhum com criador", video_idea="pedir comida em inglês num drive-thru",
            score=20 if bet else 82, score_reason="encaixe perfeito", instagram="@falafacil", tiktok="@falafacil",
            contact_name="Ana Souza", contact_role="CEO", contact_email="ana@falafacil.app",
            email_source_url="https://falafacil.app/contato")
    if schema is writer.Email:
        return writer.Email(subject="tiktok da falafácil", body="Oi, Ana. Vi que o TikTok de vocês...",
                            case_used="Oddi", instagram_dm="Oi! Vi o app...")
    if schema is writer.Reply:
        return writer.Reply(intent="interested", summary="quer saber preço", should_reply=True,
                            reply_body="Ótimo! Bora falar 20 min?", new_status="replied")
    raise AssertionError(schema)


def test_full_cycle(env, monkeypatch):
    from hunter import agent, db, llm, mailer, prospect
    monkeypatch.setattr(llm, "ask", fake_ask)
    monkeypatch.setattr(prospect, "_mx_ok", lambda e: True)
    sent = []
    monkeypatch.setattr(mailer, "send", lambda m: sent.append(m) or f"<m{len(sent)}@ugc.test>")
    monkeypatch.setattr(mailer, "fetch_replies", lambda: [])

    agent.cycle()  # descobre (pipeline vazia)
    assert db.stats()["companies"] == 2
    agent.cycle()  # pesquisa, qualifica e escreve
    fala = db.q1("SELECT * FROM companies WHERE domain='falafacil.app'")
    bet = db.q1("SELECT * FROM companies WHERE domain='betzord.bet'")
    assert fala["status"] == "qualified" and fala["email_verified"] == 1
    assert bet["status"] == "disqualified"
    pending = db.q("SELECT * FROM messages WHERE status='pending'")
    assert len(pending) == 1 and sent == []  # modo aprovação: nada sai sozinho

    db.update_message(pending[0]["id"], status="approved")
    agent.send_queue()
    assert len(sent) == 1
    assert db.company(fala["id"])["status"] == "contacted"

    # chega resposta
    inbound = db.add_message(company_id=fala["id"], direction="in", kind="inbound", status="received",
                             to_email="ana@falafacil.app", subject="Re: tiktok da falafácil",
                             body="Interessante, quanto custa?", message_id="<r1@x>")
    monkeypatch.setattr(mailer, "fetch_replies", lambda: [(fala["id"], inbound)])
    agent.check_replies()
    reply = db.q1("SELECT * FROM messages WHERE kind='reply'")
    assert reply["status"] == "pending" and reply["in_reply_to"] == "<r1@x>"
    assert db.company(fala["id"])["status"] == "replied"


def test_autopilot_and_unsubscribe(env, monkeypatch):
    from hunter import db, llm, prospect, writer
    monkeypatch.setattr(llm, "ask", fake_ask)
    monkeypatch.setattr(prospect, "_mx_ok", lambda e: True)
    env.autopilot = True
    cid = db.upsert_company(name="Falafácil", website="https://falafacil.app", status="new")
    prospect.research(cid)
    mid = writer.first_email(cid)
    assert db.q1("SELECT status FROM messages WHERE id=?", mid)["status"] == "approved"

    monkeypatch.setattr(llm, "ask", lambda *a, **k: writer.Reply(
        intent="unsubscribe", summary="pediu pra parar", should_reply=False, reply_body="", new_status="do_not_contact"))
    inbound = db.add_message(company_id=cid, direction="in", kind="inbound", status="received", body="não quero")
    writer.handle_inbound(cid, inbound)
    assert db.company(cid)["status"] == "do_not_contact"
    assert db.q1("SELECT COUNT(*) n FROM messages WHERE kind='reply'")["n"] == 0


def test_strip_quoted():
    from hunter.mailer import strip_quoted
    assert strip_quoted("Topo!\n\nEm seg., 1 de dez. Paulo escreveu:\n> oi") == "Topo!"


def test_dashboard_pages(env, monkeypatch):
    from fastapi.testclient import TestClient
    from hunter import db, web
    cid = db.upsert_company(name="Falafácil", website="https://falafacil.app", status="qualified", score=82,
                            signals=json.dumps(["TikTok com 4 posts"]), contact_email="ana@falafacil.app")
    db.add_message(company_id=cid, direction="out", kind="first", status="pending", to_email="ana@falafacil.app",
                   subject="oi", body="corpo")
    with TestClient(web.app) as client:
        for path in ["/", "/discover", "/companies", f"/companies/{cid}", "/outbox", "/conversations", "/settings"]:
            r = client.get(path)
            assert r.status_code == 200, (path, r.text[:500])
        r = client.post("/outbox/1/reject", data={"subject": "novo", "body": "b", "to_email": "a@b.c"}, follow_redirects=False)
        assert r.status_code == 303
    assert db.q1("SELECT status, subject FROM messages WHERE id=1") == {"status": "rejected", "subject": "novo"}


def test_claude_request_shape(env, monkeypatch):
    """Confere o pedido real que vai pra API (sem rede): web tools, effort, fallback e JSON schema."""
    import anthropic
    from hunter import llm, prospect
    seen = []

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        seen.append((request, body))
        if len(seen) == 1:  # primeira volta: busca longa pausada
            return httpx.Response(200, json={
                "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
                "content": [{"type": "text", "text": "procurando…"}], "stop_reason": "pause_turn",
                "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
        out = {"queries_used": ["q"], "candidates": []}
        return httpx.Response(200, json={
            "id": "msg_2", "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "text", "text": json.dumps(out)}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})

    fake = anthropic.Anthropic(api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(llm, "_client", fake)
    res = llm.ask("sys", "ache startups", prospect.Discovery, max_searches=3, max_fetches=2)
    assert res.queries_used == ["q"]
    assert len(seen) == 2
    req, body = seen[0]
    assert body["model"] == "claude-opus-5-5"
    assert {t["type"] for t in body["tools"]} == {"web_search_20260318", "web_fetch_20260318"}
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in req.headers["anthropic-beta"]
    assert seen[1][1]["messages"][-1]["role"] == "assistant"  # retomou o turno pausado


def test_manual_mode_default(env, monkeypatch):
    """Por padrão o painel abre parado: nenhum ciclo roda sozinho."""
    import threading
    from fastapi.testclient import TestClient
    from hunter import agent, db, web
    calls = []
    stop = threading.Event()
    monkeypatch.setattr(agent, "cycle", lambda: (calls.append(1), stop.set()))
    assert agent.auto_loop_on() is False

    t = threading.Thread(target=agent.run_forever, args=(stop,))
    t.start()
    t.join(0.5)  # modo manual: fica esperando sem rodar ciclo
    assert calls == []
    stop.set()
    t.join(2)
    assert not t.is_alive()

    stop.clear()
    agent.run_forever(stop, force=True)  # comando `run` ignora o interruptor
    assert calls == [1]

    with TestClient(web.app) as client:
        assert "manual" in client.get("/").text
        client.post("/settings/auto-loop")
        assert agent.auto_loop_on() is True
        assert "automático" in client.get("/settings").text
        client.post("/settings/auto-loop")
    assert agent.auto_loop_on() is False

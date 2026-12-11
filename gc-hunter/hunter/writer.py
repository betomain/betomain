"""Escreve e-mails curtos, follow-ups e respostas que levam até a reunião."""
from pydantic import BaseModel, Field

from . import db, llm, profile
from .config import settings


class Email(BaseModel):
    subject: str = Field(description="Assunto curto, em minúsculas, 2-5 palavras, sem clickbait")
    body: str = Field(description="Corpo do e-mail em texto puro, sem assinatura")
    case_used: str = Field(description="Qual case nosso foi citado (ou vazio)")
    instagram_dm: str = Field(description="Versão de DM para Instagram, 2-3 linhas")


class Reply(BaseModel):
    intent: str = Field(description="interested | meeting | question | not_now | not_interested | unsubscribe | ooo | other")
    summary: str = Field(description="Resumo da resposta deles em 1 frase")
    should_reply: bool
    reply_body: str = Field(description="Nossa resposta (texto puro, sem assinatura); vazio se should_reply=false")
    new_status: str = Field(description="replied | meeting | lost | do_not_contact")


STYLE = """Como escrever (estilo Harvey):
- Máximo 70 palavras. Português do Brasil, tom de fundador pra fundador, sem 'Prezado', sem emojis.
- Estrutura: cumprimento com o primeiro nome (se souber) → UMA observação específica e verdadeira
  sobre a empresa (o gancho) → uma frase conectando com o que fazemos, citando no máximo UM case
  parecido → UMA pergunta simples no final. Não empurre venda, não peça 30 minutos logo de cara.
- Nada de números inventados, nada de promessa de viralizar.
- Última linha (separada): "Se não fizer sentido, me avisa que eu não mando mais."
"""


def _signature() -> str:
    return f"\n\n{settings.sender_name}\n{settings.sender_title}"


def _ctx(c: dict) -> str:
    return (
        f"Empresa: {c['name']} ({c['domain']})\nO que faz: {c['description']}\n"
        f"Contato: {c['contact_name'] or '(sem nome)'} — {c['contact_role'] or ''}\n"
        f"Gancho (detalhe específico): {c['hook']}\nSinais: {c['signals']}\n"
    )


def first_email(cid: int) -> int:
    c = db.company(cid)
    system = f"Você escreve o primeiro e-mail de prospecção da UGC Brasil.\n\n{STYLE}\nPERFIL:\n{profile.as_text()}"
    e = llm.ask(system, _ctx(c) + "\nEscreva o primeiro e-mail.", Email, effort="high")
    body = e.body.strip() + _signature()
    db.update_company(cid, instagram_dm=e.instagram_dm)
    mid = db.add_message(company_id=cid, direction="out", kind="first", to_email=c["contact_email"],
                         subject=e.subject.strip(), body=body, status=_initial_status(c))
    db.log(f"E-mail pronto para {c['name']} · {'aprovado (autopilot)' if _initial_status(c) == 'approved' else 'aguardando você'}")
    return mid


def followup(cid: int, n: int) -> int:
    c = db.company(cid)
    history = "\n\n".join(f"[{m['direction']}] {m['subject']}\n{m['body']}" for m in db.thread(cid))
    system = (
        f"Você escreve o follow-up nº {n} de um e-mail sem resposta.\n{STYLE}\n"
        "Follow-up: 2-3 linhas, traz UM ângulo novo (ideia de vídeo concreta para o produto deles), "
        "não cobra resposta, não diz 'só passando pra lembrar'. No último follow-up, encerre com leveza."
        f"\nPERFIL:\n{profile.as_text()}"
    )
    e = llm.ask(system, _ctx(c) + f"\nConversa até agora:\n{history}", Email, effort="medium")
    first = next((m for m in db.thread(cid) if m["kind"] == "first"), None)
    subject = "Re: " + first["subject"] if first else e.subject
    return db.add_message(company_id=cid, direction="out", kind="followup", to_email=c["contact_email"],
                          subject=subject, body=e.body.strip() + _signature(), status=_initial_status(c))


def handle_inbound(cid: int, inbound_id: int) -> Reply:
    """Lê a resposta, entende a intenção e prepara a resposta levando pra reunião."""
    c = db.company(cid)
    history = "\n\n".join(f"[{'nós' if m['direction'] == 'out' else 'eles'}] {m['subject']}\n{m['body']}"
                          for m in db.thread(cid))
    link = settings.meeting_link or "(sem link: proponha dois horários nos próximos dias úteis)"
    system = (
        "Você cuida das respostas de prospecção da UGC Brasil. Leia a última mensagem deles, "
        "classifique a intenção e escreva a próxima resposta, sempre conduzindo para uma call de 20 minutos.\n"
        f"- interessado/pergunta: responda a dúvida em 2-4 linhas e convide pra call com este link: {link}\n"
        "- quer marcar: agradeça e mande o link / confirme o horário que eles sugeriram.\n"
        "- agora não: agradeça, pergunte se pode voltar em ~2 meses. new_status=lost.\n"
        "- não quer / pediu pra parar (unsubscribe): should_reply=false e new_status=do_not_contact.\n"
        "- resposta automática de férias (ooo): should_reply=false, new_status=replied.\n"
        f"{STYLE}\nPERFIL:\n{profile.as_text()}"
    )
    r = llm.ask(system, _ctx(c) + f"\nConversa:\n{history}", Reply, effort="high")
    db.update_message(inbound_id, intent=r.intent)
    status = r.new_status if r.new_status in ("replied", "meeting", "lost", "do_not_contact") else "replied"
    db.update_company(cid, status=status)
    db.log(f"{c['name']} respondeu · {r.intent} — {r.summary}", "good" if r.intent in ("interested", "meeting") else "info")
    if r.should_reply and r.reply_body.strip():
        last_in = db.q1("SELECT * FROM messages WHERE id=?", inbound_id)
        subj = last_in["subject"] or ""
        subj = subj if subj.lower().startswith("re:") else "Re: " + subj
        db.add_message(company_id=cid, direction="out", kind="reply", to_email=c["contact_email"],
                       subject=subj, body=r.reply_body.strip() + _signature(),
                       in_reply_to=last_in["message_id"], status=_initial_status(c))
    return r


def _initial_status(c: dict) -> str:
    # No autopilot só sai sozinho e-mail que achamos publicamente (verificado).
    if settings.autopilot and c.get("email_verified"):
        return "approved"
    return "pending"

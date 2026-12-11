"""Caça (descobrir startups) e pesquisa (ler o site, achar o problema, dar nota)."""
import json

from pydantic import BaseModel, Field

from . import db, llm, profile
from .config import settings


# ── 1. Descobrir ──────────────────────────────────────────

class Candidate(BaseModel):
    name: str
    website: str = Field(description="URL do site oficial")
    category: str
    description: str = Field(description="O que o produto faz, 1 frase")
    instagram: str = Field(description="@ ou URL, vazio se não achou")
    tiktok: str = Field(description="@ ou URL, vazio se não achou")
    why_fit: str = Field(description="Por que combina com a gente, 1 frase")
    source_url: str = Field(description="Página onde você achou a startup")


class Discovery(BaseModel):
    queries_used: list[str]
    candidates: list[Candidate]


DISCOVER_SYSTEM = """Você é o caçador de clientes da UGC Brasil. Seu trabalho é achar startups e marcas
digitais REAIS e ATIVAS que tenham tudo a ver com o perfil abaixo, usando a busca na web.

Regras:
- Só inclua empresas que você realmente encontrou nos resultados da busca, com site oficial. Nunca invente.
- Prefira startups pequenas/médias e em crescimento, não gigantes.
- Varie as buscas (notícias de rodadas, listas de apps, Product Hunt, App Store/Play Store, imprensa de startups).
- Pule qualquer empresa cujo domínio esteja na lista de já conhecidas.
- Respeite os desqualificadores do perfil.

PERFIL:
{profile}"""


def discover(n: int | None = None, focus: str = "") -> int:
    n = n or settings.discover_batch
    known = db.known_domains()
    done_queries = db.kv_get("queries_used", [])[-40:]
    prompt = (
        f"Ache {n} startups novas para abordarmos.\n"
        + (f"Foco desta rodada: {focus}\n" if focus else "")
        + f"\nDomínios já conhecidos (pule): {', '.join(known[-400:]) or 'nenhum'}\n"
        + f"\nBuscas já feitas antes (tente ângulos diferentes): {json.dumps(done_queries, ensure_ascii=False)}"
    )
    db.log(f"Saindo pra procurar {n} startups{' — ' + focus if focus else ''}…")
    res = llm.ask(
        DISCOVER_SYSTEM.format(profile=profile.as_text()),
        prompt,
        Discovery,
        max_searches=12,
        max_fetches=6,
        effort="medium",
    )
    db.kv_set("queries_used", (done_queries + res.queries_used)[-80:])
    added = 0
    for c in res.candidates:
        cid = db.upsert_company(
            name=c.name, website=c.website, domain=c.website, category=c.category,
            description=c.description, instagram=c.instagram, tiktok=c.tiktok,
            source=c.source_url, score_reason=c.why_fit, status="new",
        )
        if cid:
            added += 1
    db.log(f"Achei {added} startups novas ({len(res.candidates) - added} repetidas).", "good" if added else "info")
    return added


# ── 2. Pesquisar e dar nota ───────────────────────────────

class Research(BaseModel):
    is_active: bool = Field(description="Empresa existe e está operando")
    disqualified: bool
    disqualify_reason: str
    summary: str = Field(description="O que a empresa faz e pra quem, 2 frases")
    signals: list[str] = Field(description="Sinais concretos encontrados, ex: 'TikTok com 3 posts, último em março'")
    hook: str = Field(description="O detalhe mais específico e verdadeiro pra citar no e-mail (uma observação, não um elogio genérico)")
    video_idea: str = Field(description="Ideia de esquete viral de 1 frase no estilo dos nossos cases, com o produto como virada")
    score: int = Field(description="0 a 100: quanto essa empresa precisa e pode pagar pelo nosso serviço agora")
    score_reason: str
    instagram: str
    tiktok: str
    contact_name: str = Field(description="Fundador(a) ou líder de marketing/growth; vazio se não achou")
    contact_role: str
    contact_email: str = Field(description="Melhor e-mail encontrado (pessoal do decisor > marketing@/parcerias@ > contato@); vazio se nenhum")
    email_source_url: str = Field(description="URL pública exata onde o e-mail aparece; vazio se você deduziu o e-mail")


RESEARCH_SYSTEM = """Você é o analista da UGC Brasil. Pesquise UMA startup a fundo antes de qualquer abordagem.

Passos:
1. Leia o site oficial (web_fetch) e páginas como /sobre, /contato, /imprensa.
2. Busque o Instagram e o TikTok da marca e veja frequência de posts e se já usam criadores/UGC.
3. Busque notícias recentes (rodada, lançamento, contratações) e anúncios.
4. Ache quem decide (fundador ou marketing) e um e-mail de contato público.

Seja honesto: se não achou algo, deixe vazio. Nunca invente e-mail, número ou fato.
Nota (score): 80-100 = encaixe perfeito e momento certo; 60-79 = bom encaixe; <60 = fraco.
Use os sinais e desqualificadores do perfil.

PERFIL DA UGC BRASIL:
{profile}"""


def _mx_ok(email: str) -> bool:
    try:
        import dns.resolver
        domain = email.split("@", 1)[1]
        return bool(dns.resolver.resolve(domain, "MX", lifetime=5))
    except Exception:
        return False


def research(cid: int) -> dict:
    c = db.company(cid)
    db.log(f"Perfilando {c['domain']}…")
    prompt = (
        f"Startup: {c['name']}\nSite: {c['website'] or c['domain']}\n"
        f"Categoria: {c['category']}\nO que sabemos: {c['description']}\n"
        f"Instagram: {c['instagram']}  TikTok: {c['tiktok']}\nAchada em: {c['source']}"
    )
    r = llm.ask(
        RESEARCH_SYSTEM.format(profile=profile.as_text()),
        prompt,
        Research,
        max_searches=6,
        max_fetches=6,
        effort="medium",
    )
    email = (r.contact_email or "").strip().lower()
    verified = bool(email and "@" in email and r.email_source_url and _mx_ok(email))
    score = max(0, min(100, r.score))
    if not r.is_active or r.disqualified:
        status = "disqualified"
    elif score >= settings.min_score:
        status = "qualified"
    else:
        status = "researched"
    db.update_company(
        cid,
        description=r.summary,
        signals=json.dumps(r.signals + ([f"Ideia de vídeo: {r.video_idea}"] if r.video_idea else []), ensure_ascii=False),
        hook=r.hook,
        score=score,
        score_reason=r.disqualify_reason if r.disqualified else r.score_reason,
        instagram=r.instagram or c["instagram"],
        tiktok=r.tiktok or c["tiktok"],
        contact_name=r.contact_name,
        contact_role=r.contact_role,
        contact_email=email,
        email_source=r.email_source_url,
        email_verified=int(verified),
        status=status,
    )
    lvl = "good" if status == "qualified" else "info"
    db.log(f"score {score} · {c['name']} → {status}" + (f" ({r.signals[0]})" if r.signals else ""), lvl)
    return db.company(cid)

"""O que a UGC Brasil vende e quem é o cliente ideal (o "train" do Harvey)."""
import json

from pydantic import BaseModel, Field

from . import db, llm
from .config import settings


class Case(BaseModel):
    brand: str
    site: str
    product: str
    video_idea: str


class Profile(BaseModel):
    company: str
    offer: str = Field(description="O que vendemos, em 2-3 frases")
    ideal_customer: str = Field(description="Quem é o cliente ideal")
    categories: list[str] = Field(description="Tipos de startup que mais combinam")
    buying_signals: list[str] = Field(description="Sinais de que a startup precisa da gente agora")
    disqualifiers: list[str] = Field(description="Quando NÃO vale a pena abordar")
    cases: list[Case]
    search_angles: list[str] = Field(description="Ideias de busca para achar startups novas")
    tone: str


# Base tirada dos vídeos de referência (Oddi, BuscaX e GradedShop com o @teleskaa).
DEFAULT_PROFILE = Profile(
    company="UGC Brasil",
    offer=(
        "Agência de UGC e conteúdo viral. A gente cria esquetes curtos de humor e situações "
        "reais (POV, pegadinha leve, 'chegando numa mina', 'pedi azeitona extra') com criadores "
        "como o @teleskaa, em que o app/produto da marca entra naturalmente na história. "
        "Não parece anúncio: parece um vídeo que a pessoa assistiria de qualquer jeito, e o "
        "produto é a virada da cena. Entregamos vídeos para TikTok, Reels e Shorts, e também "
        "material para usar como anúncio."
    ),
    ideal_customer=(
        "Startups e marcas digitais de consumo (B2C) no Brasil, com público jovem (16-34), "
        "cujo produto é fácil de mostrar em vídeo e tem um 'efeito uau' na tela do celular. "
        "Geralmente apps recém-lançados ou em crescimento, com verba de marketing e pouca "
        "presença orgânica em vídeo curto."
    ),
    categories=[
        "apps de IA de consumo (tradutor em tempo real, assistente de voz, editor de foto/vídeo, 'coach' de conversa)",
        "apps de busca e curiosidade (achar perfis, reverse image, descobrir coisas sobre pessoas/lugares)",
        "e-commerce de nicho e colecionáveis (cartas, sneakers, caixas surpresa, unboxing)",
        "apps sociais, de relacionamento e comunidade",
        "apps de idiomas e educação rápida",
        "fintechs e apps de cashback/benefícios voltados a jovens",
        "delivery, marketplaces e apps de serviços com público jovem",
        "games mobile e apps de entretenimento",
    ],
    buying_signals=[
        "lançou app ou produto nos últimos 12 meses",
        "levantou rodada de investimento recentemente",
        "roda anúncios em Meta/TikTok mas tem pouco conteúdo orgânico ou criativos repetidos",
        "TikTok/Instagram com poucos posts, pouco engajamento ou sem vídeos com criadores",
        "produto tem um momento 'uau' visual que cabe numa esquete de 30-60s",
        "está contratando marketing/growth ou social media",
        "acabou de chegar ao Brasil (startup gringa com versão em português)",
        "já fez UGC/influência e está escalando (precisa de volume de criativos)",
    ],
    disqualifiers=[
        "casas de apostas, cassinos, conteúdo adulto, cigarros/vapes, cripto especulativa ou pirâmide",
        "empresas puramente B2B sem produto para o consumidor final",
        "grandes corporações com agência fixa (ex.: bancos tradicionais, varejistas gigantes)",
        "empresas sem site ativo ou já fechadas",
        "já é cliente ou parceira da UGC Brasil",
    ],
    cases=[
        Case(
            brand="Oddi",
            site="oddi.com.br",
            product="app de IA que traduz e fala no seu ouvido em tempo real",
            video_idea="'chegando numa mina' que só fala inglês: o app sopra as frases (e zoa o criador quando ele erra)",
        ),
        Case(
            brand="BuscaX",
            site="buscax",
            product="app que acha os perfis de redes sociais de alguém a partir de uma foto",
            video_idea="'fazendo estranhos se sentirem celebridade': tira foto de um desconhecido no mercado, acha o perfil e trata ele como famoso",
        ),
        Case(
            brand="GradedShop",
            site="gradedshop.com.br",
            product="loja online de packs de cartas colecionáveis graduadas",
            video_idea="'eu pedi azeitona extra': reclamação engraçada na pizzaria e, na saída, abre um pack no app e tira uma carta rara",
        ),
    ],
    search_angles=[
        "startups brasileiras que lançaram app de consumo recentemente",
        "apps de IA brasileiros para o consumidor final lançados este ano",
        "startups B2C que receberam investimento seed ou série A no Brasil nos últimos meses",
        "novos apps em alta na App Store / Google Play Brasil",
        "lojas online brasileiras de colecionáveis, cartas, sneakers ou caixas surpresa",
        "startups estrangeiras que chegaram ao Brasil com app em português",
        "Product Hunt: produtos de makers brasileiros",
        "apps de relacionamento, amizade ou comunidade feitos no Brasil",
    ],
    tone=(
        "Português do Brasil, direto e leve, como um fundador falando com outro. Nada de "
        "'Prezado', nada de textão, nada de promessa exagerada."
    ),
)


def get() -> Profile:
    data = db.kv_get("profile")
    return Profile.model_validate(data) if data else DEFAULT_PROFILE


def save(p: Profile):
    db.kv_set("profile", p.model_dump())


def as_text(p: Profile | None = None) -> str:
    p = p or get()
    return json.dumps(p.model_dump(), ensure_ascii=False, indent=1)


def train(site: str | None = None) -> Profile:
    """Lê o site da empresa e refina o perfil (mantendo os cases dos vídeos)."""
    site = site or settings.company_site
    if not site:
        raise ValueError("Defina COMPANY_SITE no .env ou passe o site: python -m hunter train https://...")
    db.log(f"Lendo {site} para aprender o que a gente vende…")
    system = (
        "Você monta o perfil comercial de uma agência para um agente de prospecção. "
        "Leia o site indicado (use web_fetch na URL e, se precisar, em 1-3 páginas internas). "
        "Mantenha os cases existentes e acrescente outros que o site mostrar. Seja específico."
    )
    prompt = (
        f"Site da empresa: {site}\n\nPerfil atual (base dos vídeos de referência):\n{as_text(DEFAULT_PROFILE)}\n\n"
        "Devolva o perfil atualizado com o que você aprendeu no site."
    )
    p = llm.ask(system, prompt, Profile, max_searches=2, max_fetches=4, effort="medium")
    save(p)
    db.log(f"Perfil aprendido: {len(p.categories)} categorias, {len(p.cases)} cases.", "good")
    return p

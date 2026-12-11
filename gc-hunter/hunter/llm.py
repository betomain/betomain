"""Chamada ao Claude com busca/leitura na web e resposta em JSON validado."""
from typing import TypeVar

import anthropic
from pydantic import BaseModel

from .config import settings

T = TypeVar("T", bound=BaseModel)

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        # Usa ANTHROPIC_API_KEY ou o login do `ant auth login`.
        _client = anthropic.Anthropic(max_retries=4)
    return _client


class AgentRefused(RuntimeError):
    pass


def web_tools(max_searches: int, max_fetches: int) -> list[dict]:
    tools: list[dict] = []
    if max_searches:
        tools.append({
            "type": "web_search_20260318",
            "name": "web_search",
            "max_uses": max_searches,
            "user_location": {
                "type": "approximate",
                "country": "BR",
                "city": "São Paulo",
                "timezone": "America/Sao_Paulo",
            },
        })
    if max_fetches:
        tools.append({"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": max_fetches})
    return tools


def ask(
    system: str,
    prompt: str,
    schema: type[T],
    *,
    max_searches: int = 0,
    max_fetches: int = 0,
    effort: str = "medium",
) -> T:
    """Roda uma tarefa no Claude (opcionalmente com web) e devolve `schema` preenchido."""
    tools = web_tools(max_searches, max_fetches)
    messages: list = [{"role": "user", "content": prompt}]
    json_schema = anthropic.transform_schema(schema.model_json_schema())
    kwargs = dict(
        model=settings.model,
        max_tokens=16000,
        system=system,
        # create() + validação própria: parse() tentaria ler JSON até de um turno pausado.
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": json_schema}},
        # Se o modelo principal recusar, a API tenta outro modelo automaticamente.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if tools:
        kwargs["tools"] = tools

    for _ in range(8):  # buscas longas podem pausar (pause_turn); a gente retoma
        resp = client().beta.messages.create(messages=messages, **kwargs)
        if resp.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": resp.content})
            continue
        if resp.stop_reason == "refusal":
            raise AgentRefused(getattr(resp.stop_details, "explanation", None) or "recusado")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("Resposta cortada (max_tokens)")
        # O JSON final vem depois da última chamada de ferramenta; com citações ele pode
        # chegar dividido em vários blocos de texto, então junta tudo.
        last_tool = max((i for i, b in enumerate(resp.content) if b.type not in ("text", "thinking")), default=-1)
        text = "".join(b.text for b in resp.content[last_tool + 1:] if b.type == "text").strip()
        if not text:
            raise RuntimeError(f"Resposta sem JSON (stop_reason={resp.stop_reason})")
        return schema.model_validate_json(text)
    raise RuntimeError("A busca pausou vezes demais sem terminar")

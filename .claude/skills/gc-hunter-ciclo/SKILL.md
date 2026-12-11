---
name: gc-hunter-ciclo
description: Roda um ciclo de prospecção da UGC Brasil feito pelo próprio Claude, sem chave de API. Use quando o usuário pedir para rodar um ciclo, procurar startups, prospectar, ou revisar/enviar mensagens de prospecção da UGC Brasil.
---

# Ciclo de prospecção da UGC Brasil (feito pelo Claude)

O Claude faz tudo nesta sessão: acha startups, analisa, registra na planilha e escreve as mensagens.
**Nenhuma mensagem sai sem o usuário confirmar aquela mensagem específica.**

## Onde fica cada coisa

- **Planilha (registro de toda startup analisada):** Google Sheets "GC Hunter - Startups analisadas",
  id `1jaPrYxH9WH_fTZe8zAkoT8GD9G5ov9PhgrKFs3vI0ZU`, aba `Startups`.
  Colunas A-Q: Analisada em | Startup | Site | Categoria | O que faz | Nota (0-100) | Por que essa nota |
  Gancho para a mensagem | Decisor | E-mail | Onde achei o e-mail | Instagram | TikTok | Canal de abordagem |
  Status | Próximo passo | Fonte.
- **Rascunhos e envio:** Gmail do usuário (conector Gmail).
- **Perfil, cases e regras de quem abordar:** `gc-hunter/hunter/profile.py` (DEFAULT_PROFILE).

## Passos

1. **Ler a planilha** inteira e anotar quem já foi analisado. Nunca repetir uma startup.
2. **Procurar startups novas** na web (WebSearch), por volta de 5 a 8 por ciclo, variando os ângulos
   (rodadas recentes, lançamentos de apps, startups gringas chegando ao Brasil, colecionáveis, apps sociais).
   Perfil: startups B2C brasileiras ou chegando ao Brasil, público jovem, produto que rende esquete viral
   (como Oddi, BuscaX e GradedShop). Não abordar: apostas/cassino/caixas misteriosas, conteúdo adulto,
   cigarro/vape, cripto especulativa, só B2B, gigantes com agência fixa.
3. **Analisar cada uma:** o que faz, sinais (rodada, lançamento, redes fracas), decisor, e-mail público.
   Só registrar e-mail que aparece literalmente numa página pública, com a URL. Nunca inventar ou deduzir e-mail.
4. **Dar nota de 0 a 100.** Abaixo de 60: registrar como "Descartada (nota baixa)" e não escrever.
5. **Registrar TODAS as startups analisadas** na planilha (inclusive descartadas), com fonte.
6. **Escrever as mensagens** para as qualificadas (estilo abaixo):
   - com e-mail público: criar **rascunho no Gmail** (nunca enviar direto), status "Rascunho no Gmail, aguardando aprovação";
   - sem e-mail: escrever a DM/mensagem de LinkedIn, status "Mensagem pronta, envio manual".
7. **Pedir confirmação de cada envio:** mostrar ao usuário, uma por uma, destinatário, assunto e texto,
   e perguntar se pode enviar. Só enviar (Gmail `send_message` com o `draftId`) as que ele aprovar explicitamente
   naquela conversa. Aprovação de uma mensagem não vale para outra.
8. **Depois de enviar:** atualizar o status para "Enviado" e o próximo passo (follow-up em 4 dias).
9. **Respostas:** procurar no Gmail respostas das startups com status "Enviado"; atualizar status
   (Respondeu / Reunião marcada / Não quer contato) e preparar a resposta como rascunho, também com confirmação.
   Quem pedir para parar vira "Não quer contato" e nunca mais recebe nada.

## Estilo das mensagens

- Português do Brasil, no máximo 70 palavras, tom de fundador pra fundador, sem "Prezado", sem emojis.
- Uma observação específica e verdadeira (o gancho) → um case nosso parecido (Oddi, BuscaX ou GradedShop)
  → uma pergunta simples. Não empurrar venda, não prometer viralizar, não inventar números.
- Última linha: "Se não fizer sentido, me avisa que eu não mando mais."
- Assunto curto, em minúsculas.
- Temas sensíveis (violência, saúde): a ideia de vídeo tem que ser leve sem banalizar.

## Ao terminar

Resumir para o usuário: quantas startups analisou, a tabela com nota e status, e as mensagens esperando
confirmação, com o link da planilha.

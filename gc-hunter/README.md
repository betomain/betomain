# GC Hunter: o "Harvey" da UGC Brasil

Agente que **caça startups sozinho** para a UGC Brasil: acha empresas do tipo **Oddi, BuscaX e GradedShop**, lê o site e as redes de cada uma, encontra o ponto fraco, dá uma nota de 0 a 100, escreve um e-mail curto citando esse detalhe, envia, lê as respostas e conduz a conversa até a **reunião**.

Ele foi inspirado no Harvey (agente open source de vendas que roda no Claude) e adaptado ao nosso negócio: esquetes virais de UGC com criadores como o @teleskaa.

![Hoje](docs/today.png)
![Outbox](docs/outbox.png)

## Como funciona (cada ciclo)

Por padrão o agente fica em **modo manual**: ele só roda um ciclo quando você clica em **Rodar ciclo agora** ou roda `python -m hunter cycle`. Se quiser, ligue o **modo automático** em Ajustes, e ele roda um ciclo a cada 15 minutos enquanto o painel estiver aberto.

1. **Acorda.**
2. **Lê a caixa de entrada.** Quando alguém responde, ele entende a intenção (interessado, quer marcar, agora não, pediu pra parar, férias) e prepara a resposta com o seu link de agenda. Se pediram pra parar, a empresa nunca mais recebe nada.
3. **Envia a fila** dentro do horário comercial, até o limite diário.
4. **Follow-ups** no 4º e no 9º dia sem resposta, cada um com um ângulo novo (uma ideia de vídeo concreta pro produto deles).
5. **Pesquisa as empresas novas**: site, Instagram, TikTok, notícias (rodada, lançamento), quem decide e um e-mail público. Depois dá a nota.
6. **Escreve** pras qualificadas (nota ≥ 60): uma observação específica, um case nosso parecido e uma pergunta. Também gera uma DM de Instagram pra você mandar à mão.
7. **Se a fila estiver baixa, sai procurando** mais startups na web, sempre com buscas diferentes das anteriores.

### Quem ele procura
Startups de consumo (B2C) com público jovem e produto que rende vídeo: apps de IA, apps de busca/curiosidade, colecionáveis e unboxing, apps sociais e de namoro, idiomas, fintechs jovens, games. Ele **descarta** apostas/cassino, conteúdo adulto, empresas só B2B e gigantes com agência fixa. Dá pra mudar tudo em `hunter/profile.py` ou em **Ajustes → Aprender com o site**.

### Aprovação x autopilot
- **Aprovação** (padrão): nada sai sem você clicar em *Aprovar* na Outbox. Dá pra editar antes.
- **Autopilot**: o agente aprova e envia sozinho, mas **só para e-mails achados publicamente** (com a página de origem e o domínio verificado). E-mails deduzidos continuam esperando você.

Recomendo rodar uns dias em aprovação, ajustar o tom e só depois ligar o autopilot.

## Instalação

```bash
cd gc-hunter
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # preencha o .env
```

**Claude:** rode `ant auth login` (login pelo navegador no Claude Console) **ou** coloque `ANTHROPIC_API_KEY=...` no `.env`.

**E-mail (Gmail/Google Workspace):** ative a verificação em duas etapas, crie uma *senha de app* em myaccount.google.com/apppasswords e coloque em `EMAIL_USER` / `EMAIL_PASSWORD`. O ideal é usar um domínio/caixa separado para prospecção, pra proteger o domínio principal.

## Uso

```bash
python -m hunter train https://ugcbrazil.com   # (opcional) aprende com o site da agência
python -m hunter web                           # painel em http://127.0.0.1:5555 (modo manual)
```

Outros comandos:

```bash
python -m hunter discover 15 "apps de IA lançados em 2026"   # procura agora, com foco
python -m hunter cycle                                       # roda um ciclo e sai
python -m hunter run                                         # só o agente, sem painel, a cada 15 min até Ctrl+C
```

Nada roda escondido: o agente só funciona enquanto um desses comandos está aberto, e fechar o terminal (ou `Ctrl+C`) para tudo. Se um dia quiser deixar ligado direto, ligue o modo automático (em Ajustes ou com `AUTO_LOOP=true` no `.env`) e mantenha `python -m hunter web` aberto num computador ou servidor.

## Painel

| Página | O que tem |
|---|---|
| **Hoje** | Números do dia, quem respondeu e o log do que o agente está fazendo |
| **Outbox** | E-mails esperando você: Aprovar, Editar ou Rejeitar |
| **Conversas** | Quem respondeu, com a intenção identificada |
| **Descobrir** | Botão para procurar startups com um foco específico |
| **Empresas** | Todas as empresas com nota, gancho, contato e status |
| **Ajustes** | Modo manual/automático, autopilot, aprender com o site, perfil, cases e limites |

## Custos

Cada ciclo usa o Claude (modelo `claude-opus-5-5`, mudável em `HUNTER_MODEL`) com busca na web. Em média: procurar 12 startups ≈ 1 chamada com até 12 buscas; pesquisar cada empresa ≈ até 6 buscas e 6 leituras de página; cada e-mail ≈ 1 chamada sem web. Acompanhe o gasto no Claude Console. Pra gastar menos, reduza `DISCOVER_BATCH`, `TARGET_PIPELINE` ou aumente `CYCLE_MINUTES`.

## Boas práticas (e LGPD)

- Só aborda e-mails corporativos achados publicamente ou que você confirmar, sempre com a linha "se não fizer sentido, me avisa que eu não mando mais". Quem pede pra parar vira `do_not_contact` na hora.
- Limite diário (`DAILY_SEND_LIMIT=30`), envio só em dia útil e horário comercial, e follow-ups limitados.
- DMs de Instagram são só **sugeridas**: automatizar DM vai contra as regras do Instagram e derruba a conta.

## Estrutura

```
hunter/
  profile.py    o que a UGC Brasil vende, cliente ideal e cases (Oddi, BuscaX, GradedShop)
  prospect.py   descobrir startups + pesquisar e dar nota
  writer.py     primeiro e-mail, follow-ups e respostas até a reunião
  mailer.py     SMTP (envio) e IMAP (leitura das respostas)
  agent.py      o ciclo de 15 minutos
  web.py        painel (FastAPI)
  llm.py        chamada ao Claude com busca/leitura na web e JSON validado
tests/          fluxo completo testado sem gastar API nem mandar e-mail
```

Testes: `pip install pytest && python -m pytest -q tests`

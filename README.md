# Assistente Financeiro no Telegram

Bot pessoal de controle financeiro integrado ao Telegram, PostgreSQL (Neon), OpenRouter/LangChain e à série diária do CDI do Banco Central (SGS). Registra despesas e aportes por linguagem natural, calcula resumos mensais determinísticos, estima rendimentos pelo CDI e gera um dashboard web interativo com links assinados.

## Funcionalidades

- **Registro por texto livre:** envia mensagens como `gastei 85 em mercado`, `paguei 40 de ônibus` ou `coloquei 300 em investimento`. O agente extrai nome, valor e categoria automaticamente (ou pergunta apenas o dado que faltar).
- **Separação entre despesas e investimentos:** aportes na categoria `investimento` não são somados às despesas de consumo; reduzem o saldo disponível e entram no acompanhamento patrimonial.
- **Categorias fixas validadas no código e no banco:** `mercado`, `investimento`, `transporte`, `lazer`, `contas`, `saude`, `alimentacao`, `vestuario`, `viagem` e `outros`.
- **Projeção CDI automática ao investir:** ao registrar um aporte, o bot consulta a taxa CDI diária mais recente no Banco Central e retorna projeções brutas para 3 meses (`90` dias corridos) e 1 ano (`365` dias corridos) a 100% do CDI.
- **Cadastro de salário mensal:** comando `/salario <valor>` (aceita formatos brasileiros como `/salario 5200`, `/salario 5200,50` e `/salario 5.200,50`), com upsert para o mês corrente.
- **Resumo mensal determinístico:** comando `/resumo` ou pedidos em texto livre contendo termos como `resumo`, `balanço`, `dashboard`, `painel`, `mês passado` ou `mês anterior`. Aceita mês atual, `mês passado`, `mês retrasado`, `MM/YYYY`, `YYYY-MM` ou nome do mês em português.
- **Simulação CDI sob demanda:** ferramenta `simular_cdi_tool` para estimar quanto um aporte rende pelo CDI em um prazo em dias corridos e percentual informado (padrão: 100% do CDI).
- **Dashboard web interativo:** página HTML renderizada com Jinja2 e gráficos Plotly (barras das 5 maiores categorias de despesas, rosca de destino do salário, projeção de 12 meses de aportes + CDI e tabela expansível de lançamentos), acessível por link assinado com HMAC-SHA256 e validade de 180 dias.
- **Fechamento mensal automatizado:** cron configurado em `vercel.json` que executa diariamente às `09:00` (`America/Sao_Paulo`) e envia o resumo com link do dashboard no último dia do mês.
- **Execução local e em produção:** funciona tanto via webhook na Vercel (`api/index.py`) quanto localmente por long polling (`app/bot/polling.py`).

## Tecnologias utilizadas

- **Python 3.12** (definido em `.python-version`)
- **FastAPI** — API HTTP do webhook, dashboard, healthcheck e cron
- **LangChain** (`langchain`, `langchain-openai`) — agente conversacional com uso de tools via **OpenRouter** (`https://openrouter.ai/api/v1`)
- **Pydantic** — validação de entradas, categorias e saídas estruturadas
- **PostgreSQL / Neon** (`psycopg[binary]`) — persistência das tabelas `salarios` e `gastos`
- **Plotly** e **Jinja2** — geração dos gráficos interativos e do template HTML do dashboard
- **httpx** — chamadas HTTPS à Telegram Bot API e à API SGS do Banco Central (série `12` — CDI diário)
- **python-dotenv** — carregamento de variáveis locais a partir do `.env`
- **pytest** — execução do teste de prévia visual do dashboard
- **Vercel** — hospedagem serverless e agendamento do cron (`vercel.json`)

## Como funciona

```text
Usuário (Telegram)
   ↓
Webhook (/api/webhook na Vercel)  ou  Long polling (app/bot/polling.py)
   ↓
app/bot/handlers.py (valida TELEGRAM_ALLOWED_USER_ID)
   ├── /start        → mensagem de boas-vindas
   ├── /salario      → valida valor e salva em salarios (PostgreSQL)
   ├── /resumo       → consulta despesas, salário, aportes e CDI → texto + link do dashboard
   └── texto livre   → agente LangChain (OpenRouter / MODEL_1)
                          ↓
                       tools (registrar_gasto_tool, consultar_total_mes_tool,
                              simular_cdi_tool, resumo_mensal_tool)
                          ↓
                       PostgreSQL (Neon) + API SGS Banco Central (CDI)
   ↓
Resposta em HTML enviada pela Telegram Bot API
```

### Comportamento importante dos cálculos

- O fuso horário padrão da aplicação é `America/Sao_Paulo`.
- Todas as projeções CDI são **estimativas brutas** antes de impostos e taxas, calculadas com `Decimal` e proporção `252/365` para dias úteis estimados.
- Quando a API do Banco Central está indisponível, o registro de lançamentos e o resumo de despesas continuam funcionando normalmente, marcando o rendimento CDI como indisponível (sem substituir por zero).
- `MODEL_2` e `MODEL_3` estão previstos em `app/config.py` e `.env.example`, mas atualmente `app/agent/llm.py` utiliza apenas `MODEL_1` (com `temperature=0`, `timeout=30` e `max_retries=1`).

## Estrutura do projeto

```text
.
├── api/
│   └── index.py                 # Rotas FastAPI (Vercel): health, webhook, dashboard e cron
├── app/
│   ├── agent/
│   │   ├── agent.py             # Criação e execução do agente LangChain
│   │   ├── llm.py               # Configuração do cliente ChatOpenAI apontando para OpenRouter
│   │   ├── prompts.py           # SYSTEM_PROMPT e regras de formatação HTML do Telegram
│   │   └── tools.py             # Tools financeiras expostas ao agente
│   ├── bot/
│   │   ├── handlers.py          # Filtro de usuário, comandos e roteamento de mensagens
│   │   ├── polling.py           # Execução local por long polling
│   │   └── telegram.py          # Envio de mensagens via Telegram Bot API
│   ├── db/
│   │   ├── connection.py        # Gerenciador de conexão Psycopg com PostgreSQL/Neon
│   │   ├── expenses.py          # CRUD e consultas na tabela gastos
│   │   └── income.py            # Registro e consulta na tabela salarios
│   ├── services/
│   │   ├── bcb.py               # Consulta da série diária 12 (CDI) no SGS/BCB
│   │   ├── dashboard.py         # Dados, gráficos Plotly, renderização e tokens HMAC
│   │   ├── investment.py        # Simulações, evolução histórica e projeção CDI
│   │   └── report.py            # Formatação das mensagens de resumo mensal
│   ├── templates/
│   │   └── dashboard.html       # Template HTML/CSS do painel interativo
│   ├── config.py                # Leitura centralizada das variáveis de ambiente
│   └── schemas.py               # Modelos Pydantic e tupla CATEGORIAS
├── sql/
│   └── schema.sql               # DDL das tabelas salarios, gastos e índice
├── tests/
│   ├── README.md                # Instruções para gerar a prévia visual
│   └── test_dashboard_preview.py# Gera tests/dashboard_preview.html com dados fictícios
├── .env.example                 # Modelo com os nomes das variáveis de ambiente
├── .gitignore                   # Proteção contra envio de segredos e arquivos gerados
├── .python-version              # Versão Python usada (3.12)
├── requirements.txt             # Dependências Python
└── vercel.json                  # Configuração do cron mensal na Vercel
```

## Requisitos

- Python `3.12`
- Banco PostgreSQL (ex.: Neon)
- Bot criado no Telegram via `@BotFather` e seu ID numérico de usuário
- Chave de API do OpenRouter
- Conta na Vercel (apenas para deploy com webhook, dashboard público e cron mensal)

## Instalação

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

No Linux/macOS, substitua `.\.venv\Scripts\python.exe` por `./.venv/bin/python`.

## Banco de dados

Execute o conteúdo de [`sql/schema.sql`](sql/schema.sql) no seu banco PostgreSQL para criar:

- `salarios`: armazena um único salário por mês (`mes_referencia` sempre no dia `1`, `valor_salario > 0`).
- `gastos`: armazena despesas e aportes (`categoria` restrita à lista fixa, `valor_gasto > 0`, `data_hora TIMESTAMPTZ`).
- `idx_gastos_data_hora`: índice para acelerar consultas por período.

## Configuração

Copie `.env.example` para `.env` e preencha os valores no seu ambiente local (e/ou nas variáveis de ambiente da Vercel):

```powershell
Copy-Item .env.example .env
```

Nunca envie o arquivo `.env` nem chaves reais para o Git. O `.gitignore` já está configurado para ignorá-lo.

| Variável | Descrição | Obrigatória |
| --- | --- | --- |
| `DATABASE_URL` | Connection string do PostgreSQL/Neon | Sim |
| `TELEGRAM_BOT_TOKEN` | Token secreto da Telegram Bot API | Sim |
| `TELEGRAM_ALLOWED_USER_ID` | ID numérico do único usuário autorizado a usar o bot e o dashboard | Sim |
| `OPENROUTER_API_KEY` | Chave de API do OpenRouter | Sim (texto livre / agente) |
| `MODEL_1` | Identificador do modelo no OpenRouter (ex.: `openrouter/free`) | Sim (texto livre / agente) |
| `MODEL_2` | Modelo alternativo previsto em `app/config.py` (ainda não usado em `llm.py`) | Não |
| `MODEL_3` | Terceiro modelo previsto em `app/config.py` (ainda não usado em `llm.py`) | Não |
| `TELEGRAM_WEBHOOK_SECRET` | Segredo validado no cabeçalho `X-Telegram-Bot-Api-Secret-Token` | Sim (webhook) |
| `CRON_SECRET` | Token Bearer exigido em `GET /api/cron/monthly` | Sim (cron) |
| `DASHBOARD_SECRET` | Segredo usado para assinar e validar links temporários (HMAC-SHA256) | Sim (dashboard) |
| `PUBLIC_APP_URL` | URL pública em `https://` usada nos links enviados pelo bot | Sim (dashboard) |

## Como executar

### Modo local (long polling)

Para rodar o bot localmente sem precisar de Vercel ou URL pública:

```powershell
.\.venv\Scripts\python.exe -m app.bot.polling
```

Se o bot já tiver um webhook ativo no Telegram, o script recusa iniciar para evitar conflito. Para remover o webhook explicitamente e alternar para polling:

```powershell
.\.venv\Scripts\python.exe -m app.bot.polling --remover-webhook
```

Use `Ctrl+C` para encerrar.

### Modo produção (Vercel)

A aplicação ASGI exposta em `api/index.py` é publicada diretamente na Vercel. Configure todas as variáveis de ambiente no painel do projeto na Vercel e defina o webhook do Telegram apontando para `https://<seu-dominio>/api/webhook` com o mesmo `TELEGRAM_WEBHOOK_SECRET`.

O agendamento em `vercel.json` chama `GET /api/cron/monthly` todos os dias às `09:00` (`America/Sao_Paulo`). A própria rota verifica se o dia seguinte muda de mês e só envia o resumo no último dia do mês.

## Endpoints HTTP

Definidos em [`api/index.py`](api/index.py):

| Método | Rota | Autenticação | Finalidade |
| --- | --- | --- | --- |
| `GET` | `/api/health` | Pública | Verifica se a aplicação está respondendo (`{"status": "ok"}`). |
| `POST` | `/api/webhook` | Cabeçalho `X-Telegram-Bot-Api-Secret-Token` | Recebe atualizações do Telegram e encaminha para `processar_atualizacao`. |
| `GET` | `/api/dashboard?token=...` | Token HMAC-SHA256 na query string | Valida assinatura, usuário autorizado e validade (180 dias) e renderiza o painel HTML do mês assinado. |
| `GET` | `/api/cron/monthly` | Cabeçalho `Authorization: Bearer <CRON_SECRET>` | No último dia do mês, envia ao usuário autorizado o resumo mensal e o link assinado do dashboard. |

## Como usar no Telegram

- `/start` — exibe os principais recursos disponíveis.
- `/salario 5.200,50` — cadastra ou atualiza o salário do mês atual.
- `/resumo` — envia o resumo do mês atual (e o link do dashboard, se configurado).
- Exemplos em texto livre:
  - `gastei 85 em mercado`
  - `paguei 40 de ônibus`
  - `coloquei 300 em investimento`
  - `resumo de mês passado`
  - `resumo de 03/2026`
  - `quanto rende R$ 200 em 6 anos a 100% do CDI?`

## Testes e prévia do dashboard

O projeto inclui um teste em `pytest` que renderiza o dashboard com dados fictícios (sem conectar ao PostgreSQL nem à API do Banco Central) e grava `tests/dashboard_preview.html` (ignorado pelo Git):

```powershell
.\.venv\Scripts\python.exe .\tests\test_dashboard_preview.py
```

Abra `tests/dashboard_preview.html` no navegador para inspecionar os cartões, gráficos e tabela.

## Segurança

- Arquivos `.env`, `.env.*`, `*.env`, chaves privadas (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.crt`), arquivos `*.secret`, bancos locais (`*.db`, `*.sqlite`, `*.sqlite3`), `.vercel/` e o HTML gerado localmente (`tests/dashboard_preview.html`) estão listados no `.gitignore`.
- Apenas `.env.example` (sem valores reais) é versionado.
- O webhook e o cron validam segredos usando `hmac.compare_digest` (comparação em tempo constante).
- Mensagens de erro e logs evitam expor tokens, URLs autenticadas e conteúdo financeiro.

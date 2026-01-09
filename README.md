# Realtime Voice Conversational Agent

Interface web para conversar por voz com o modelo Realtime da OpenAI, usando um bridge WebSocket em FastAPI.

![Interface do app](images/interface.png)

## O que este projeto faz

- Captura audio no navegador e envia para o endpoint Realtime.
- Recebe audio e texto da OpenAI e toca a resposta no cliente.
- Exibe a UI estatica em `/` e expone status em `/health` e `/stats`.

## Stack

- FastAPI + WebSockets
- OpenAI Realtime API
- Frontend estatico em `static/`

## Como rodar

1) Crie um ambiente virtual e instale dependencias:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
```

2) Configure a chave da OpenAI:

```bash
export OPENAI_API_KEY="sua-chave"
```

3) Suba o servidor:

```bash
uvicorn app:app --reload
```

4) Abra no navegador:

- http://localhost:8000

## Configuracao por variaveis de ambiente

Obrigatoria:

- `OPENAI_API_KEY`

Opcionais (com valores padrao):

- `OPENAI_REALTIME_MODEL` (padrao: `gpt-4o-realtime-preview`)
- `OPENAI_REALTIME_VOICE` (padrao: `alloy`)
- `OPENAI_REALTIME_INPUT_FORMAT` (padrao: `pcm16`)
- `OPENAI_REALTIME_OUTPUT_FORMAT` (padrao: `pcm16`)
- `OPENAI_REALTIME_INSTRUCTIONS` (sem padrao)
- `OPENAI_REALTIME_TRANSCRIPTION_MODEL` (padrao: `gpt-4o-mini-transcribe`)

## Rotas

- `/` UI principal
- `/realtime` WebSocket principal
- `/ws` alias de WebSocket
- `/health` healthcheck
- `/stats` metricas simples

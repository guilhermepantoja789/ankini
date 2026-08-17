# Ankini

MCP com **OAuth 2.1 + Dynamic Client Registration** que liga o **Anki** (AnkiConnect) ao **Gemini Spark** e ao **Claude** (Code, Desktop, claude.ai).

A forma suportada de rodar é **Docker Compose**: Anki headless, Ankini e Cloudflare Tunnel. Os cards entram na coleção local do container e sobem para a **conta AnkiWeb** configurada.

```
Spark / Claude  --HTTPS OAuth-->  cloudflared  -->  Ankini (:8787)  -->  AnkiConnect (:8765)  -->  AnkiWeb
```

O cliente só vê a URL HTTPS do MCP. AnkiConnect fica na rede interna do Compose.

## Docker (recomendado)

Precisa de Docker Compose e uma conta [AnkiWeb](https://ankiweb.net). Para o Spark, um [named tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/get-started/create-remote-tunnel/) da Cloudflare (URL HTTPS estável — o issuer OAuth depende dela).

1. Clone e copie o env:

```bash
git clone git@github.com:guilhermepantoja789/ankini.git
cd ankini
cp .env.example .env
```

2. Preencha no `.env`:

| Variável | Função |
|---|---|
| `ANKIWEB_USERNAME` | E-mail da conta AnkiWeb |
| `ANKIWEB_PASSWORD` | Senha (só no primeiro login; o token fica no volume) |
| `ANKINI_PUBLIC_URL` | URL pública com `/mcp`, ex. `https://anki.seudominio.com/mcp` (hostname sem `https://` também vale) |
| `CLOUDFLARE_TUNNEL_TOKEN` | Token do túnel (Zero Trust → Networks → Tunnels) |
| `ANKINI_AUTH_PIN` | PIN da tela de consentimento (opcional; senão o Ankini gera) |

No hostname público do túnel, o **serviço de origem** deve ser `http://ankini:8787` (nome do serviço no Compose, não `localhost`).

3. Suba a stack (o primeiro build baixa o Anki Linux, ~180 MB):

```bash
docker compose up --build -d
docker compose logs -f
```

Na primeira subida o Anki baixa a coleção da AnkiWeb (full download). Isso pode levar alguns minutos. PIN e status: `http://127.0.0.1:8787`.

4. Cole só `https://…/mcp` no cliente. No consentimento, use o PIN.

- **Gemini Spark:** Settings → Connected Apps → Custom apps for Spark.
- **Claude Code:** `claude mcp add --transport http ankini https://…/mcp` e autentique com `/mcp`.
- **Claude.ai / Desktop:** Settings → Connectors → add custom connector com a mesma URL.

Enquanto o agente mexer nos cards, deixe os três containers no ar. O Anki sincroniza com a AnkiWeb na subida, a cada 5 minutos, e depois de criar/editar/apagar notas.

### Túnel rápido (URL instável)

Sem named tunnel, a URL muda a cada restart e o Spark precisa reconectar:

```bash
docker compose -f docker-compose.yml -f docker-compose.quick.yml up --build -d
docker compose logs -f cloudflared   # copie https://xxxx.trycloudflare.com
```

Grave `ANKINI_PUBLIC_URL=https://xxxx.trycloudflare.com/mcp` no `.env` e recrie o MCP:

```bash
docker compose up -d --force-recreate ankini
```

## Configuração

| Variável | Função |
|---|---|
| `ANKIWEB_USERNAME` / `ANKIWEB_PASSWORD` | Conta para a qual os cards sincronizam |
| `ANKI_CONNECT_KEY` | `apiKey` entre Ankini e AnkiConnect (padrão `ankini`) |
| `ANKI_SYNC_INTERVAL` | Segundos entre syncs (padrão `300`; `0` desliga o timer) |
| `ANKI_FULL_SYNC_DIRECTION` | Conflito de full-sync: `download` (padrão, AnkiWeb manda) ou `upload` |
| `ANKINI_AUTH_PIN` | PIN da tela de consentimento |
| `ANKINI_PUBLIC_URL` | URL HTTPS do túnel (com ou sem `/mcp`) |
| `ANKINI_ANKI_URL` | Padrão no Compose: `http://anki:8765` |
| `ANKINI_DATA_DIR` | Persistência OAuth/PIN no container (`/data`) |

Volumes: `anki-data` (coleção Anki) e `ankini-data` (OAuth). A porta `8765` **não** é publicada. `127.0.0.1:8787` é só o setup local.

## Skill do Spark

Cole [`skills/ankini.md`](skills/ankini.md) como Skill no Spark para o agente buscar notas existentes antes de criar cards e preferir o modelo Basic.

## Sem Docker (Anki no desktop)

Python 3.11+, Anki Desktop com [AnkiConnect](https://ankiweb.net/shared/info/2055492159) (ou AnkiConnect Plus) e `cloudflared` no PATH.

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .\.venv\Scripts\Activate.ps1
pip install -e .
ankini --tunnel
```

Bind `127.0.0.1:8787`. O Anki precisa estar aberto. Túnel nomeado: `ANKINI_PUBLIC_URL=https://anki.seudominio.com/mcp ankini`.

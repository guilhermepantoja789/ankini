# Ankini

MCP local que liga o **Anki Desktop** (add-on [AnkiConnect Plus](https://ankiweb.net/shared/info/2036732292)) ao **Gemini Spark** com **OAuth 2.1 + Dynamic Client Registration**.

O Spark já lê documentos. O Ankini só expõe o Anki: baralhos, notas, cards, tags e ações.

O Spark roda na nuvem e **não vê** `localhost`. Por isso este PC precisa:

1. Falar com o Anki em `127.0.0.1:8765`
2. Servir o MCP em `http://127.0.0.1:8787/mcp`
3. Publicar esse MCP numa **URL HTTPS** (túnel) — o issuer OAuth usa essa URL
4. Deixar o Spark colar só `https://…/mcp` (ele registra o client e pede consentimento)

```
Gemini Spark  --HTTPS OAuth-->  túnel  -->  Ankini (:8787)  -->  AnkiConnect Plus (:8765)
```

O Anki continua só em localhost. O forwarding é do MCP, não do Anki.

## Linux

1. Python 3.11+ e venv, no Debian/Ubuntu:

```bash
sudo apt install python3 python3-venv python3-pip
```

2. Anki Desktop + add-on **AnkiConnect Plus** (`Ferramentas → Add-ons → Obter add-ons` → `2036732292`). Reinicie o Anki e deixe-o aberto.
3. Instale o [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/install-and-setup/installation/) e deixe `cloudflared` no PATH.
4. Clone e rode:

```bash
git clone git@github.com:guilhermepantoja789/ankini.git
cd ankini
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
ankini --tunnel
```

O navegador abre `http://127.0.0.1:8787` (Anki, MCP, URL pública, OAuth). O PIN de consentimento também aparece no terminal.

5. No Gemini: **Settings → Connected Apps → Custom apps for Spark**. Cole só a URL `https://…/mcp`. Não use Advanced credentials — o Spark faz DCR sozinho.
6. Quando o browser pedir autorização, informe o **PIN** e clique em Permitir.

O bind é `127.0.0.1`: não precisa abrir a porta 8787 no firewall. Enquanto o Spark mexer nos cards, deixe **Anki + Ankini + túnel** rodando.

## Windows

1. Instale [Python 3.11+](https://www.python.org/downloads/) (marque **Add python.exe to PATH**).
2. Anki Desktop + add-on **AnkiConnect Plus** (`2036732292`). Reinicie o Anki.
3. Se o firewall perguntar, **permita o Anki** na rede privada.
4. Instale o [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/install-and-setup/installation/) no PATH.
5. No PowerShell:

```powershell
git clone git@github.com:guilhermepantoja789/ankini.git
cd ankini
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
ankini --tunnel
```

6. Mesmo passo do Spark: cole só `https://…/mcp` e autorize com o PIN.

## Túnel estável

`ankini --tunnel` usa um túnel rápido: a URL muda a cada restart e o Spark precisa reconectar.

Para URL fixa, crie um [named tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/get-started/create-remote-tunnel/) apontando para `http://127.0.0.1:8787` e defina:

```bash
export ANKINI_PUBLIC_URL=https://anki.seudominio.com/mcp
ankini
```

## Configuração

Na primeira execução o Ankini grava PIN e opções em:

- Linux: `~/.config/ankini/config.json`
- Windows: `%APPDATA%\Ankini\config.json`
- macOS: `~/Library/Application Support/Ankini/config.json`

Tokens OAuth ficam em `oauth.json` na mesma pasta.

| Variável | Função |
|---|---|
| `ANKINI_AUTH_PIN` | PIN da tela de consentimento |
| `ANKINI_ANKI_URL` | Padrão `http://127.0.0.1:8765` |
| `ANKINI_ANKI_KEY` | `apiKey` do AnkiConnect Plus, se você ativou |
| `ANKINI_PUBLIC_URL` | URL HTTPS do túnel nomeado (com ou sem `/mcp`) |
| `ANKINI_PORT` | Porta local (padrão `8787`) |

`ankini --no-browser` sobe só o servidor. Sem `--tunnel` e sem `ANKINI_PUBLIC_URL`, o setup local funciona mas o Spark não conecta.

## Skill do Spark

Cole [`skills/ankini.md`](skills/ankini.md) como Skill no Spark para o agente buscar notas existentes antes de criar cards e preferir o modelo Basic.

# Ankini

MCP local que liga o **Anki Desktop** (add-on [AnkiConnect Plus](https://ankiweb.net/shared/info/2036732292)) ao **Gemini Spark**.

O Spark já lê documentos. O Ankini só expõe o Anki: baralhos, notas, cards, tags e ações.

O Spark roda na nuvem e **não vê** `localhost`. Por isso este PC precisa:

1. Falar com o Anki em `127.0.0.1:8765`
2. Servir o MCP em `http://127.0.0.1:8787/mcp`
3. Publicar esse MCP numa **URL HTTPS** (túnel) que o Spark consiga chamar

No Windows isso é a mesma coisa: o Anki continua local; o *forwarding* é o túnel (cloudflared), não o Anki em si.

```
Gemini Spark  --HTTPS-->  túnel  -->  Ankini (:8787)  -->  AnkiConnect Plus (:8765)
```

## Windows

1. Instale [Python 3.11+](https://www.python.org/downloads/) (marque **Add python.exe to PATH**).
2. Instale o Anki Desktop e o add-on **AnkiConnect Plus** (`Ferramentas → Add-ons → Obter add-ons` → `2036732292`). Reinicie o Anki.
3. Se o firewall do Windows aparecer, **permita o Anki** na rede privada.
4. Instale o [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/install-and-setup/installation/) e deixe `cloudflared` no PATH.
5. No PowerShell, na pasta do projeto:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
ankini
```

O navegador abre a tela de setup (`http://127.0.0.1:8787`): Anki conectado, MCP servindo, URL pública.

6. Clique em **Publicar para o Spark** (túnel rápido; a URL muda a cada restart) **ou** crie um túnel nomeado e defina `ANKINI_PUBLIC_URL`.
7. No Gemini: **Settings → Connected Apps → Custom apps for Spark**. Cole a URL (`https://…/mcp`) e o token (Advanced features, se pedir).

Enquanto o Spark for criar/editar cards, deixe **Anki + Ankini + túnel** rodando neste PC.

## Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
ankini
```

## Configuração

Na primeira execução o Ankini grava token e opções em:

- Windows: `%APPDATA%\Ankini\config.json`
- macOS: `~/Library/Application Support/Ankini/config.json`
- Linux: `~/.config/ankini/config.json`

Variáveis (arquivo `.env` na pasta de trabalho ou o ambiente):

| Variável | Função |
|---|---|
| `ANKINI_TOKEN` | Bearer que o Spark envia |
| `ANKINI_ANKI_URL` | Padrão `http://127.0.0.1:8765` |
| `ANKINI_ANKI_KEY` | `apiKey` do AnkiConnect Plus, se você ativou |
| `ANKINI_PUBLIC_URL` | URL HTTPS fixa do túnel nomeado (com ou sem `/mcp`) |
| `ANKINI_PORT` | Porta local (padrão `8787`) |

Túnel rápido (botão na tela): a URL muda sempre. Para uso estável no Spark, use um **named tunnel** e `ANKINI_PUBLIC_URL`.

## Skill do Spark

Cole [`skills/ankini.md`](skills/ankini.md) como Skill no Spark para o agente buscar notas existentes antes de criar cards e preferir o modelo Basic.

`ankini --no-browser` sobe só o servidor.

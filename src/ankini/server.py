from __future__ import annotations

import webbrowser
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse

from ankini.anki import AnkiClient
from ankini.config import Settings, load_settings
from ankini.tools import _INSTRUCTIONS, register_tools
from ankini.tunnel import TunnelManager, find_cloudflared

STATIC_DIR = Path(__file__).parent / "static"

settings: Settings = load_settings()
anki = AnkiClient(settings.anki_url, api_key=settings.anki_key)
tunnel = TunnelManager()

_auth = StaticTokenVerifier(
    tokens={
        settings.token: {
            "client_id": "spark",
            "scopes": ["anki"],
        }
    }
)

mcp = FastMCP(
    name="ankini",
    instructions=_INSTRUCTIONS,
    auth=_auth,
)
register_tools(mcp, anki)


def _spark_url() -> str | None:
    if settings.public_url:
        return settings.public_url
    if tunnel.public_base:
        base = tunnel.public_base.rstrip("/")
        return f"{base}/mcp"
    return None


@mcp.custom_route("/", methods=["GET"])
async def setup_page(_: Request) -> FileResponse:
    return FileResponse(STATIC_DIR / "setup.html")


@mcp.custom_route("/api/status", methods=["GET"])
async def api_status(_: Request) -> JSONResponse:
    ping = await anki.ping()
    decks = None
    if ping.get("ok"):
        try:
            names = await anki.invoke("deckNames")
            decks = len(names) if isinstance(names, list) else None
        except Exception:
            decks = None
    return JSONResponse(
        {
            "anki": {
                "ok": bool(ping.get("ok")),
                "url": settings.anki_url,
                "banner": ping.get("banner") or "",
                "is_plus": bool(ping.get("is_anki_connect_plus")),
                "versions": ping.get("versions"),
                "permission": ping.get("permission"),
                "deck_count": decks,
                "error": ping.get("error"),
            },
            "mcp": {
                "ok": True,
                "local_url": settings.local_mcp_url,
                "setup_url": settings.local_base_url,
                "host": settings.host,
                "port": settings.port,
            },
            "spark": {
                "url": _spark_url(),
                "named_url": settings.public_url,
                "tunnel_running": tunnel.running,
                "tunnel_error": tunnel.error,
                "cloudflared": find_cloudflared() is not None,
            },
            "token": settings.token,
        }
    )


@mcp.custom_route("/api/tunnel/start", methods=["POST"])
async def api_tunnel_start(_: Request) -> JSONResponse:
    if settings.public_url:
        return JSONResponse(
            {
                "ok": True,
                "url": settings.public_url,
                "message": "Usando ANKINI_PUBLIC_URL (túnel nomeado). Nada a iniciar.",
            }
        )
    try:
        base = tunnel.start(settings.local_base_url)
        return JSONResponse({"ok": True, "url": f"{base.rstrip('/')}/mcp"})
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@mcp.custom_route("/api/tunnel/stop", methods=["POST"])
async def api_tunnel_stop(_: Request) -> JSONResponse:
    tunnel.stop()
    return JSONResponse({"ok": True})


def run(*, host: str | None = None, port: int | None = None, open_browser: bool = True) -> None:
    if host:
        settings.host = host
    if port:
        settings.port = port
    if open_browser:
        webbrowser.open(settings.local_base_url)
    mcp.run(transport="http", host=settings.host, port=settings.port)

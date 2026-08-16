from __future__ import annotations

import atexit
import ipaddress
import os
import webbrowser
from pathlib import Path

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response

from ankini.anki import AnkiClient
from ankini.config import Settings, app_dir, load_settings
from ankini.oauth import AnkiniOAuthProvider
from ankini.tools import _INSTRUCTIONS, register_tools
from ankini.tunnel import TunnelManager, find_cloudflared

STATIC_DIR = Path(__file__).parent / "static"

settings: Settings = load_settings()
anki = AnkiClient(settings.anki_url, api_key=settings.anki_key)
tunnel = TunnelManager()
issuer_url: str | None = None
mcp: FastMCP | None = None


def _spark_url() -> str | None:
    if settings.public_url:
        return settings.public_url
    if tunnel.public_base:
        return f"{tunnel.public_base.rstrip('/')}/mcp"
    if issuer_url and issuer_url.startswith("https://"):
        return f"{issuer_url.rstrip('/')}/mcp"
    return None


def _is_local_setup(request: Request) -> bool:
    host = (request.headers.get("host") or "").split(":")[0].lower().strip("[]")
    if host in {"127.0.0.1", "localhost", "::1"}:
        return True
    extra = {
        item.strip().lower()
        for item in os.environ.get("ANKINI_SETUP_HOSTS", "").split(",")
        if item.strip()
    }
    if host in extra:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return bool(ip.is_loopback or ip.is_private or ip.is_link_local)


def create_server(public_issuer: str) -> FastMCP:
    global mcp, issuer_url
    issuer_url = public_issuer.rstrip("/")
    auth = AnkiniOAuthProvider(
        base_url=issuer_url,
        pin=settings.auth_pin,
        state_path=app_dir() / "oauth.json",
    )
    server = FastMCP(
        name="ankini",
        instructions=_INSTRUCTIONS,
        auth=auth,
    )
    register_tools(server, anki)
    _attach_setup_routes(server)
    _attach_health_route(server)
    mcp = server
    return server


def _attach_setup_routes(server: FastMCP) -> None:
    @server.custom_route("/", methods=["GET"])
    async def setup_page(request: Request) -> Response:
        if not _is_local_setup(request):
            return JSONResponse({"error": "not found"}, status_code=404)
        return FileResponse(STATIC_DIR / "setup.html")

    @server.custom_route("/api/status", methods=["GET"])
    async def api_status(request: Request) -> JSONResponse:
        if not _is_local_setup(request):
            return JSONResponse({"error": "not found"}, status_code=404)
        ping = await anki.ping()
        decks = None
        if ping.get("ok"):
            try:
                names = await anki.invoke("deckNames")
                decks = len(names) if isinstance(names, list) else None
            except Exception:
                decks = None
        spark_url = _spark_url()
        oauth_ready = bool(issuer_url and issuer_url.startswith("https://"))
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
                    "url": spark_url,
                    "named_url": settings.public_url,
                    "tunnel_running": tunnel.running,
                    "tunnel_error": tunnel.error,
                    "cloudflared": find_cloudflared() is not None,
                },
                "oauth": {
                    "ready": oauth_ready,
                    "issuer": issuer_url,
                    "dcr": True,
                    "pin": settings.auth_pin,
                },
            }
        )


def _attach_health_route(server: FastMCP) -> None:
    @server.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> JSONResponse:
        return JSONResponse({"ok": True, "service": "ankini"})


def run(
    *,
    host: str | None = None,
    port: int | None = None,
    open_browser: bool = True,
    start_tunnel: bool = False,
) -> None:
    if host:
        settings.host = host
    if port:
        settings.port = port

    public_issuer = settings.named_issuer
    if start_tunnel and not public_issuer:
        public_issuer = tunnel.start(settings.local_base_url)
        atexit.register(tunnel.stop)
    if not public_issuer:
        public_issuer = settings.local_base_url
        print(
            "Aviso: sem URL HTTPS pública. O Spark precisa de `ankini --tunnel` "
            "ou ANKINI_PUBLIC_URL. Setup local: "
            f"{settings.local_base_url}",
            flush=True,
        )

    server = create_server(public_issuer)
    print(f"Setup: {settings.local_base_url}", flush=True)
    print(f"OAuth issuer: {public_issuer}", flush=True)
    print(f"PIN de consentimento: {settings.auth_pin}", flush=True)
    if public_issuer.startswith("https://"):
        print(f"Spark MCP: {public_issuer.rstrip('/')}/mcp", flush=True)
    if open_browser:
        webbrowser.open(settings.local_base_url)
    server.run(transport="http", host=settings.host, port=settings.port)

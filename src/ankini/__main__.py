from __future__ import annotations

import argparse

from ankini.server import run


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ankini — ponte MCP (OAuth) entre AnkiConnect Plus e o Gemini Spark."
    )
    parser.add_argument("--host", default=None, help="Bind host (padrão 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Porta HTTP (padrão 8787)")
    parser.add_argument(
        "--tunnel",
        action="store_true",
        help="Sobe um túnel Cloudflare rápido antes do MCP (URL HTTPS para o Spark)",
    )
    parser.add_argument("--no-browser", action="store_true", help="Não abrir a tela de setup")
    args = parser.parse_args()
    run(
        host=args.host,
        port=args.port,
        open_browser=not args.no_browser,
        start_tunnel=args.tunnel,
    )


if __name__ == "__main__":
    main()

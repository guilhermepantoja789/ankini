from __future__ import annotations

import html
import json
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastmcp.server.auth.providers.in_memory import InMemoryOAuthProvider
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
)
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.routing import Route

SPARK_REDIRECT_DOMAINS = (
    "gemini.google.com",
    "vertexaisearch.cloud.google.com",
    "google.com",
    "localhost",
    "127.0.0.1",
)


def _host_allowed(host: str, allowed: tuple[str, ...]) -> bool:
    host = host.lower().rstrip(".")
    for domain in allowed:
        domain = domain.lower()
        if host == domain or host.endswith(f".{domain}"):
            return True
    return False


class AnkiniOAuthProvider(InMemoryOAuthProvider):
    """OAuth 2.1 + DCR for Gemini Spark. PIN consent; tokens persist on disk."""

    def __init__(
        self,
        *,
        base_url: str,
        pin: str,
        state_path: Path,
        allowed_redirect_domains: tuple[str, ...] = SPARK_REDIRECT_DOMAINS,
    ) -> None:
        super().__init__(
            base_url=base_url,
            client_registration_options=ClientRegistrationOptions(
                enabled=True,
                default_scopes=["anki"],
            ),
            revocation_options=RevocationOptions(enabled=True),
        )
        self.pin = pin
        self.state_path = state_path
        self.allowed_redirect_domains = allowed_redirect_domains
        self._load_state()

    def _load_state(self) -> None:
        if not self.state_path.is_file():
            return
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        for key, value in (data.get("clients") or {}).items():
            self.clients[key] = OAuthClientInformationFull.model_validate(value)
        for key, value in (data.get("access_tokens") or {}).items():
            self.access_tokens[key] = AccessToken.model_validate(value)
        for key, value in (data.get("refresh_tokens") or {}).items():
            self.refresh_tokens[key] = RefreshToken.model_validate(value)
        self._access_to_refresh_map = dict(data.get("a2r") or {})
        self._refresh_to_access_map = dict(data.get("r2a") or {})

    def _save_state(self) -> None:
        payload = {
            "clients": {k: v.model_dump(mode="json") for k, v in self.clients.items()},
            "access_tokens": {k: v.model_dump(mode="json") for k, v in self.access_tokens.items()},
            "refresh_tokens": {k: v.model_dump(mode="json") for k, v in self.refresh_tokens.items()},
            "a2r": self._access_to_refresh_map,
            "r2a": self._refresh_to_access_map,
        }
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.state_path)

    def _pin_ok(self, submitted: str) -> bool:
        expected = self.pin.encode("utf-8")
        got = submitted.encode("utf-8")
        if len(got) != len(expected):
            secrets.compare_digest(expected, expected)
            return False
        return secrets.compare_digest(got, expected)

    def redirect_allowed(self, redirect_uri: str) -> bool:
        host = urlparse(redirect_uri).hostname or ""
        return _host_allowed(host, self.allowed_redirect_domains)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        await super().register_client(client_info)
        self._save_state()

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        redirect = str(params.redirect_uri) if params.redirect_uri else ""
        if not self.redirect_allowed(redirect):
            raise AuthorizeError(
                error="access_denied",
                error_description="Redirect URI não é do Gemini Spark.",
            )
        result = await super().authorize(client, params)
        return result

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> Any:
        token = await super().exchange_authorization_code(client, authorization_code)
        self._save_state()
        return token

    async def exchange_refresh_token(self, client, refresh_token: RefreshToken, scopes: list[str]) -> Any:
        token = await super().exchange_refresh_token(client, refresh_token, scopes)
        self._save_state()
        return token

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        await super().revoke_token(token)
        self._save_state()

    def get_routes(self, mcp_path: str | None = None) -> list[Route]:
        routes = super().get_routes(mcp_path)
        wrapped: list[Route] = []
        for route in routes:
            if isinstance(route, Route) and route.path == "/authorize":
                original = route.endpoint
                wrapped.append(
                    Route(
                        "/authorize",
                        endpoint=self._consent_wrapper(original),
                        methods=["GET", "POST"],
                    )
                )
            else:
                wrapped.append(route)
        return wrapped

    def _consent_wrapper(self, original):
        async def handle(request: Request) -> Response:
            if request.method == "GET":
                return HTMLResponse(self._consent_html(dict(request.query_params)))
            form = await request.form()
            pin = str(form.get("pin") or "")
            if not self._pin_ok(pin):
                fields = {k: str(v) for k, v in form.items() if k != "pin"}
                return HTMLResponse(
                    self._consent_html(fields, error="PIN inválido."),
                    status_code=401,
                )
            return await original(request)

        return handle

    def _consent_html(self, fields: dict[str, str], error: str | None = None) -> str:
        hidden = []
        for key, value in fields.items():
            hidden.append(
                f'<input type="hidden" name="{html.escape(key)}" value="{html.escape(value)}" />'
            )
        err = f'<p class="err">{html.escape(error)}</p>' if error else ""
        return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Ankini — autorizar Spark</title>
  <style>
    body {{ font: 15px/1.45 system-ui, sans-serif; background:#111318; color:#e8eaef;
           display:grid; place-items:center; min-height:100vh; margin:0; }}
    form {{ background:#1a1d26; border:1px solid #2a2e3a; border-radius:12px;
            padding:24px; width:min(420px, 92vw); }}
    h1 {{ margin:0 0 8px; font-size:20px; }}
    p {{ color:#9aa3b5; }}
    .err {{ color:#ff6b7a; }}
    input[type=password] {{ width:100%; padding:10px 12px; border-radius:8px; border:1px solid #2a2e3a;
      background:#12141b; color:#e8eaef; font: inherit; }}
    button {{ margin-top:14px; width:100%; padding:10px; border:0; border-radius:8px;
      background:#e8eaef; color:#111; font-weight:650; cursor:pointer; }}
  </style>
</head>
<body>
  <form method="post" action="/authorize">
    <h1>Permitir o Gemini Spark?</h1>
    <p>O Spark vai poder ler e alterar cards no Anki deste PC.</p>
    {err}
    {"".join(hidden)}
    <label>PIN do Ankini<br /><input type="password" name="pin" autocomplete="one-time-code" required autofocus /></label>
    <button type="submit">Permitir</button>
  </form>
</body>
</html>"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import html
import json
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from fastmcp.server.auth.providers.in_memory import InMemoryOAuthProvider
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
)
from mcp.server.auth.routes import cors_middleware
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

OWNER_SUB = "ankini-owner"
SCOPES = ("openid", "profile", "email", "anki", "offline_access")
ALLOWED_REDIRECT_DOMAINS = (
    "gemini.google.com",
    "vertexaisearch.cloud.google.com",
    "googleusercontent.com",
    "google.com",
    "claude.ai",
    "claude.com",
    "anthropic.com",
    "localhost",
    "127.0.0.1",
)
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _host_allowed(host: str, allowed: tuple[str, ...]) -> bool:
    host = host.lower().rstrip(".")
    for domain in allowed:
        domain = domain.lower()
        if host == domain or host.endswith(f".{domain}"):
            return True
    return False


def _log(message: str) -> None:
    print(f"[ankini oauth] {message}", flush=True)


def _issuer_base(base_url: Any) -> str:
    return str(base_url).rstrip("/")


class AnkiniOAuthProvider(InMemoryOAuthProvider):
    """OAuth 2.1 + DCR for Gemini Spark, Claude Code, and Claude.ai."""

    def __init__(
        self,
        *,
        base_url: str,
        pin: str,
        state_path: Path,
        allowed_redirect_domains: tuple[str, ...] = ALLOWED_REDIRECT_DOMAINS,
    ) -> None:
        super().__init__(
            base_url=base_url,
            client_registration_options=ClientRegistrationOptions(
                enabled=True,
                valid_scopes=list(SCOPES),
                default_scopes=list(SCOPES),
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
            client = OAuthClientInformationFull.model_validate(value)
            scopes = set(filter(None, (client.scope or "").split()))
            scopes.update(SCOPES)
            client.scope = " ".join(sorted(scopes))
            self.clients[key] = client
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
        parsed = urlparse(redirect_uri)
        host = (parsed.hostname or "").lower()
        if host in LOOPBACK_HOSTS:
            # Claude Code uses RFC 8252 loopback with an ephemeral port
            # (http://localhost:PORT/callback). Only the host is constrained.
            return parsed.scheme in {"http", "https"}
        return _host_allowed(host, self.allowed_redirect_domains)

    def _userinfo_claims(self) -> dict[str, Any]:
        return {
            "sub": OWNER_SUB,
            "name": "Ankini",
            "given_name": "Ankini",
            "family_name": "Anki",
            "email": "ankini@localhost",
            "email_verified": True,
        }

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        scopes = set(filter(None, (client_info.scope or "").split()))
        scopes.update(SCOPES)
        client_info.scope = " ".join(sorted(scopes))
        _log(f"DCR client_id={client_info.client_id} redirects={client_info.redirect_uris}")
        await super().register_client(client_info)
        self._save_state()

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        redirect = str(params.redirect_uri) if params.redirect_uri else ""
        if not self.redirect_allowed(redirect):
            _log(f"authorize denied redirect={redirect}")
            raise AuthorizeError(
                error="access_denied",
                error_description="Redirect URI não é de um cliente permitido (Spark ou Claude).",
            )
        return await super().authorize(client, params)

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> Any:
        token = await super().exchange_authorization_code(client, authorization_code)
        access = self.access_tokens.get(token.access_token)
        if access is not None:
            self.access_tokens[token.access_token] = access.model_copy(update={"subject": OWNER_SUB})
        refresh = self.refresh_tokens.get(token.refresh_token or "")
        if refresh is not None:
            self.refresh_tokens[refresh.token] = refresh.model_copy(update={"subject": OWNER_SUB})
        self._save_state()
        return token

    async def exchange_refresh_token(self, client, refresh_token: RefreshToken, scopes: list[str]) -> Any:
        token = await super().exchange_refresh_token(client, refresh_token, scopes)
        access = self.access_tokens.get(token.access_token)
        if access is not None:
            self.access_tokens[token.access_token] = access.model_copy(
                update={"subject": refresh_token.subject or OWNER_SUB}
            )
        self._save_state()
        return token

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        await super().revoke_token(token)
        self._save_state()

    def get_routes(self, mcp_path: str | None = None) -> list[Route]:
        routes = super().get_routes(mcp_path)
        wrapped: list[Route] = []
        for route in routes:
            if not isinstance(route, Route):
                wrapped.append(route)
                continue
            if route.path == "/authorize":
                wrapped.append(
                    Route("/authorize", endpoint=self._consent_wrapper(route.endpoint), methods=["GET", "POST"])
                )
            elif route.path == "/token":
                wrapped.append(
                    Route(
                        "/token",
                        endpoint=cors_middleware(self._handle_token, ["POST", "OPTIONS"]),
                        methods=["POST", "OPTIONS"],
                    )
                )
            elif route.path == "/.well-known/oauth-authorization-server":
                wrapped.append(
                    Route(
                        route.path,
                        endpoint=cors_middleware(self._authorization_server_metadata, ["GET", "OPTIONS"]),
                        methods=["GET", "OPTIONS"],
                    )
                )
            else:
                wrapped.append(route)
        wrapped.extend(
            [
                Route(
                    "/.well-known/openid-configuration",
                    endpoint=cors_middleware(self._openid_configuration, ["GET", "OPTIONS"]),
                    methods=["GET", "OPTIONS"],
                ),
                Route("/userinfo", endpoint=self._handle_userinfo, methods=["GET", "POST"]),
                Route("/oauth/userinfo", endpoint=self._handle_userinfo, methods=["GET", "POST"]),
            ]
        )
        return wrapped

    def _metadata_payload(self) -> dict[str, Any]:
        base = _issuer_base(self.base_url)
        return {
            "issuer": f"{base}/",
            "authorization_endpoint": f"{base}/authorize",
            "token_endpoint": f"{base}/token",
            "registration_endpoint": f"{base}/register",
            "revocation_endpoint": f"{base}/revoke",
            "userinfo_endpoint": f"{base}/userinfo",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": [
                "client_secret_post",
                "client_secret_basic",
                "none",
            ],
            "revocation_endpoint_auth_methods_supported": [
                "client_secret_post",
                "client_secret_basic",
            ],
            "code_challenge_methods_supported": ["S256"],
            "scopes_supported": list(SCOPES),
            "subject_types_supported": ["public"],
        }

    async def _authorization_server_metadata(self, request: Request) -> Response:
        return JSONResponse(self._metadata_payload())

    async def _openid_configuration(self, request: Request) -> Response:
        payload = self._metadata_payload()
        payload["id_token_signing_alg_values_supported"] = ["none"]
        return JSONResponse(payload)

    async def _handle_userinfo(self, request: Request) -> Response:
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            _log("userinfo missing bearer")
            return JSONResponse(
                {"error": "invalid_token"},
                status_code=401,
                headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
            )
        token = await self.load_access_token(header[7:].strip())
        if token is None:
            _log("userinfo invalid token")
            return JSONResponse(
                {"error": "invalid_token"},
                status_code=401,
                headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
            )
        _log("userinfo ok")
        return JSONResponse(self._userinfo_claims())

    async def _authenticate_client(self, request: Request) -> OAuthClientInformationFull:
        form = await request.form()
        client_id = form.get("client_id")
        request_secret: str | None = None
        auth_header = request.headers.get("Authorization", "")

        if auth_header.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
                basic_id, basic_secret = decoded.split(":", 1)
                basic_id = unquote(basic_id)
                request_secret = unquote(basic_secret)
                if not client_id:
                    client_id = basic_id
                elif str(client_id) != basic_id:
                    raise ValueError("client_id mismatch")
            except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
                raise ValueError("Invalid Basic authentication header") from exc

        if not client_id:
            raise ValueError("Missing client_id")

        client = await self.get_client(str(client_id))
        if client is None:
            raise ValueError("Invalid client_id")

        if request_secret is None:
            raw = form.get("client_secret")
            if isinstance(raw, str):
                request_secret = raw

        if client.client_secret:
            if not request_secret:
                raise ValueError("Client secret is required")
            if not hmac.compare_digest(client.client_secret.encode(), request_secret.encode()):
                raise ValueError("Invalid client_secret")
        return client

    def _uris_match(self, left: str | None, right: str | None) -> bool:
        if left is None and right is None:
            return True
        if left is None or right is None:
            return False
        return left.rstrip("/") == right.rstrip("/")

    async def _handle_token(self, request: Request) -> Response:
        try:
            client = await self._authenticate_client(request)
        except ValueError as exc:
            _log(f"token auth failed: {exc}")
            return JSONResponse(
                {"error": "invalid_client", "error_description": str(exc)},
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )

        form = await request.form()
        grant = str(form.get("grant_type") or "")
        _log(f"token grant={grant} client={client.client_id} keys={list(form.keys())}")

        if grant == "authorization_code":
            return await self._exchange_code(client, form)
        if grant == "refresh_token":
            return await self._exchange_refresh(client, form)
        return JSONResponse(
            {"error": "unsupported_grant_type"},
            status_code=400,
            headers={"Cache-Control": "no-store"},
        )

    async def _exchange_code(self, client: OAuthClientInformationFull, form: Any) -> Response:
        code = str(form.get("code") or "")
        auth_code = await self.load_authorization_code(client, code)
        if auth_code is None:
            _log("token invalid_grant: code not found")
            return JSONResponse(
                {"error": "invalid_grant", "error_description": "authorization code does not exist"},
                status_code=400,
                headers={"Cache-Control": "no-store"},
            )
        if auth_code.expires_at < time.time():
            _log("token invalid_grant: code expired")
            return JSONResponse(
                {"error": "invalid_grant", "error_description": "authorization code has expired"},
                status_code=400,
                headers={"Cache-Control": "no-store"},
            )

        token_redirect = str(form.get("redirect_uri")) if form.get("redirect_uri") else None
        auth_redirect = str(auth_code.redirect_uri) if auth_code.redirect_uri_provided_explicitly else None
        if not self._uris_match(token_redirect, auth_redirect):
            _log(f"token redirect mismatch {token_redirect!r} vs {auth_redirect!r}")
            return JSONResponse(
                {"error": "invalid_request", "error_description": "redirect_uri did not match"},
                status_code=400,
                headers={"Cache-Control": "no-store"},
            )

        verifier = form.get("code_verifier")
        if isinstance(verifier, str) and verifier and auth_code.code_challenge:
            hashed = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
            if hashed != auth_code.code_challenge:
                _log("token incorrect code_verifier")
                return JSONResponse(
                    {"error": "invalid_grant", "error_description": "incorrect code_verifier"},
                    status_code=400,
                    headers={"Cache-Control": "no-store"},
                )
        elif auth_code.code_challenge:
            _log("token skipping PKCE (Google Account Linking)")

        tokens: OAuthToken = await self.exchange_authorization_code(client, auth_code)
        _log("token issued")
        return JSONResponse(tokens.model_dump(exclude_none=True), headers={"Cache-Control": "no-store"})

    async def _exchange_refresh(self, client: OAuthClientInformationFull, form: Any) -> Response:
        raw = str(form.get("refresh_token") or "")
        refresh = await self.load_refresh_token(client, raw)
        if refresh is None:
            return JSONResponse(
                {"error": "invalid_grant", "error_description": "refresh token does not exist"},
                status_code=400,
                headers={"Cache-Control": "no-store"},
            )
        scopes = str(form.get("scope")).split() if form.get("scope") else refresh.scopes
        tokens = await self.exchange_refresh_token(client, refresh, scopes)
        return JSONResponse(tokens.model_dump(exclude_none=True), headers={"Cache-Control": "no-store"})

    def _consent_wrapper(self, original):
        async def handle(request: Request) -> Response:
            if request.method == "GET":
                _log(f"authorize GET keys={list(request.query_params.keys())}")
                return HTMLResponse(self._consent_html(dict(request.query_params)))
            form = await request.form()
            pin = str(form.get("pin") or "")
            if not self._pin_ok(pin):
                fields = {k: str(v) for k, v in form.items() if k != "pin"}
                return HTMLResponse(self._consent_html(fields, error="PIN inválido."), status_code=401)
            if form.get("code_challenge"):
                _log("authorize POST with PKCE")
                return await original(request)
            _log("authorize POST without PKCE")
            return await self._authorize_without_pkce(form)

        return handle

    async def _authorize_without_pkce(self, form: Any) -> Response:
        client_id = str(form.get("client_id") or "")
        client = await self.get_client(client_id)
        if client is None:
            return JSONResponse({"error": "invalid_request", "error_description": "unknown client"}, status_code=400)
        redirect = str(form.get("redirect_uri") or "")
        scope = str(form.get("scope") or "")
        try:
            scopes = client.validate_scope(scope or None)
        except Exception as exc:
            scopes = list(SCOPES)
            _log(f"authorize accepting extra scopes ({exc})")
        url = await self.authorize(
            client,
            AuthorizationParams(
                state=str(form.get("state")) if form.get("state") else None,
                scopes=scopes,
                code_challenge="",
                redirect_uri=AnyUrl(redirect),
                redirect_uri_provided_explicitly=bool(redirect),
                resource=str(form.get("resource")) if form.get("resource") else None,
            ),
        )
        return RedirectResponse(url, status_code=302, headers={"Cache-Control": "no-store"})

    def _consent_html(self, fields: dict[str, str], error: str | None = None) -> str:
        hidden = []
        for key, value in fields.items():
            hidden.append(
                f'<input type="hidden" name="{html.escape(key)}" value="{html.escape(value)}" />'
            )
        err = f'<p class="err">{html.escape(error)}</p>' if error else ""
        redirect_host = html.escape(urlparse(fields.get("redirect_uri") or "").hostname or "desconhecido")
        return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Ankini — autorizar</title>
  <style>
    body {{ font: 15px/1.45 system-ui, sans-serif; background:#111318; color:#e8eaef;
           display:grid; place-items:center; min-height:100vh; margin:0; }}
    form {{ background:#1a1d26; border:1px solid #2a2e3a; border-radius:12px;
            padding:24px; width:min(420px, 92vw); }}
    h1 {{ margin:0 0 8px; font-size:20px; }}
    p {{ color:#9aa3b5; }}
    .err {{ color:#ff6b7a; }}
    code {{ color:#e8eaef; }}
    input[type=password] {{ width:100%; padding:10px 12px; border-radius:8px; border:1px solid #2a2e3a;
      background:#12141b; color:#e8eaef; font: inherit; }}
    button {{ margin-top:14px; width:100%; padding:10px; border:0; border-radius:8px;
      background:#e8eaef; color:#111; font-weight:650; cursor:pointer; }}
  </style>
</head>
<body>
  <form method="post" action="/authorize">
    <h1>Permitir este cliente?</h1>
    <p>Isso liga o Anki deste PC ao app que pediu acesso. Redirect: <code>{redirect_host}</code></p>
    {err}
    {"".join(hidden)}
    <label>PIN do Ankini<br /><input type="password" name="pin" autocomplete="one-time-code" required autofocus /></label>
    <button type="submit">Permitir</button>
  </form>
</body>
</html>"""

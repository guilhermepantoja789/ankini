from __future__ import annotations

import json
import os
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path


def app_dir() -> Path:
    override = os.environ.get("ANKINI_DATA_DIR")
    if override:
        return Path(override)
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / "Ankini"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Ankini"
    return Path.home() / ".config" / "ankini"


def _load_dotenv() -> None:
    env_path = Path.cwd() / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def public_base_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if url.endswith("/mcp"):
        url = url[:-4].rstrip("/")
    if url and "://" not in url:
        url = f"https://{url}"
    return url


def _normalize_mcp_url(url: str | None) -> str | None:
    if not url:
        return None
    base = public_base_url(url)
    return f"{base}/mcp"


@dataclass
class Settings:
    auth_pin: str
    anki_url: str
    anki_key: str | None
    public_url: str | None
    host: str
    port: int
    config_path: Path

    @property
    def local_mcp_url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    @property
    def local_base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    @property
    def named_issuer(self) -> str | None:
        if not self.public_url:
            return None
        return public_base_url(self.public_url)


def load_settings() -> Settings:
    _load_dotenv()
    directory = app_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "config.json"

    stored: dict = {}
    if path.is_file():
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            stored = {}

    auth_pin = os.environ.get("ANKINI_AUTH_PIN") or stored.get("auth_pin") or secrets.token_hex(4)
    anki_url = os.environ.get("ANKINI_ANKI_URL") or stored.get("anki_url") or "http://127.0.0.1:8765"
    anki_key = os.environ.get("ANKINI_ANKI_KEY") or stored.get("anki_key") or None
    if anki_key == "":
        anki_key = None
    public_url = _normalize_mcp_url(
        os.environ.get("ANKINI_PUBLIC_URL") or stored.get("public_url")
    )
    host = os.environ.get("ANKINI_HOST") or stored.get("host") or "127.0.0.1"
    port = int(os.environ.get("ANKINI_PORT") or stored.get("port") or 8787)

    settings = Settings(
        auth_pin=auth_pin,
        anki_url=anki_url.rstrip("/"),
        anki_key=anki_key,
        public_url=public_url,
        host=host,
        port=port,
        config_path=path,
    )
    save_settings(settings)
    return settings


def save_settings(settings: Settings) -> None:
    payload = {
        "auth_pin": settings.auth_pin,
        "anki_url": settings.anki_url,
        "anki_key": settings.anki_key,
        "public_url": settings.public_url,
        "host": settings.host,
        "port": settings.port,
    }
    settings.config_path.parent.mkdir(parents=True, exist_ok=True)
    settings.config_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

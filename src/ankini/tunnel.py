from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

_QUICK_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def find_cloudflared() -> str | None:
    found = shutil.which("cloudflared")
    if found:
        return found
    if sys.platform == "win32":
        program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
        for candidate in (
            Path(program_files) / "cloudflared" / "cloudflared.exe",
            Path.home() / "cloudflared.exe",
        ):
            if candidate.is_file():
                return str(candidate)
    return None


class TunnelManager:
    def __init__(self) -> None:
        self._proc: subprocess.Popen[str] | None = None
        self.public_base: str | None = None
        self.error: str | None = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, local_base_url: str, timeout: float = 25.0) -> str:
        with self._lock:
            if self.running and self.public_base:
                return self.public_base

            binary = find_cloudflared()
            if not binary:
                raise RuntimeError(
                    "cloudflared não encontrado. Instale: https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/install-and-setup/installation/ "
                    "e garanta que `cloudflared` esteja no PATH."
                )

            self.stop_locked()
            self.error = None
            self.public_base = None

            creationflags = 0
            startupinfo = None
            if sys.platform == "win32":
                creationflags = subprocess.CREATE_NO_WINDOW
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            self._proc = subprocess.Popen(
                [
                    binary,
                    "tunnel",
                    "--url",
                    local_base_url,
                    "--no-autoupdate",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                startupinfo=startupinfo,
                creationflags=creationflags,
            )
            assert self._proc.stdout is not None
            lines: list[str] = []

            def reader() -> None:
                assert self._proc is not None and self._proc.stdout is not None
                for line in self._proc.stdout:
                    lines.append(line)
                    match = _QUICK_URL.search(line)
                    if match and not self.public_base:
                        self.public_base = match.group(0)

            thread = threading.Thread(target=reader, daemon=True)
            thread.start()

            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.public_base:
                    return self.public_base
                if self._proc.poll() is not None:
                    output = "".join(lines).strip() or "cloudflared encerrou sem URL."
                    self.error = output
                    raise RuntimeError(f"Falha ao abrir o túnel: {output}")
                time.sleep(0.15)

            self.stop_locked()
            raise RuntimeError("Timeout aguardando a URL pública do Cloudflare Tunnel.")

    def stop(self) -> None:
        with self._lock:
            self.stop_locked()

    def stop_locked(self) -> None:
        if self._proc is None:
            return
        proc = self._proc
        self._proc = None
        self.public_base = None
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

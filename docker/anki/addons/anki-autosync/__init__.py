"""Login AnkiWeb + sync periódico, sem GUI.

Credenciais (só o primeiro login; depois o hkey fica no volume):
  ANKIWEB_USERNAME / ANKIWEB_PASSWORD
  (aliases: ANKI_USERNAME / ANKI_PASSWORD)

  ANKI_SYNC_INTERVAL          segundos (padrão 300; 0 desliga o timer)
  ANKI_FULL_SYNC_DIRECTION    download (padrão) | upload
"""

from __future__ import annotations

import os

from aqt import gui_hooks, mw
from aqt.qt import QTimer

_NAME = "ankini-autosync"
_syncing = False
_timer: QTimer | None = None


def _log(message: str) -> None:
    print(f"[{_NAME}] {message}", flush=True)


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return default


def _want_upload() -> bool:
    return _env("ANKI_FULL_SYNC_DIRECTION", default="download").lower() == "upload"


def _finish() -> None:
    global _syncing
    _syncing = False


def _start_sync() -> None:
    global _syncing
    if _syncing:
        return
    auth = mw.pm.sync_auth()
    if not auth:
        _log("sem credencial de sync; pulando")
        return
    _syncing = True

    def task():
        return mw.col.sync_collection(auth, mw.pm.media_syncing_enabled())

    mw.taskman.run_in_background(task, _on_sync_done)


def _on_sync_done(fut) -> None:
    try:
        out = fut.result()
    except Exception as exc:  # noqa: BLE001 — o add-on não pode derrubar o Anki
        _log(f"erro no sync: {exc}")
        _finish()
        return

    new_endpoint = getattr(out, "new_endpoint", None)
    setter = getattr(mw.pm, "set_current_sync_url", None)
    if new_endpoint and setter:
        setter(new_endpoint)

    if out.required in (out.NO_CHANGES, out.NORMAL_SYNC):
        _log(f"sync ok (required={out.required})")
        _finish()
        return

    if out.required == out.FULL_DOWNLOAD:
        upload = False
    elif out.required == out.FULL_UPLOAD:
        upload = True
    else:
        upload = _want_upload()
        _log(
            "conflito de full-sync; usando "
            f"ANKI_FULL_SYNC_DIRECTION={'upload' if upload else 'download'}"
        )

    server_usn = out.server_media_usn if mw.pm.media_syncing_enabled() else None
    _full_sync(upload, server_usn)


def _full_sync(upload: bool, server_usn) -> None:
    direction = "upload" if upload else "download"
    _log(f"full sync: {direction}")
    gui_hooks.collection_will_temporarily_close(mw.col)
    mw.col.close_for_full_sync()

    def task():
        mw.col.full_upload_or_download(
            auth=mw.pm.sync_auth(), server_usn=server_usn, upload=upload
        )

    def done(fut) -> None:
        mw.reopen(after_full_sync=True)
        mw.reset()
        try:
            fut.result()
            _log(f"full {direction} concluído")
        except Exception as exc:  # noqa: BLE001
            _log(f"full {direction} falhou: {exc}")
        monitor = getattr(getattr(mw, "media_syncer", None), "start_monitoring", None)
        if monitor:
            monitor()
        _finish()

    mw.taskman.run_in_background(task, done)


def _login_then_sync() -> None:
    username = _env("ANKIWEB_USERNAME", "ANKI_USERNAME")
    password = _env("ANKIWEB_PASSWORD", "ANKI_PASSWORD")
    if not (username and password):
        _log("ANKIWEB_USERNAME/ANKIWEB_PASSWORD ausentes; sync só se já houver hkey")
        return
    _log(f"login AnkiWeb: {username}")

    def task():
        return mw.col.sync_login(username, password, mw.pm.sync_endpoint())

    def done(fut) -> None:
        try:
            auth = fut.result()
        except Exception as exc:  # noqa: BLE001
            _log(f"login falhou: {exc}")
            return
        mw.pm.set_sync_key(auth.hkey)
        mw.pm.set_sync_username(username)
        _log("login ok; hkey gravado no perfil")
        _start_sync()

    mw.taskman.run_in_background(task, done)


def _on_profile_open() -> None:
    global _timer
    if mw.pm.sync_auth():
        _log("hkey já existe; sincronizando")
        _start_sync()
    else:
        _login_then_sync()

    interval = int(_env("ANKI_SYNC_INTERVAL", default="300") or "0")
    if interval > 0:
        _timer = QTimer(mw)
        _timer.timeout.connect(_start_sync)
        _timer.start(interval * 1000)
        _log(f"sync automático a cada {interval}s")


def _on_profile_close() -> None:
    if mw.pm.sync_auth():
        _start_sync()


gui_hooks.profile_did_open.append(_on_profile_open)
gui_hooks.profile_will_close.append(_on_profile_close)

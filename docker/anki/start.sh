#!/bin/bash
set -euo pipefail

ANKI_BASE="${ANKI_BASE:-/data}"
export ANKI_BASE
ADDONS_SRC=/opt/anki-addons
ADDONS_DST="${ANKI_BASE}/addons21"

mkdir -p "${ADDONS_DST}"
cp -a "${ADDONS_SRC}/." "${ADDONS_DST}/"
python3 /opt/seed_prefs.py

ANKI_BASE="${ANKI_BASE}" python3 - <<'PY'
import json, os
from pathlib import Path

key = (os.environ.get("ANKI_CONNECT_KEY") or "").strip() or None
base = Path(os.environ.get("ANKI_BASE", "/data"))
path = base / "addons21" / "2055492159" / "config.json"
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(
    json.dumps(
        {
            "apiKey": key,
            "apiLogPath": None,
            "ignoreOriginList": [],
            "webBindAddress": "0.0.0.0",
            "webBindPort": int(os.environ.get("ANKI_CONNECT_PORT", "8765")),
            "webCorsOriginList": ["*"],
        },
        indent=2,
    )
    + "\n",
    encoding="utf-8",
)
meta = path.parent / "meta.json"
if not meta.is_file():
    meta.write_text(
        json.dumps({"name": "AnkiConnect", "mod": 1, "disabled": False}) + "\n",
        encoding="utf-8",
    )
PY

chown -R anki:anki "${ANKI_BASE}"

export DISPLAY=:99
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"
export ANKI_BASE
export XDG_RUNTIME_DIR=/tmp/anki-runtime
mkdir -p "${XDG_RUNTIME_DIR}"
chown anki:anki "${XDG_RUNTIME_DIR}"
mkdir -p /tmp/.X11-unix
chmod 1777 /tmp/.X11-unix

echo "[anki] base=${ANKI_BASE} profile=User 1 AnkiConnect=:8765" >&2

exec gosu anki bash -c '
  set -euo pipefail
  mkdir -p /tmp/.X11-unix
  Xvfb :99 -screen 0 1280x720x24 -ac +extension GLX -nolisten tcp &
  for _ in $(seq 1 50); do
    if [ -S /tmp/.X11-unix/X99 ]; then
      break
    fi
    sleep 0.1
  done
  if command -v dbus-launch >/dev/null 2>&1; then
    eval "$(dbus-launch --sh-syntax)"
  fi
  exec anki -b "${ANKI_BASE}" -p "User 1" -l en
'

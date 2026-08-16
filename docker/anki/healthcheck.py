#!/usr/bin/env python3
import json
import os
import sys
import urllib.request

payload = {"action": "version", "version": 6}
key = (os.environ.get("ANKI_CONNECT_KEY") or "").strip()
if key:
    payload["key"] = key

try:
    raw = urllib.request.urlopen(
        urllib.request.Request(
            "http://127.0.0.1:8765",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        ),
        timeout=5,
    ).read()
    body = json.loads(raw.decode())
except Exception:
    sys.exit(1)

if not isinstance(body, dict) or body.get("error") is not None or body.get("result") is None:
    sys.exit(1)

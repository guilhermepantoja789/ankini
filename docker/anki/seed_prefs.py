#!/usr/bin/env python3
"""Seed prefs21.db so Anki skips language picker and profile chooser."""

from __future__ import annotations

import os
import pickle
import random
import sqlite3
import time
from pathlib import Path

PROFILE = "User 1"


def seed(base: Path) -> None:
    db_path = base / "prefs21.db"
    if db_path.is_file():
        return
    base.mkdir(parents=True, exist_ok=True)
    now = int(time.time())
    meta = {
        "ver": 0,
        "updates": False,
        "created": now,
        "id": random.randrange(0, 2**63),
        "lastMsg": 0,
        "suppressUpdate": True,
        "firstRun": False,
        "defaultLang": "en_US",
        "check_for_updates": False,
        "last_loaded_profile_name": PROFILE,
    }
    profile = {
        "mainWindowGeom": None,
        "mainWindowState": None,
        "numBackups": 50,
        "lastOptimize": now,
        "searchHistory": [],
        "syncKey": None,
        "syncMedia": True,
        "autoSync": False,
        "allowHTML": False,
        "importMode": 1,
        "lastColour": "#00f",
        "stripHTML": True,
        "deleteMedia": False,
    }
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "create table profiles (name text primary key collate nocase, data blob not null)"
    )
    conn.execute(
        "insert into profiles values ('_global', ?)",
        (pickle.dumps(meta, protocol=4),),
    )
    conn.execute(
        "insert into profiles values (?, ?)",
        (PROFILE, pickle.dumps(profile, protocol=4)),
    )
    conn.commit()
    conn.close()


if __name__ == "__main__":
    seed(Path(os.environ.get("ANKI_BASE", "/data")))

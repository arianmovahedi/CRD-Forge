"""Persistent command history for the CLI builders."""
from __future__ import annotations

import json
import os

from . import config as config_mod


def history_path():
    cfg = config_mod.config_path()
    base = os.path.dirname(cfg) or "."
    return os.path.join(base, "history.json")


def load():
    path = history_path()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    return [str(x) for x in data if isinstance(x, str) and x.strip()]


def save(commands):
    path = history_path()
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(list(commands), fh, indent=2)
        return True
    except OSError:
        return False


def add(command, limit=None):
    """Add one command (newest first), dropping older duplicates."""
    command = (command or "").strip()
    if not command:
        return load()
    if limit is None:
        limit = int(config_mod.get("history_size") or 200)
    limit = max(1, int(limit))
    items = [c for c in load() if c != command]
    items.insert(0, command)
    items = items[:limit]
    save(items)
    return items


def remove(command):
    items = [c for c in load() if c != command]
    save(items)
    return items


def clear():
    save([])
    return []

"""Track background kubectl port-forward processes started by crdforge."""
from __future__ import annotations

import json
import os
import signal
import time

from . import config as config_mod


def state_path():
    cfg = config_mod.config_path()
    base = os.path.dirname(cfg) or "."
    return os.path.join(base, ".portforwards.json")


def load():
    try:
        with open(state_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if isinstance(item, dict) and item.get("pid"):
            out.append(item)
    return out


def save(items):
    path = state_path()
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(list(items), fh, indent=2)
        return True
    except OSError:
        return False


def alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def add(entry):
    """Add one running port-forward to the saved list."""
    if not isinstance(entry, dict) or not entry.get("pid"):
        return load()
    pid = int(entry["pid"])
    item = {
        "pid": pid,
        "context": str(entry.get("context") or ""),
        "kind": str(entry.get("kind") or "pod"),
        "name": str(entry.get("name") or ""),
        "namespace": str(entry.get("namespace") or ""),
        "local": entry.get("local"),
        "remote": entry.get("remote"),
        "command": str(entry.get("command") or ""),
        "log": str(entry.get("log") or ""),
        "started": float(entry.get("started") or time.time()),
    }
    items = [x for x in load() if int(x.get("pid") or 0) != pid]
    items.append(item)
    save(items)
    return items


def list_entries(prune=False):
    """Return saved port-forwards with an ``alive`` flag."""
    items = load()
    out = []
    for item in items:
        row = dict(item)
        row["alive"] = alive(item.get("pid"))
        out.append(row)
    if prune:
        out = [x for x in out if x["alive"]]
        save(out)
    return out


def stop(pid):
    """Stop one port-forward by PID and remove it from the list."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False, "invalid port-forward PID"
    removed = False
    items = load()
    kept = [x for x in items if int(x.get("pid") or 0) != pid]
    removed = len(kept) != len(items)
    was_alive = alive(pid)
    if was_alive:
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError as exc:
                return False, str(exc)
    save(kept)
    if not was_alive:
        return bool(removed), None if removed else "port-forward is not running"
    return True, None


def clear_dead():
    items = load()
    kept = [x for x in items if alive(x.get("pid"))]
    save(kept)
    return kept


def label(entry):
    kind = entry.get("kind") or "pod"
    name = entry.get("name") or "?"
    where = f"{kind}/{name}"
    ns = entry.get("namespace") or ""
    if ns:
        where += f" -n {ns}"
    ctx = entry.get("context") or ""
    if ctx:
        where += f" --context {ctx}"
    ports = ""
    if entry.get("local") and entry.get("remote"):
        ports = f"  {entry['local']}:{entry['remote']}"
    return where + ports

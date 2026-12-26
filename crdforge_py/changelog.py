"""Local change log for applies (time, context, resources, result)."""
from __future__ import annotations

import json
import os
import time

from . import applyops
from . import config as config_mod


def changelog_path():
    cfg = config_mod.config_path()
    base = os.path.dirname(cfg) or "."
    return os.path.join(base, ".changelog.json")


def load():
    path = changelog_path()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    return [x for x in data if isinstance(x, dict)]


def save(entries):
    path = changelog_path()
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(list(entries), fh, indent=2)
        return True
    except OSError:
        return False


def add(entry, limit=None):
    """Add one entry (newest first) and keep at most ``limit`` entries."""
    if limit is None:
        try:
            limit = int(config_mod.get("changelog_size") or 200)
        except (TypeError, ValueError):
            limit = 200
    limit = max(1, int(limit))
    item = {
        "ts": entry.get("ts") or time.strftime("%Y-%m-%d %H:%M:%S"),
        "context": str(entry.get("context") or ""),
        "action": str(entry.get("action") or "apply"),
        "path": str(entry.get("path") or ""),
        "resources": [str(x) for x in (entry.get("resources") or [])],
        "ok": bool(entry.get("ok", True)),
        "summary": str(entry.get("summary") or ""),
        "output": str(entry.get("output") or "")[:4000],
    }
    items = [item] + load()
    items = items[:limit]
    save(items)
    return items


def remove(index):
    items = load()
    if 0 <= index < len(items):
        items.pop(index)
        save(items)
    return items


def clear():
    save([])
    return []


def build_entry(context, action, path, output, ok, resources=None,
                release=None, namespace=None, summary=None):
    """Build a change log entry from an apply or helm result."""
    if resources is None:
        resources = []
        if path and os.path.isfile(path):
            for ref in applyops.parse_resources_file(path):
                resources.append(applyops.ref_label(ref))
    if release:
        label = f"helm:{release}"
        if namespace:
            label += f" -n {namespace}"
        resources = [label]
    text = (output or "").strip()
    first = ""
    for line in text.splitlines():
        if line.strip():
            first = line.strip()
            break
    if summary is None:
        summary = first if first else ("applied" if ok else "failed")
    return {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "context": context or "",
        "action": action or "apply",
        "path": path or "",
        "resources": resources,
        "ok": bool(ok),
        "summary": summary[:200],
        "output": text,
    }


def log_entry(context, action, path, output, ok, resources=None,
              release=None, namespace=None, summary=None):
    entry = build_entry(context, action, path, output, ok,
                        resources=resources, release=release,
                        namespace=namespace, summary=summary)
    add(entry)
    return entry

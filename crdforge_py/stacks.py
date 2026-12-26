"""Saved stacks (bundles): ordered manifest files applied together."""
from __future__ import annotations

import json
import os

from . import config as config_mod


def stacks_path():
    cfg = config_mod.config_path()
    base = os.path.dirname(cfg) or "."
    return os.path.join(base, ".stacks.json")


def _clean_name(name):
    return str(name or "").strip()


def _norm_path(path):
    return os.path.abspath(os.path.expanduser(str(path or "")))


def load():
    path = stacks_path()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = _clean_name(item.get("name"))
        if not name:
            continue
        paths = [_norm_path(p) for p in (item.get("paths") or []) if str(p).strip()]
        out.append({"name": name, "paths": paths})
    return out


def save(stacks):
    path = stacks_path()
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(list(stacks), fh, indent=2)
        return True
    except OSError:
        return False


def get(name):
    name = _clean_name(name)
    return next((s for s in load() if s["name"] == name), None)


def create(name, paths=None):
    name = _clean_name(name)
    if not name:
        return False, "stack name is empty"
    stacks = load()
    if any(s["name"] == name for s in stacks):
        return False, f"stack '{name}' already exists"
    clean = []
    for p in paths or []:
        np = _norm_path(p)
        if np not in clean:
            clean.append(np)
    stacks.append({"name": name, "paths": clean})
    save(stacks)
    return True, None


def add_path(name, path):
    """Add a manifest to a stack.  The stack is created when missing."""
    name = _clean_name(name)
    if not name:
        return False, "stack name is empty"
    if not str(path or "").strip():
        return False, "manifest path is empty"
    np = _norm_path(path)
    stacks = load()
    stack = next((s for s in stacks if s["name"] == name), None)
    if stack is None:
        stack = {"name": name, "paths": []}
        stacks.append(stack)
    if np in stack["paths"]:
        return False, f"{os.path.basename(np)} is already in stack '{name}'"
    stack["paths"].append(np)
    save(stacks)
    return True, None


def remove_path(name, path):
    name = _clean_name(name)
    np = _norm_path(path)
    stacks = load()
    stack = next((s for s in stacks if s["name"] == name), None)
    if stack is None:
        return False, f"stack '{name}' not found"
    if np not in stack["paths"]:
        return False, "manifest is not in this stack"
    stack["paths"].remove(np)
    save(stacks)
    return True, None


def delete(name):
    name = _clean_name(name)
    stacks = load()
    kept = [s for s in stacks if s["name"] != name]
    if len(kept) == len(stacks):
        return False, f"stack '{name}' not found"
    save(kept)
    return True, None


def missing(stack):
    return [p for p in (stack or {}).get("paths") or [] if not os.path.isfile(p)]

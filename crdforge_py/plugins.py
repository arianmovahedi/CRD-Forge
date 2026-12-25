"""Local plugin loader: YAML/JSON action lists and trusted Python files."""
from __future__ import annotations

import importlib.util
import json
import os

import yaml


def _norm_action(item, source):
    if not isinstance(item, dict):
        return None
    name = str(item.get("name") or "").strip()
    command = str(item.get("command") or "").strip()
    if not name or not command:
        return None
    return {"name": name, "description": str(item.get("description") or "").strip(),
            "command": command, "key": str(item.get("key") or "").strip(),
            "source": source}


def _load_data_file(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if path.lower().endswith(".json"):
        data = json.loads(text)
    else:
        data = yaml.safe_load(text)
    if isinstance(data, dict):
        data = data.get("actions") or [data]
    if not isinstance(data, list):
        return []
    return [a for a in (_norm_action(x, os.path.basename(path)) for x in data) if a]


def _load_python_file(path):
    spec = importlib.util.spec_from_file_location("crdforge_plugin_" + str(abs(hash(path))), path)
    if spec is None or spec.loader is None:
        return []
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    actions = mod.actions() if hasattr(mod, "actions") else []
    if not isinstance(actions, list):
        return []
    return [a for a in (_norm_action(x, os.path.basename(path)) for x in actions) if a]


def load_plugins(directory):
    """Load plugin actions from a local directory.

    Returns {'actions': [...], 'errors': [...], 'dir': str}.
    Only put trusted files in the plugin folder: Python plugins run code.
    """
    directory = os.path.expanduser(directory or "plugins")
    out = {"actions": [], "errors": [], "dir": directory}
    if not os.path.isdir(directory):
        return out
    try:
        names = sorted(os.listdir(directory))
    except OSError as exc:
        out["errors"].append(str(exc))
        return out
    for name in names:
        if name.startswith("."):
            continue
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        low = name.lower()
        try:
            if low.endswith((".yaml", ".yml", ".json")):
                out["actions"] += _load_data_file(path)
            elif low.endswith(".py"):
                out["actions"] += _load_python_file(path)
        except Exception as exc:
            out["errors"].append(f"{name}: {exc}")
    return out

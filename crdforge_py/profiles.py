"""Shareable config profiles."""
from __future__ import annotations

import os

import yaml

from . import config as config_mod

PROFILE_EXTS = (".yaml", ".yml")


def profile_dir_default():
    return config_mod.DEFAULTS.get("profile_dir", "profiles")


def list_profiles(directory):
    directory = os.path.expanduser(directory or "profiles")
    if not os.path.isdir(directory):
        return []
    rows = []
    for name in sorted(os.listdir(directory)):
        if name.startswith(".") or not name.lower().endswith(PROFILE_EXTS):
            continue
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        rows.append({"name": name, "path": path, "size": st.st_size,
                     "mtime": st.st_mtime})
    return rows


def _safe_name(name):
    clean = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in str(name or "").strip())
    clean = clean.strip(".-")
    return clean or "profile"


def save_profile(directory, name, cfg, context=""):
    """Save selected config keys (and optional context) as a YAML profile."""
    directory = os.path.expanduser(directory or "profiles")
    try:
        os.makedirs(directory, exist_ok=True)
        path = os.path.join(directory, _safe_name(name) + ".yaml")
        data = {}
        for key in config_mod.DOCS:
            if key in cfg:
                data[key] = cfg[key]
        if context:
            data["kube_context"] = context
        with open(path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(data, fh, sort_keys=True, default_flow_style=False)
        return {"ok": True, "path": path, "error": None}
    except OSError as exc:
        return {"ok": False, "path": None, "error": str(exc)}


def load_profile(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        if not isinstance(data, dict):
            return {"ok": False, "values": {}, "error": "profile is not a mapping"}
        return {"ok": True, "values": data, "error": None}
    except (OSError, yaml.YAMLError) as exc:
        return {"ok": False, "values": {}, "error": str(exc)}


def apply_profile(path):
    """Load a profile and write its known keys to config.toml."""
    res = load_profile(path)
    if not res["ok"]:
        return res
    changes = {k: v for k, v in res["values"].items() if k in config_mod.DOCS}
    try:
        cfg = config_mod.set_values(changes)
    except OSError as exc:
        return {"ok": False, "values": {}, "error": str(exc), "config": None}
    return {"ok": True, "values": res["values"], "error": None, "config": cfg}


def delete_profile(path):
    try:
        os.remove(path)
        return True, None
    except OSError as exc:
        return False, str(exc)

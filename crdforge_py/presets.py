"""Custom team role presets stored in the database."""
from __future__ import annotations

import time

from sqlalchemy import select

from . import audit, db, roles
from .models import RolePreset


def _csv(value):
    if value is None:
        return []
    if isinstance(value, str):
        parts = value.replace("\n", ",").split(",")
    else:
        parts = list(value)
    return [str(p).strip() for p in parts if str(p).strip()]


def _key(value):
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not text:
        raise ValueError("preset name is empty")
    return text


def _row(preset):
    if preset is None:
        return None
    return {"name": preset.name, "label": preset.label,
            "description": preset.description,
            "sections": _csv(preset.sections), "tools": _csv(preset.tools),
            "groups": _csv(preset.groups), "created_at": preset.created_at,
            "updated_at": preset.updated_at}


def _role_info(preset):
    sections = preset["sections"]
    tools = preset["tools"]
    return {
        "label": preset["label"] or preset["name"],
        "description": preset["description"] or "Custom team role preset.",
        "groups": None,
        "entries": None,
        "sections": None if not sections or "*" in sections else set(sections),
        "tools": None if not tools or "*" in tools else set(tools),
    }


def register_preset(preset):
    if isinstance(preset, str):
        preset = get_preset(preset)
    if not preset:
        return None
    key = _key(preset["name"])
    roles.ROLES[key] = _role_info(preset)
    if key not in roles.ROLE_ORDER:
        roles.ROLE_ORDER.append(key)
    return roles.ROLES[key]


def save_preset(name, label="", description="", sections=None, tools=None,
                groups=None, path=None, config=None, update=False, actor="cli"):
    key = _key(name)
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        preset = session.get(RolePreset, key)
        if preset is not None and not update:
            raise ValueError(f"role preset already exists: {key}")
        if preset is None:
            preset = RolePreset(name=key, created_at=now)
            session.add(preset)
        preset.label = str(label or key.replace("_", " ").title())
        preset.description = str(description or "")
        preset.sections = ",".join(_csv(sections))
        preset.tools = ",".join(_csv(tools))
        preset.groups = ",".join(_csv(groups))
        preset.updated_at = now
    preset = get_preset(key, path=path, config=config)
    register_preset(preset)
    audit.log("preset.save", key, preset["label"], actor=actor, config=config)
    return preset


def get_preset(name, path=None, config=None):
    key = str(name or "").strip().lower().replace("-", "_").replace(" ", "_")
    try:
        with db.session_scope(path=path, config=config) as session:
            return _row(session.get(RolePreset, key))
    except Exception:
        return None


def list_presets(path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(select(RolePreset).order_by(RolePreset.name)).all()
        return [_row(r) for r in rows]


def delete_preset(name, path=None, config=None, actor="cli"):
    key = _key(name)
    with db.session_scope(path=path, config=config) as session:
        preset = session.get(RolePreset, key)
        if preset is None:
            return False
        session.delete(preset)
    roles.ROLES.pop(key, None)
    if key in roles.ROLE_ORDER:
        roles.ROLE_ORDER.remove(key)
    audit.log("preset.delete", key, "", actor=actor, config=config)
    return True


def load_into_roles(path=None, config=None):
    presets = list_presets(path=path, config=config)
    for preset in presets:
        register_preset(preset)
    return presets

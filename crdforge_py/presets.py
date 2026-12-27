"""Custom team role presets stored in the database."""
from __future__ import annotations

import time

from . import audit, auth, roles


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


def _row(row):
    if row is None:
        return None
    return {"name": row["name"], "label": row["label"],
            "description": row["description"],
            "sections": _csv(row["sections"]), "tools": _csv(row["tools"]),
            "groups": _csv(row["groups"]), "created_at": row["created_at"],
            "updated_at": row["updated_at"]}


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
    with auth._connect(path, config) as conn:
        old = conn.execute("SELECT name FROM role_presets WHERE name = ?",
                           (key,)).fetchone()
        if old is not None and not update:
            raise ValueError(f"role preset already exists: {key}")
        conn.execute(
            "INSERT INTO role_presets(name, label, description, sections, tools, groups, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET label = excluded.label, "
            "description = excluded.description, sections = excluded.sections, "
            "tools = excluded.tools, groups = excluded.groups, "
            "updated_at = excluded.updated_at",
            (key, str(label or key.replace("_", " ").title()), str(description or ""),
             ",".join(_csv(sections)), ",".join(_csv(tools)), ",".join(_csv(groups)),
             now, now))
        conn.commit()
    preset = get_preset(key, path=path, config=config)
    register_preset(preset)
    audit.log("preset.save", key, preset["label"], actor=actor, config=config)
    return preset


def get_preset(name, path=None, config=None):
    key = str(name or "").strip().lower().replace("-", "_").replace(" ", "_")
    try:
        with auth._connect(path, config) as conn:
            row = conn.execute("SELECT * FROM role_presets WHERE name = ?",
                               (key,)).fetchone()
    except Exception:
        return None
    return _row(row)


def list_presets(path=None, config=None):
    with auth._connect(path, config) as conn:
        rows = conn.execute("SELECT * FROM role_presets ORDER BY name").fetchall()
    return [_row(r) for r in rows]


def delete_preset(name, path=None, config=None, actor="cli"):
    key = _key(name)
    with auth._connect(path, config) as conn:
        cur = conn.execute("DELETE FROM role_presets WHERE name = ?", (key,))
        conn.commit()
    if cur.rowcount:
        roles.ROLES.pop(key, None)
        if key in roles.ROLE_ORDER:
            roles.ROLE_ORDER.remove(key)
        audit.log("preset.delete", key, "", actor=actor, config=config)
    return cur.rowcount > 0


def load_into_roles(path=None, config=None):
    for preset in list_presets(path=path, config=config):
        register_preset(preset)
    return list_presets(path=path, config=config)

"""Team workspaces: groups, members, group sections, and shared files."""
from __future__ import annotations

import os
import stat
import time

from . import auth, config as config_mod, db


def _key(value, label="name"):
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not text or "/" in text or "\\" in text or text in (".", ".."):
        raise ValueError(f"invalid {label}")
    return text


def _csv(value):
    if value is None:
        return []
    if isinstance(value, str):
        parts = value.replace("\n", ",").split(",")
    else:
        parts = list(value)
    return [str(p).strip() for p in parts if str(p).strip()]


def workspaces_home(config=None):
    env = os.environ.get("CRDFORGE_WORKSPACES_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    configured = str(cfg.get("workspaces_home") or "").strip()
    if configured:
        return os.path.abspath(os.path.expanduser(configured))
    base = auth.users_home_base(None, cfg)
    return os.path.join(os.path.dirname(base), "workspaces")


def workspace_path(name, config=None, path=None):
    if path:
        return os.path.abspath(os.path.expanduser(str(path)))
    return os.path.join(workspaces_home(config), _key(name, "group"))


def _row_group(row):
    if row is None:
        return None
    from . import roles
    name = row["name"]
    sections = _csv(row["sections"])
    tools = _csv(row["tools"])
    return {
        "name": name,
        "description": row["description"],
        "sections": sections,
        "tools": tools,
        "workspace": row["workspace"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def add_group(name, description="", sections=None, tools=None, workspace="",
              path=None, config=None, update=False):
    key = _key(name, "group")
    target = workspace_path(key, config, workspace or None)
    now = time.time()
    with auth._connect(path, config) as conn:
        old = conn.execute("SELECT name FROM groups WHERE name = ?", (key,)).fetchone()
        if old is not None and not update:
            raise ValueError(f"group already exists: {key}")
        conn.execute(
            "INSERT INTO groups(name, description, sections, tools, workspace, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
            "description = excluded.description, sections = excluded.sections, "
            "tools = excluded.tools, workspace = excluded.workspace, "
            "updated_at = excluded.updated_at",
            (key, str(description or ""), ",".join(_csv(sections)),
             ",".join(_csv(tools)), target, now, now))
        conn.commit()
    os.makedirs(target, exist_ok=True)
    try:
        os.chmod(target, 0o770)
    except OSError:
        pass
    return get_group(key, path=path, config=config)


def get_group(name, path=None, config=None):
    key = _key(name, "group")
    with auth._connect(path, config) as conn:
        row = conn.execute("SELECT * FROM groups WHERE name = ?", (key,)).fetchone()
        if row is None:
            return None
        info = _row_group(row)
        info["members"] = [r["username"] for r in conn.execute(
            "SELECT username FROM group_members WHERE group_name = ? ORDER BY username",
            (key,)).fetchall()]
    return info


def list_groups(path=None, config=None, username=None):
    with auth._connect(path, config) as conn:
        if username:
            rows = conn.execute(
                "SELECT g.* FROM groups g JOIN group_members m ON m.group_name = g.name "
                "WHERE m.username = ? ORDER BY g.name", (username,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM groups ORDER BY name").fetchall()
        out = []
        for row in rows:
            info = _row_group(row)
            info["members"] = [r["username"] for r in conn.execute(
                "SELECT username FROM group_members WHERE group_name = ? ORDER BY username",
                (row["name"],)).fetchall()]
            out.append(info)
    return out


def delete_group(name, path=None, config=None, delete_files=False):
    key = _key(name, "group")
    info = get_group(key, path=path, config=config)
    if info is None:
        return False
    with auth._connect(path, config) as conn:
        conn.execute("DELETE FROM group_members WHERE group_name = ?", (key,))
        conn.execute("DELETE FROM groups WHERE name = ?", (key,))
        conn.commit()
    if delete_files and info["workspace"] and os.path.isdir(info["workspace"]):
        import shutil
        shutil.rmtree(info["workspace"], ignore_errors=True)
    return True


def add_member(group, username, path=None, config=None):
    key = _key(group, "group")
    username = str(username or "").strip()
    if get_group(key, path=path, config=config) is None:
        raise ValueError(f"group not found: {key}")
    if auth.get_user(username, path=path, config=config) is None:
        raise ValueError(f"user not found: {username}")
    with auth._connect(path, config) as conn:
        conn.execute(
            "INSERT INTO group_members(group_name, username, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT(group_name, username) DO NOTHING", (key, username, time.time()))
        conn.commit()
    return True


def remove_member(group, username, path=None, config=None):
    key = _key(group, "group")
    with auth._connect(path, config) as conn:
        cur = conn.execute(
            "DELETE FROM group_members WHERE group_name = ? AND username = ?",
            (key, str(username or "").strip()))
        conn.commit()
    return cur.rowcount > 0


def user_groups(username, path=None, config=None):
    with auth._connect(path, config) as conn:
        rows = conn.execute(
            "SELECT g.* FROM groups g JOIN group_members m ON m.group_name = g.name "
            "WHERE m.username = ? ORDER BY g.name", (str(username or "").strip(),)).fetchall()
        return [_row_group(r) for r in rows]


def group_section_allowed(group, section):
    info = group if isinstance(group, dict) else get_group(group)
    if info is None:
        return False
    if not info["sections"] or "*" in info["sections"]:
        return True
    return section in info["sections"]


def user_section_allowed(username, role, section, path=None, config=None):
    """Role access first, then extra sections granted by the user's groups."""
    from . import roles
    if roles.section_allowed(role, section):
        return True
    for group in user_groups(username, path=path, config=config):
        if group_section_allowed(group, section):
            return True
    return False


def user_tools(username, role=None, path=None, config=None):
    from . import roles
    base = list(roles.allowed_tools(role)) if role else []
    for group in user_groups(username, path=path, config=config):
        for tool in group["tools"]:
            if tool == "*":
                return list(roles._ALL_TOOLS)
            if tool not in base:
                base.append(tool)
    return base


def save_group_file(group, filename, content, path=None, config=None):
    info = get_group(group, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {group}")
    name = os.path.basename(str(filename or "").strip())
    if not name or name in (".", ".."):
        raise ValueError("invalid file name")
    target_dir = info["workspace"]
    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, name)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(str(content))
    return target


def list_group_files(group, path=None, config=None):
    info = get_group(group, path=path, config=config)
    if info is None or not os.path.isdir(info["workspace"]):
        return []
    out = []
    for name in sorted(os.listdir(info["workspace"])):
        full = os.path.join(info["workspace"], name)
        if os.path.isfile(full):
            out.append({"name": name, "path": full, "size": os.path.getsize(full),
                        "updated_at": os.path.getmtime(full)})
    return out


def group_item_counts(path=None, config=None):
    """Return item counts for each group: members, templates, approvals, files."""
    out = []
    for info in list_groups(path=path, config=config):
        with auth._connect(path, config) as conn:
            templates = conn.execute(
                "SELECT COUNT(*) AS n FROM templates WHERE group_name = ?",
                (info["name"],)).fetchone()["n"]
            approvals = conn.execute(
                "SELECT COUNT(*) AS n FROM change_requests WHERE group_name = ?",
                (info["name"],)).fetchone()["n"]
        files = list_group_files(info["name"], path=path, config=config)
        out.append({
            "name": info["name"],
            "description": info["description"],
            "members": len(info["members"]),
            "templates": templates,
            "approvals": approvals,
            "files": len(files),
            "sections": info["sections"],
            "tools": info["tools"],
            "workspace": info["workspace"],
        })
    return out

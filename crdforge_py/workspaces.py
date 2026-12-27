"""Team workspaces: groups, members, group sections, and shared files."""
from __future__ import annotations

import os
import stat
import time

from sqlalchemy import delete, func, select

from . import auth, config as config_mod, db
from .models import ChangeRequest, Group, GroupMember, Template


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


def _row_group(group, members=None):
    if group is None:
        return None
    from . import roles
    name = group.name
    sections = _csv(group.sections)
    tools = _csv(group.tools)
    return {
        "name": name,
        "description": group.description,
        "sections": sections,
        "tools": tools,
        "workspace": group.workspace,
        "members": list(members or []),
        "created_at": group.created_at,
        "updated_at": group.updated_at,
    }


def _members_for(session, group_name):
    return list(session.scalars(
        select(GroupMember.username)
        .where(GroupMember.group_name == group_name)
        .order_by(GroupMember.username)).all())


def add_group(name, description="", sections=None, tools=None, workspace="",
              path=None, config=None, update=False):
    key = _key(name, "group")
    target = workspace_path(key, config, workspace or None)
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        group = session.get(Group, key)
        if group is not None and not update:
            raise ValueError(f"group already exists: {key}")
        if group is None:
            group = Group(name=key, created_at=now)
            session.add(group)
        group.description = str(description or "")
        group.sections = ",".join(_csv(sections))
        group.tools = ",".join(_csv(tools))
        group.workspace = target
        group.updated_at = now
    os.makedirs(target, exist_ok=True)
    try:
        os.chmod(target, 0o770)
    except OSError:
        pass
    return get_group(key, path=path, config=config)


def get_group(name, path=None, config=None):
    key = _key(name, "group")
    with db.session_scope(path=path, config=config) as session:
        group = session.get(Group, key)
        if group is None:
            return None
        return _row_group(group, _members_for(session, key))


def list_groups(path=None, config=None, username=None):
    with db.session_scope(path=path, config=config) as session:
        if username:
            rows = session.scalars(
                select(Group)
                .join(GroupMember, GroupMember.group_name == Group.name)
                .where(GroupMember.username == username)
                .order_by(Group.name)).all()
        else:
            rows = session.scalars(select(Group).order_by(Group.name)).all()
        return [_row_group(row, _members_for(session, row.name)) for row in rows]


def delete_group(name, path=None, config=None, delete_files=False):
    key = _key(name, "group")
    info = get_group(key, path=path, config=config)
    if info is None:
        return False
    with db.session_scope(path=path, config=config) as session:
        session.execute(delete(GroupMember).where(GroupMember.group_name == key))
        group = session.get(Group, key)
        if group is not None:
            session.delete(group)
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
    with db.session_scope(path=path, config=config) as session:
        member = session.get(GroupMember, (key, username))
        if member is None:
            session.add(GroupMember(group_name=key, username=username,
                                    created_at=time.time()))
    return True


def remove_member(group, username, path=None, config=None):
    key = _key(group, "group")
    with db.session_scope(path=path, config=config) as session:
        result = session.execute(
            delete(GroupMember)
            .where(GroupMember.group_name == key)
            .where(GroupMember.username == str(username or "").strip()))
        return (result.rowcount or 0) > 0


def user_groups(username, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(
            select(Group)
            .join(GroupMember, GroupMember.group_name == Group.name)
            .where(GroupMember.username == str(username or "").strip())
            .order_by(Group.name)).all()
        return [_row_group(row, _members_for(session, row.name)) for row in rows]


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


def reassign_workspace(group, new_path, path=None, config=None):
    """Move a group workspace folder to a new path and save it on the group."""
    import shutil
    key = _key(group, "group")
    info = get_group(key, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {key}")
    target = os.path.abspath(os.path.expanduser(str(new_path or "").strip()))
    if not str(new_path or "").strip():
        raise ValueError("workspace path is empty")
    old = str(info.get("workspace") or "").strip()
    old_abs = os.path.abspath(os.path.expanduser(old)) if old else ""
    if old_abs and old_abs != target and os.path.isdir(old_abs):
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if not os.path.exists(target):
            shutil.move(old_abs, target)
        else:
            os.makedirs(target, exist_ok=True)
            for name in os.listdir(old_abs):
                src = os.path.join(old_abs, name)
                dst = os.path.join(target, name)
                if not os.path.exists(dst):
                    shutil.move(src, dst)
            try:
                os.rmdir(old_abs)
            except OSError:
                pass
    os.makedirs(target, exist_ok=True)
    try:
        os.chmod(target, 0o770)
    except OSError:
        pass
    with db.session_scope(path=path, config=config) as session:
        row = session.get(Group, key)
        row.workspace = target
        row.updated_at = time.time()
    try:
        from . import audit
        audit.log("group.workspace", key, target, actor="cli", config=config)
    except Exception:
        pass
    return target


def move_users(from_group, to_group, usernames=None, path=None, config=None):
    """Move selected users (or all members) from one group to another."""
    src = get_group(from_group, path=path, config=config)
    if src is None:
        raise ValueError(f"group not found: {from_group}")
    dst = get_group(to_group, path=path, config=config)
    if dst is None:
        raise ValueError(f"group not found: {to_group}")
    if src["name"] == dst["name"]:
        raise ValueError("source and target group are the same")
    names = [str(u or "").strip() for u in usernames] if usernames else list(src["members"])
    names = [u for u in names if u]
    results = []
    for username in names:
        if username not in src["members"]:
            results.append({"username": username, "ok": False,
                            "error": f"not a member of {src['name']}"})
            continue
        try:
            add_member(dst["name"], username, path=path, config=config)
            remove_member(src["name"], username, path=path, config=config)
            results.append({"username": username, "ok": True, "error": ""})
        except ValueError as exc:
            results.append({"username": username, "ok": False, "error": str(exc)})
    try:
        from . import audit
        audit.log("group.move_users", f"{src['name']}->{dst['name']}",
                  ",".join(u for u in names), actor="cli", config=config)
    except Exception:
        pass
    return results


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
    with db.session_scope(path=path, config=config) as session:
        groups = session.scalars(select(Group).order_by(Group.name)).all()
        for group in groups:
            info = _row_group(group, _members_for(session, group.name))
            templates = session.scalar(
                select(func.count()).select_from(Template)
                .where(Template.group_name == info["name"]))
            approvals = session.scalar(
                select(func.count()).select_from(ChangeRequest)
                .where(ChangeRequest.group_name == info["name"]))
            files = list_group_files(info["name"], path=path, config=config)
            out.append({
                "name": info["name"],
                "description": info["description"],
                "members": len(info["members"]),
                "templates": int(templates or 0),
                "approvals": int(approvals or 0),
                "files": len(files),
                "sections": info["sections"],
                "tools": info["tools"],
                "workspace": info["workspace"],
            })
    return out

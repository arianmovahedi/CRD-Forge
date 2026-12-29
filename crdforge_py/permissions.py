"""Cluster and namespace access rules for users and groups.

Rules add scope limits on top of the normal role. If a user (or one of the
user's groups) has no scope rules, the role alone decides access. If any rule
exists, at least one rule must cover the requested cluster, namespace, and
access level.
"""
from __future__ import annotations

import time

from sqlalchemy import select

from . import audit, auth, db, workspaces
from .models import ScopePermission

ACCESS_ORDER = {"read": 1, "write": 2, "apply": 2, "approve": 3, "admin": 3}


def _norm(value, default="*"):
    text = str(value or "").strip()
    return text if text else default


def _norm_access(access):
    key = str(access or "read").strip().lower()
    if key not in ACCESS_ORDER:
        raise ValueError("access must be one of: read, write, apply, approve, admin")
    return key


def _row(row):
    if row is None:
        return None
    return {
        "id": row.id, "subject_type": row.subject_type, "subject": row.subject,
        "cluster": row.cluster, "namespace": row.namespace,
        "access": row.access, "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def set_permission(subject, cluster="*", namespace="*", access="read",
                   subject_type="user", path=None, config=None, actor="cli"):
    """Create or update one cluster/namespace rule for a user or group."""
    kind = str(subject_type or "user").strip().lower()
    if kind not in ("user", "group"):
        raise ValueError("subject_type must be user or group")
    name = str(subject or "").strip()
    if not name:
        raise ValueError("subject is empty")
    if kind == "user" and auth.get_user(name, path=path, config=config) is None:
        raise ValueError(f"user not found: {name}")
    if kind == "group":
        info = workspaces.get_group(name, path=path, config=config)
        if info is None:
            raise ValueError(f"group not found: {name}")
        name = info["name"]
    cluster_key = _norm(cluster)
    namespace_key = _norm(namespace)
    level = _norm_access(access)
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(
            select(ScopePermission).where(
                ScopePermission.subject_type == kind,
                ScopePermission.subject == name)).all()
        existing = next((r for r in rows if r.cluster == cluster_key
                         and r.namespace == namespace_key), None)
        if existing is None:
            existing = ScopePermission(
                id=db.new_id("perm"), subject_type=kind, subject=name,
                cluster=cluster_key, namespace=namespace_key, access=level,
                created_at=now, updated_at=now)
            session.add(existing)
        else:
            existing.access = level
            existing.updated_at = now
        row_id = existing.id
    audit.log("permission.set", f"{kind}:{name}",
              f"{cluster_key}/{namespace_key} {level}",
              actor=actor, path=path, config=config)
    return get_permission(row_id, path=path, config=config)


def get_permission(permission_id, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        return _row(session.get(ScopePermission, str(permission_id)))


def list_permissions(subject=None, subject_type=None, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        query = select(ScopePermission).order_by(
            ScopePermission.subject_type, ScopePermission.subject,
            ScopePermission.cluster, ScopePermission.namespace)
        if subject:
            query = query.where(ScopePermission.subject == str(subject).strip())
        if subject_type:
            query = query.where(ScopePermission.subject_type ==
                               str(subject_type).strip().lower())
        return [_row(r) for r in session.scalars(query).all()]


def remove_permission(permission_id, path=None, config=None, actor="cli"):
    with db.session_scope(path=path, config=config) as session:
        row = session.get(ScopePermission, str(permission_id))
        if row is None:
            return False
        target = f"{row.subject_type}:{row.subject} {row.cluster}/{row.namespace}"
        session.delete(row)
    audit.log("permission.remove", target, "", actor=actor,
              path=path, config=config)
    return True


def clear_subject_permissions(subject, subject_type="user", path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(
            select(ScopePermission).where(
                ScopePermission.subject_type == str(subject_type).lower(),
                ScopePermission.subject == str(subject).strip())).all()
        for row in rows:
            session.delete(row)
        return len(rows)


def _subjects(username, path=None, config=None):
    name = str(username or "").strip()
    if not name:
        return set()
    names = {("user", name)}
    try:
        for group in workspaces.user_groups(name, path=path, config=config):
            names.add(("group", group["name"]))
    except Exception:
        pass
    return names


def rules_for(username, path=None, config=None):
    subjects = _subjects(username, path=path, config=config)
    if not subjects:
        return []
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(select(ScopePermission)).all()
        return [_row(r) for r in rows
                if (r.subject_type, r.subject) in subjects]


def check(username, cluster=None, namespace=None, access="read",
          role=None, path=None, config=None):
    """Return True when the user may access the cluster and namespace."""
    needed = ACCESS_ORDER[_norm_access(access)]
    if role is None and username:
        user = auth.get_user(username, path=path, config=config)
        role = (user or {}).get("role")
    if role in ("all", "cluster_admin"):
        return True
    rules = rules_for(username, path=path, config=config) if username else []
    if not rules:
        return True
    cluster_key = str(cluster or "").strip()
    namespace_key = str(namespace or "").strip()
    for rule in rules:
        if rule["cluster"] not in ("*", cluster_key) and cluster_key != "*":
            continue
        if cluster_key == "*" and rule["cluster"] != "*":
            continue
        if rule["namespace"] not in ("*", namespace_key) and namespace_key != "*":
            continue
        if namespace_key == "*" and rule["namespace"] != "*":
            continue
        if ACCESS_ORDER.get(rule["access"], 0) < needed:
            continue
        return True
    return False


def require(username, cluster=None, namespace=None, access="read",
            role=None, path=None, config=None):
    if not check(username, cluster=cluster, namespace=namespace, access=access,
                 role=role, path=path, config=config):
        where = f"{cluster or '*'}/{namespace or '*'}"
        raise PermissionError(f"access denied for {username or 'anonymous'} on {where}")
    return True


def format_rules(rows):
    if not rows:
        return "no scope rules (role decides)"
    lines = []
    for row in rows:
        lines.append(
            f"{row['id']:<16} {row['subject_type']}:{row['subject']:<16} "
            f"cluster={row['cluster']} namespace={row['namespace']} "
            f"access={row['access']}")
    return "\n".join(lines)

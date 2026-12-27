"""Record applied manifest versions and show who changed what between them."""
from __future__ import annotations

import difflib
import time

from sqlalchemy import select

from . import audit, db
from .models import ApplyVersion


def _row(version, include_manifest=True):
    if version is None:
        return None
    out = {
        "id": version.id,
        "path": version.path,
        "actor": version.actor,
        "context": version.context,
        "detail": version.detail,
        "created_at": version.created_at,
    }
    if include_manifest:
        out["manifest"] = version.manifest
    return out


def record_manifest(path, manifest, actor="", context="", detail="",
                    config=None, db_path=None):
    """Save the manifest text that was applied."""
    text = str(manifest or "")
    if not text.strip():
        raise ValueError("manifest is empty")
    version_id = db.new_id("ver")
    now = time.time()
    with db.session_scope(path=db_path, config=config) as session:
        session.add(ApplyVersion(
            id=version_id, path=str(path or ""), actor=str(actor or "cli"),
            manifest=text, context=str(context or ""), detail=str(detail or ""),
            created_at=now))
    audit.log("version.record", version_id, str(path or ""),
              actor=actor or "cli", path=db_path, config=config)
    return get_version(version_id, path=db_path, config=config)


def record_file(path, actor="", context="", detail="", config=None, db_path=None):
    """Read a manifest file and record it as an applied version."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise ValueError(f"cannot read manifest: {exc}")
    return record_manifest(path, text, actor=actor, context=context,
                           detail=detail, config=config, db_path=db_path)


def get_version(version_id, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        return _row(session.get(ApplyVersion, str(version_id)))


def list_versions(manifest_path=None, limit=50, path=None, config=None):
    limit = max(1, int(limit or 50))
    with db.session_scope(path=path, config=config) as session:
        query = select(ApplyVersion)
        if manifest_path:
            query = query.where(ApplyVersion.path == str(manifest_path))
        query = query.order_by(ApplyVersion.created_at.desc()).limit(limit)
        rows = session.scalars(query).all()
        return [_row(r) for r in rows]


def diff_versions(old_id, new_id, path=None, config=None):
    """Return a unified diff and header text between two applied versions."""
    old = get_version(old_id, path=path, config=config)
    if old is None:
        raise ValueError(f"version not found: {old_id}")
    new = get_version(new_id, path=path, config=config)
    if new is None:
        raise ValueError(f"version not found: {new_id}")
    old_lines = old["manifest"].splitlines(keepends=True)
    new_lines = new["manifest"].splitlines(keepends=True)
    old_ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(old["created_at"]))
    new_ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(new["created_at"]))
    old_label = f"{old['id']} {old['actor'] or 'unknown'} {old_ts} {old['path']}"
    new_label = f"{new['id']} {new['actor'] or 'unknown'} {new_ts} {new['path']}"
    body = "".join(difflib.unified_diff(
        old_lines, new_lines, fromfile=old_label, tofile=new_label))
    changed = [line for line in body.splitlines()
               if line.startswith("+") or line.startswith("-")]
    header = [
        f"old: {old_label}",
        f"new: {new_label}",
        f"changed lines: {sum(1 for l in changed if not l.startswith(('+++', '---')))}",
    ]
    if not body:
        header.append("no changes between these versions")
    return {
        "old": old,
        "new": new,
        "diff": body,
        "changed_lines": sum(1 for l in changed if not l.startswith(("+++", "---"))),
        "text": "\n".join(header) + ("\n" + body if body else ""),
    }

"""Audit log stored in the configured SQLite or PostgreSQL database."""
from __future__ import annotations

import time

from sqlalchemy import delete, select

from . import db
from .models import AuditLog


def log(action, target="", detail="", actor="", path=None, config=None):
    entry = {
        "id": db.new_id("audit"),
        "ts": time.time(),
        "actor": str(actor or "").strip() or "cli",
        "action": str(action or "").strip(),
        "target": str(target or ""),
        "detail": str(detail or ""),
    }
    with db.session_scope(path=path, config=config) as session:
        session.add(AuditLog(
            id=entry["id"], ts=entry["ts"], actor=entry["actor"],
            action=entry["action"], target=entry["target"],
            detail=entry["detail"]))
    return entry


def list_entries(limit=100, actor=None, action=None, since=None,
                 path=None, config=None):
    limit = max(1, int(limit or 100))
    with db.session_scope(path=path, config=config) as session:
        query = select(AuditLog)
        if actor:
            query = query.where(AuditLog.actor == str(actor))
        if action:
            query = query.where(AuditLog.action == str(action))
        if since is not None:
            query = query.where(AuditLog.ts >= float(since))
        query = query.order_by(AuditLog.ts.desc()).limit(limit)
        rows = session.scalars(query).all()
        return [{"id": r.id, "ts": r.ts, "actor": r.actor,
                 "action": r.action, "target": r.target,
                 "detail": r.detail} for r in rows]


def clear(path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        session.execute(delete(AuditLog))
    return True

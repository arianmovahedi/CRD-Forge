"""Audit log stored in the configured SQLite or PostgreSQL database."""
from __future__ import annotations

import time

from . import auth, db


def log(action, target="", detail="", actor="", path=None, config=None):
    entry = {
        "id": db.new_id("audit"),
        "ts": time.time(),
        "actor": str(actor or "").strip() or "cli",
        "action": str(action or "").strip(),
        "target": str(target or ""),
        "detail": str(detail or ""),
    }
    with auth._connect(path, config) as conn:
        conn.execute(
            "INSERT INTO audit_log(id, ts, actor, action, target, detail) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (entry["id"], entry["ts"], entry["actor"], entry["action"],
             entry["target"], entry["detail"]))
        conn.commit()
    return entry


def list_entries(limit=100, actor=None, action=None, since=None,
                 path=None, config=None):
    limit = max(1, int(limit or 100))
    sql = "SELECT * FROM audit_log"
    where = []
    params = []
    if actor:
        where.append("actor = ?")
        params.append(str(actor))
    if action:
        where.append("action = ?")
        params.append(str(action))
    if since is not None:
        where.append("ts >= ?")
        params.append(float(since))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY ts DESC LIMIT ?"
    params.append(limit)
    with auth._connect(path, config) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [{"id": r["id"], "ts": r["ts"], "actor": r["actor"],
             "action": r["action"], "target": r["target"],
             "detail": r["detail"]} for r in rows]


def clear(path=None, config=None):
    with auth._connect(path, config) as conn:
        conn.execute("DELETE FROM audit_log")
        conn.commit()
    return True

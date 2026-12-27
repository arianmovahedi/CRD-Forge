"""Comments and notes attached to saved manifests."""
from __future__ import annotations

import os
import time

from . import audit, auth, db


def _norm(path):
    return os.path.abspath(os.path.expanduser(str(path or "")))


def _row(row):
    if row is None:
        return None
    return {"id": row["id"], "path": row["path"], "author": row["author"],
            "note": row["note"], "created_at": row["created_at"],
            "updated_at": row["updated_at"]}


def add_note(path, note, author="", db_path=None, config=None):
    target = _norm(path)
    text = str(note or "").strip()
    if not target:
        raise ValueError("manifest path is empty")
    if not text:
        raise ValueError("note is empty")
    now = time.time()
    note_id = db.new_id("note")
    with auth._connect(db_path, config) as conn:
        conn.execute(
            "INSERT INTO manifest_notes(id, path, author, note, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (note_id, target, str(author or "cli"), text, now, now))
        conn.commit()
    audit.log("note.add", target, text, actor=author or "cli", config=config)
    return get_note(note_id, path=db_path, config=config)


def get_note(note_id, path=None, config=None):
    with auth._connect(path, config) as conn:
        row = conn.execute("SELECT * FROM manifest_notes WHERE id = ?",
                           (str(note_id),)).fetchone()
    return _row(row)


def list_notes(path=None, author=None, db_path=None, config=None):
    sql = "SELECT * FROM manifest_notes"
    where = []
    params = []
    if path:
        where.append("path = ?")
        params.append(_norm(path))
    if author:
        where.append("author = ?")
        params.append(str(author))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at"
    with auth._connect(db_path, config) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [_row(r) for r in rows]


def update_note(note_id, note, actor="", path=None, config=None):
    text = str(note or "").strip()
    if not text:
        raise ValueError("note is empty")
    with auth._connect(path, config) as conn:
        cur = conn.execute("UPDATE manifest_notes SET note = ?, updated_at = ? WHERE id = ?",
                           (text, time.time(), str(note_id)))
        conn.commit()
    if cur.rowcount == 0:
        raise ValueError(f"note not found: {note_id}")
    audit.log("note.update", str(note_id), text, actor=actor, config=config)
    return get_note(note_id, path=path, config=config)


def delete_note(note_id, actor="", path=None, config=None):
    with auth._connect(path, config) as conn:
        cur = conn.execute("DELETE FROM manifest_notes WHERE id = ?", (str(note_id),))
        conn.commit()
    if cur.rowcount:
        audit.log("note.delete", str(note_id), "", actor=actor, config=config)
    return cur.rowcount > 0

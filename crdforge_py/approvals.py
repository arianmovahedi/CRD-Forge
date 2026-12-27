"""Approval workflow for manifest changes."""
from __future__ import annotations

import os
import time

from . import audit, auth, db

STATUSES = ("pending", "approved", "rejected", "cancelled")


def _row(row):
    if row is None:
        return None
    return {
        "id": row["id"], "path": row["path"], "manifest": row["manifest"],
        "message": row["message"], "group": row["group_name"],
        "requester": row["requester"], "status": row["status"],
        "reviewer": row["reviewer"], "review_note": row["review_note"],
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def submit(path="", manifest="", message="", requester="", group="",
           actor="", config=None, db_path=None):
    file_path = str(path or "")
    text = str(manifest or "")
    if not text and file_path:
        with open(file_path, encoding="utf-8") as fh:
            text = fh.read()
    if not text.strip():
        raise ValueError("manifest is empty")
    req_id = db.new_id("req")
    now = time.time()
    with auth._connect(db_path, config) as conn:
        conn.execute(
            "INSERT INTO change_requests(id, path, manifest, message, group_name, "
            "requester, status, reviewer, review_note, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (req_id, file_path, text, str(message or ""), str(group or "").strip().lower().replace(" ", "_"),
             str(requester or actor or ""), "pending", "", "", now, now))
        conn.commit()
    audit.log("approval.submit", req_id, f"{file_path} {message}".strip(),
              actor=actor or requester, config=config)
    return get_request(req_id, path=db_path, config=config)


def get_request(req_id, path=None, config=None):
    with auth._connect(path, config) as conn:
        row = conn.execute("SELECT * FROM change_requests WHERE id = ?",
                           (str(req_id),)).fetchone()
    return _row(row)


def list_requests(status=None, requester=None, group=None, path=None, config=None):
    sql = "SELECT * FROM change_requests"
    where = []
    params = []
    if status:
        where.append("status = ?")
        params.append(str(status))
    if requester:
        where.append("requester = ?")
        params.append(str(requester))
    if group:
        where.append("group_name = ?")
        params.append(str(group).strip().lower().replace(" ", "_"))
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC"
    with auth._connect(path, config) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [_row(r) for r in rows]


def decide(req_id, approved=True, reviewer="", note="", path=None,
           config=None, actor=""):
    status = "approved" if approved else "rejected"
    now = time.time()
    who = str(reviewer or actor or "")
    with auth._connect(path, config) as conn:
        req = conn.execute("SELECT * FROM change_requests WHERE id = ?",
                           (str(req_id),)).fetchone()
        if req is None:
            raise ValueError(f"approval request not found: {req_id}")
        if req["status"] != "pending":
            raise ValueError(f"request is already {req['status']}")
        existing = str(req["review_note"] or "")
        entry = f"{who}: {note}" if str(note or "").strip() else ""
        combined = existing
        if entry:
            combined = (existing + "\n" if existing else "") + entry
        conn.execute(
            "UPDATE change_requests SET status = ?, reviewer = ?, review_note = ?, "
            "updated_at = ? WHERE id = ?",
            (status, who, combined, now, str(req_id)))
        conn.commit()
    audit.log(f"approval.{status}", req_id, str(note or ""),
              actor=who, config=config)
    return get_request(req_id, path=path, config=config)


def cancel(req_id, actor="", path=None, config=None):
    with auth._connect(path, config) as conn:
        row = conn.execute("SELECT status FROM change_requests WHERE id = ?",
                           (str(req_id),)).fetchone()
        if row is None:
            raise ValueError(f"approval request not found: {req_id}")
        conn.execute(
            "UPDATE change_requests SET status = 'cancelled', updated_at = ? WHERE id = ?",
            (time.time(), str(req_id)))
        conn.commit()
    audit.log("approval.cancel", req_id, "", actor=actor, config=config)
    return get_request(req_id, path=path, config=config)


def add_note(req_id, note, actor="", path=None, config=None):
    now = time.time()
    with auth._connect(path, config) as conn:
        row = conn.execute("SELECT review_note FROM change_requests WHERE id = ?",
                           (str(req_id),)).fetchone()
        if row is None:
            raise ValueError(f"approval request not found: {req_id}")
        old = str(row["review_note"] or "")
        new = (old + "\n" if old else "") + f"{actor or 'cli'}: {note}"
        conn.execute("UPDATE change_requests SET review_note = ?, updated_at = ? "
                     "WHERE id = ?", (new, now, str(req_id)))
        conn.commit()
    audit.log("approval.note", req_id, str(note), actor=actor, config=config)
    return get_request(req_id, path=path, config=config)


def has_approval(path_or_manifest="", config=None):
    """Return True if a matching request is approved."""
    text = str(path_or_manifest or "")
    if os.path.isfile(text):
        with open(text, encoding="utf-8") as fh:
            text = fh.read()
    with auth._connect(config=config) as conn:
        rows = conn.execute(
            "SELECT * FROM change_requests WHERE status = 'approved' ORDER BY updated_at DESC"
        ).fetchall()
    return any(r["manifest"] == text for r in rows)

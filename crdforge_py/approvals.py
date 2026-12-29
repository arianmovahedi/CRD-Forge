"""Approval workflow for manifest changes."""
from __future__ import annotations

import os
import time

from sqlalchemy import select

from . import audit, db
from . import config as config_mod
from .models import ChangeRequest

STATUSES = ("pending", "approved", "rejected", "cancelled")


def separation_of_duties(config=None):
    """Return True when the requester cannot approve their own request."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    return bool(cfg.get("separation_of_duties", True))


def _row(req):
    if req is None:
        return None
    return {
        "id": req.id, "path": req.path, "manifest": req.manifest,
        "message": req.message, "group": req.group_name,
        "requester": req.requester, "status": req.status,
        "reviewer": req.reviewer, "review_note": req.review_note,
        "created_at": req.created_at, "updated_at": req.updated_at,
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
    with db.session_scope(path=db_path, config=config) as session:
        session.add(ChangeRequest(
            id=req_id, path=file_path, manifest=text,
            message=str(message or ""),
            group_name=_group_key(group),
            requester=str(requester or actor or ""), status="pending",
            reviewer="", review_note="", created_at=now, updated_at=now))
    audit.log("approval.submit", req_id, f"{file_path} {message}".strip(),
              actor=actor or requester, config=config)
    return get_request(req_id, path=db_path, config=config)


def _group_key(value):
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def get_request(req_id, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        return _row(session.get(ChangeRequest, str(req_id)))


def list_requests(status=None, requester=None, group=None, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        query = select(ChangeRequest)
        if status:
            query = query.where(ChangeRequest.status == str(status))
        if requester:
            query = query.where(ChangeRequest.requester == str(requester))
        if group:
            query = query.where(ChangeRequest.group_name == _group_key(group))
        query = query.order_by(ChangeRequest.created_at.desc())
        rows = session.scalars(query).all()
        return [_row(r) for r in rows]


def decide(req_id, approved=True, reviewer="", note="", path=None,
           config=None, actor=""):
    status = "approved" if approved else "rejected"
    now = time.time()
    who = str(reviewer or actor or "")
    with db.session_scope(path=path, config=config) as session:
        req = session.get(ChangeRequest, str(req_id))
        if req is None:
            raise ValueError(f"approval request not found: {req_id}")
        if req.status != "pending":
            raise ValueError(f"request is already {req.status}")
        requester = str(req.requester or "").strip()
        if (separation_of_duties(config) and who and requester
                and who.strip().lower() == requester.lower()):
            raise ValueError("separation of duties: the requester cannot approve or reject their own request")
        existing = str(req.review_note or "")
        entry = f"{who}: {note}" if str(note or "").strip() else ""
        combined = existing
        if entry:
            combined = (existing + "\n" if existing else "") + entry
        req.status = status
        req.reviewer = who
        req.review_note = combined
        req.updated_at = now
    audit.log(f"approval.{status}", req_id, str(note or ""),
              actor=who, config=config)
    return get_request(req_id, path=path, config=config)


def cancel(req_id, actor="", path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        req = session.get(ChangeRequest, str(req_id))
        if req is None:
            raise ValueError(f"approval request not found: {req_id}")
        req.status = "cancelled"
        req.updated_at = time.time()
    audit.log("approval.cancel", req_id, "", actor=actor, config=config)
    return get_request(req_id, path=path, config=config)


def add_note(req_id, note, actor="", path=None, config=None):
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        req = session.get(ChangeRequest, str(req_id))
        if req is None:
            raise ValueError(f"approval request not found: {req_id}")
        old = str(req.review_note or "")
        req.review_note = (old + "\n" if old else "") + f"{actor or 'cli'}: {note}"
        req.updated_at = now
    audit.log("approval.note", req_id, str(note), actor=actor, config=config)
    return get_request(req_id, path=path, config=config)


def has_approval(path_or_manifest="", config=None):
    """Return True if a matching request is approved."""
    text = str(path_or_manifest or "")
    if os.path.isfile(text):
        with open(text, encoding="utf-8") as fh:
            text = fh.read()
    with db.session_scope(config=config) as session:
        rows = session.scalars(
            select(ChangeRequest)
            .where(ChangeRequest.status == "approved")
            .order_by(ChangeRequest.updated_at.desc())).all()
        return any(r.manifest == text for r in rows)

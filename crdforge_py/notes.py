"""Comments and notes attached to saved manifests."""
from __future__ import annotations

import os
import time

from sqlalchemy import select

from . import audit, db
from .models import ManifestNote


def _norm(path):
    return os.path.abspath(os.path.expanduser(str(path or "")))


def _row(note):
    if note is None:
        return None
    return {"id": note.id, "path": note.path, "author": note.author,
            "note": note.note, "created_at": note.created_at,
            "updated_at": note.updated_at}


def add_note(path, note, author="", db_path=None, config=None):
    target = _norm(path)
    text = str(note or "").strip()
    if not target:
        raise ValueError("manifest path is empty")
    if not text:
        raise ValueError("note is empty")
    now = time.time()
    note_id = db.new_id("note")
    with db.session_scope(path=db_path, config=config) as session:
        session.add(ManifestNote(
            id=note_id, path=target, author=str(author or "cli"), note=text,
            created_at=now, updated_at=now))
    audit.log("note.add", target, text, actor=author or "cli",
              path=db_path, config=config)
    return get_note(note_id, path=db_path, config=config)


def get_note(note_id, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        return _row(session.get(ManifestNote, str(note_id)))


def list_notes(path=None, author=None, db_path=None, config=None):
    with db.session_scope(path=db_path, config=config) as session:
        query = select(ManifestNote)
        if path:
            query = query.where(ManifestNote.path == _norm(path))
        if author:
            query = query.where(ManifestNote.author == str(author))
        query = query.order_by(ManifestNote.created_at)
        rows = session.scalars(query).all()
        return [_row(r) for r in rows]


def update_note(note_id, note, actor="", path=None, config=None):
    text = str(note or "").strip()
    if not text:
        raise ValueError("note is empty")
    with db.session_scope(path=path, config=config) as session:
        row = session.get(ManifestNote, str(note_id))
        if row is None:
            raise ValueError(f"note not found: {note_id}")
        row.note = text
        row.updated_at = time.time()
    audit.log("note.update", str(note_id), text, actor=actor, config=config)
    return get_note(note_id, path=path, config=config)


def delete_note(note_id, actor="", path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        row = session.get(ManifestNote, str(note_id))
        if row is None:
            return False
        session.delete(row)
    audit.log("note.delete", str(note_id), "", actor=actor, config=config)
    return True

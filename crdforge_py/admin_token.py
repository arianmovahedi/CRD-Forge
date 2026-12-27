"""Root token for the monitoring admin panel (like a Vault root token)."""
from __future__ import annotations

import hashlib
import os
import secrets
import time

from sqlalchemy import delete, select

from . import auth, config as config_mod, db
from .models import AdminSession, Setting


def _hash(token):
    return hashlib.sha512(str(token).encode("utf-8")).hexdigest()


def token_file(config=None):
    env = os.environ.get("CRDFORGE_ADMIN_TOKEN_FILE")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    configured = str(cfg.get("admin_token_file") or "").strip()
    if configured:
        return os.path.abspath(os.path.expanduser(configured))
    base = os.path.dirname(os.path.abspath(auth.db_path(None, cfg)))
    return os.path.join(base, ".admin_token")


def _read_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _write_file(path, token):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(token + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _stored_hash(config=None):
    with db.session_scope(config=config) as session:
        row = session.get(Setting, "admin_root_key_hash")
        return str(row.value or "") if row is not None else ""


def _save_hash(token, config=None):
    with db.session_scope(config=config) as session:
        row = session.get(Setting, "admin_root_key_hash")
        now = time.time()
        if row is None:
            session.add(Setting(key="admin_root_key_hash", value=_hash(token),
                                updated_at=now))
        else:
            row.value = _hash(token)
            row.updated_at = now


def ensure_token(config=None, regenerate=False):
    """Create or read the admin root token and sync its SHA-512 hash."""
    env_token = os.environ.get("CRDFORGE_ADMIN_TOKEN")
    if env_token and not regenerate:
        _save_hash(env_token, config)
        return env_token.strip()
    path = token_file(config)
    token = "" if regenerate else _read_file(path)
    stored = _stored_hash(config)
    if not token:
        token = "crdforge-root-" + secrets.token_urlsafe(24)
        _write_file(path, token)
        _save_hash(token, config)
    elif not stored or stored != _hash(token):
        _save_hash(token, config)
    return token


def show_token(config=None):
    return ensure_token(config)


def rotate_token(new_token=None, config=None):
    token = str(new_token or "").strip()
    if not token:
        token = "crdforge-root-" + secrets.token_urlsafe(24)
    _write_file(token_file(config), token)
    _save_hash(token, config)
    with db.session_scope(config=config) as session:
        session.execute(delete(AdminSession))
    return token


def verify_token(token, config=None):
    if not token:
        return False
    expected = ensure_token(config)
    if secrets.compare_digest(str(token), expected):
        return True
    stored = _stored_hash(config)
    return bool(stored) and secrets.compare_digest(_hash(token), stored)


def create_session(ttl=86400, config=None):
    token = secrets.token_urlsafe(32)
    now = time.time()
    with db.session_scope(config=config) as session:
        session.add(AdminSession(token=token, created_at=now,
                                 expires_at=now + float(ttl)))
    return token


def session_valid(token, config=None):
    if not token:
        return False
    with db.session_scope(config=config) as session:
        query = (
            select(AdminSession)
            .where(AdminSession.token == str(token))
            .where(AdminSession.expires_at > time.time())
        )
        return session.scalars(query).first() is not None


def delete_session(token, config=None):
    if not token:
        return False
    with db.session_scope(config=config) as session:
        result = session.execute(
            delete(AdminSession).where(AdminSession.token == str(token)))
        return (result.rowcount or 0) > 0

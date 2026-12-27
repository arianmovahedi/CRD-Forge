"""Root token for the monitoring admin panel (like a Vault root token)."""
from __future__ import annotations

import hashlib
import os
import secrets
import time

from . import auth, config as config_mod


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
    with auth._connect(config=config) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?",
                           ("admin_root_key_hash",)).fetchone()
    return str(row["value"] or "") if row else ""


def _save_hash(token, config=None):
    with auth._connect(config=config) as conn:
        conn.execute(
            "INSERT INTO settings(key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            ("admin_root_key_hash", _hash(token), time.time()))
        conn.commit()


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
    with auth._connect(config=config) as conn:
        conn.execute("DELETE FROM admin_sessions")
        conn.commit()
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
    with auth._connect(config=config) as conn:
        conn.execute(
            "INSERT INTO admin_sessions(token, created_at, expires_at) VALUES (?, ?, ?)",
            (token, now, now + float(ttl)))
        conn.commit()
    return token


def session_valid(token, config=None):
    if not token:
        return False
    with auth._connect(config=config) as conn:
        row = conn.execute(
            "SELECT token FROM admin_sessions WHERE token = ? AND expires_at > ?",
            (str(token), time.time())).fetchone()
    return row is not None


def delete_session(token, config=None):
    if not token:
        return False
    with auth._connect(config=config) as conn:
        cur = conn.execute("DELETE FROM admin_sessions WHERE token = ?", (str(token),))
        conn.commit()
    return cur.rowcount > 0

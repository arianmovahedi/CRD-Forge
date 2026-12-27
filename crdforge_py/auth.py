"""Login users, roles, sessions, workspaces, and per-user configs.

Passwords are stored as SHA-512 hex digests. The CLI does not require login;
the web pages use this module when ``auth_required`` is true.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import time

from . import config as config_mod
from . import db
from . import roles

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    home TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS user_configs (
    username TEXT PRIMARY KEY,
    config_toml TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS groups (
    name TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT '',
    sections TEXT NOT NULL DEFAULT '',
    tools TEXT NOT NULL DEFAULT '',
    workspace TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS group_members (
    group_name TEXT NOT NULL,
    username TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (group_name, username)
);
CREATE TABLE IF NOT EXISTS templates (
    name TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    group_name TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS change_requests (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL DEFAULT '',
    manifest TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT '',
    requester TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    reviewer TEXT NOT NULL DEFAULT '',
    review_note TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id TEXT PRIMARY KEY,
    ts REAL NOT NULL,
    actor TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL DEFAULT '',
    target TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS manifest_notes (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS admin_sessions (
    token TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS role_presets (
    name TEXT PRIMARY KEY,
    label TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    sections TEXT NOT NULL DEFAULT '',
    tools TEXT NOT NULL DEFAULT '',
    groups TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
"""


def hash_password(password: str) -> str:
    """Return the SHA-512 hex digest of a password."""
    return hashlib.sha512(str(password).encode("utf-8")).hexdigest()


def db_path(path=None, config=None) -> str:
    if path:
        return os.path.abspath(os.path.expanduser(str(path)))
    return db.sqlite_path(config)


def _connect(path=None, config=None):
    target = db_path(path, config)
    conn = db.connect(config=config, path=target)
    conn.executescript(SCHEMA)
    if getattr(conn, "backend", "sqlite") == "sqlite":
        cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "home" not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN home TEXT NOT NULL DEFAULT ''")
            conn.commit()
    return conn


def users_home_base(path=None, config=None) -> str:
    if path:
        return os.path.abspath(os.path.expanduser(str(path)))
    env = os.environ.get("CRDFORGE_USERS_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    configured = str(cfg.get("users_home") or "").strip()
    if configured:
        return os.path.abspath(os.path.expanduser(configured))
    return os.path.join(os.path.dirname(os.path.abspath(config_mod.config_path())),
                        "users")


def ensure_user_home(username, path=None, config=None) -> str:
    """Create and return the private home folder for one user."""
    username = str(username or "").strip()
    if not username or "/" in username or "\\" in username or username in (".", ".."):
        raise ValueError("invalid username")
    target = db_path(path, config)
    with _connect(target) as conn:
        row = conn.execute("SELECT home FROM users WHERE username = ?",
                           (username,)).fetchone()
    existing = str(row["home"] or "").strip() if row else ""
    home = (os.path.abspath(os.path.expanduser(existing)) if existing else
            os.path.join(users_home_base(None, config), username))
    os.makedirs(home, exist_ok=True)
    try:
        os.chmod(home, 0o700)
    except OSError:
        pass
    if row is not None and existing != home:
        with _connect(target) as conn:
            conn.execute("UPDATE users SET home = ?, updated_at = ? WHERE username = ?",
                         (home, time.time(), username))
            conn.commit()
    return home


def init_db(path=None, config=None) -> str:
    """Create the tables and return the database path."""
    target = db_path(path, config)
    with _connect(target):
        pass
    return target


def normalize_role(role) -> str:
    text = str(role or "").strip().lower().replace("-", "_").replace(" ", "_")
    if text in roles.ROLES:
        return text
    for key, info in roles.ROLES.items():
        label = info["label"].lower().replace(" ", "_")
        if text == label:
            return key
    try:
        from . import presets
        custom = presets.get_preset(text)
        if custom is not None:
            presets.register_preset(custom)
            return text
    except Exception:
        pass
    raise ValueError("role must be one of: " + ", ".join(roles.ROLE_ORDER))


def _row_user(row, include_hash=False):
    if row is None:
        return None
    out = {
        "username": row["username"],
        "role": row["role"],
        "address": row["address"],
        "home": row["home"] if "home" in row.keys() else "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if include_hash:
        out["password_hash"] = row["password_hash"]
    return out


def _default_config_text():
    return config_mod.dump(dict(config_mod.DEFAULTS))


def add_user(username, password, role="developer", address="", path=None,
             config=None, update=False):
    """Add a login user and create an empty per-user config row."""
    username = str(username or "").strip()
    if not username:
        raise ValueError("username is empty")
    if not str(password or ""):
        raise ValueError("password is empty")
    role_key = normalize_role(role)
    now = time.time()
    target = db_path(path, config)
    with _connect(target) as conn:
        existing = conn.execute("SELECT username FROM users WHERE username = ?",
                                (username,)).fetchone()
        if existing and not update:
            raise ValueError(f"user already exists: {username}")
        digest = hash_password(password)
        old = conn.execute("SELECT home FROM users WHERE username = ?",
                           (username,)).fetchone() if existing else None
        old_home = str(old["home"] or "").strip() if old else ""
        home = (os.path.abspath(os.path.expanduser(old_home)) if old_home else
                os.path.join(users_home_base(None, config), username))
        os.makedirs(home, exist_ok=True)
        try:
            os.chmod(home, 0o700)
        except OSError:
            pass
        if existing:
            conn.execute(
                "UPDATE users SET password_hash = ?, role = ?, address = ?, home = ?, updated_at = ? "
                "WHERE username = ?",
                (digest, role_key, str(address or ""), home, now, username))
        else:
            conn.execute(
                "INSERT INTO users(username, password_hash, role, address, home, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (username, digest, role_key, str(address or ""), home, now, now))
        row = conn.execute("SELECT username FROM user_configs WHERE username = ?",
                           (username,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO user_configs(username, config_toml, updated_at) VALUES (?, ?, ?)",
                (username, _default_config_text(), now))
        conn.commit()
    row = get_user(username, path=target)
    try:
        from . import audit
        audit.log("user.update" if existing else "user.add", username,
                  f"role={role_key}", path=target, config=config)
    except Exception:
        pass
    return row


def get_user(username, path=None, config=None):
    target = db_path(path, config)
    with _connect(target) as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?",
                           (str(username or "").strip(),)).fetchone()
    return _row_user(row)


def list_users(path=None, config=None):
    target = db_path(path, config)
    with _connect(target) as conn:
        rows = conn.execute("SELECT * FROM users ORDER BY username").fetchall()
    return [_row_user(row) for row in rows]


def verify_password(username, password, path=None, config=None):
    target = db_path(path, config)
    with _connect(target) as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?",
                           (str(username or "").strip(),)).fetchone()
    if row is None:
        return False
    return secrets.compare_digest(row["password_hash"], hash_password(password))


def authenticate(username, password, path=None, config=None):
    """Return the user record when username and password are valid."""
    target = db_path(path, config)
    with _connect(target) as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?",
                           (str(username or "").strip(),)).fetchone()
    if row is None:
        return None
    if not secrets.compare_digest(row["password_hash"], hash_password(password)):
        return None
    return _row_user(row)


def remove_user(username, path=None, config=None):
    target = db_path(path, config)
    with _connect(target) as conn:
        cur = conn.execute("DELETE FROM users WHERE username = ?",
                           (str(username or "").strip(),))
        conn.execute("DELETE FROM user_configs WHERE username = ?",
                     (str(username or "").strip(),))
        conn.execute("DELETE FROM sessions WHERE username = ?",
                     (str(username or "").strip(),))
        conn.execute("DELETE FROM group_members WHERE username = ?",
                     (str(username or "").strip(),))
        conn.commit()
    ok = cur.rowcount > 0
    if ok:
        try:
            from . import audit
            audit.log("user.delete", str(username or "").strip(), "", path=target, config=config)
        except Exception:
            pass
    return ok


delete_user = remove_user


def set_password(username, password, path=None, config=None):
    username = str(username or "").strip()
    if not password:
        raise ValueError("password is empty")
    target = db_path(path, config)
    with _connect(target) as conn:
        cur = conn.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE username = ?",
                           (hash_password(password), time.time(), username))
        conn.commit()
    ok = cur.rowcount > 0
    if ok:
        try:
            from . import audit
            audit.log("user.password", username, "", path=target, config=config)
        except Exception:
            pass
    return ok


def set_role(username, role, path=None, config=None):
    role_key = normalize_role(role)
    target = db_path(path, config)
    with _connect(target) as conn:
        cur = conn.execute("UPDATE users SET role = ?, updated_at = ? WHERE username = ?",
                           (role_key, time.time(), str(username or "").strip()))
        conn.commit()
    ok = cur.rowcount > 0
    if ok:
        try:
            from . import audit
            audit.log("user.role", str(username or "").strip(), role_key, path=target, config=config)
        except Exception:
            pass
    return ok


def set_address(username, address, path=None, config=None):
    target = db_path(path, config)
    with _connect(target) as conn:
        cur = conn.execute("UPDATE users SET address = ?, updated_at = ? WHERE username = ?",
                           (str(address or ""), time.time(), str(username or "").strip()))
        conn.commit()
    ok = cur.rowcount > 0
    if ok:
        try:
            from . import audit
            audit.log("user.address", str(username or "").strip(), str(address or ""),
                      path=target, config=config)
        except Exception:
            pass
    return ok


def user_config_text(username, path=None, config=None):
    username = str(username or "").strip()
    target = db_path(path, config)
    with _connect(target) as conn:
        row = conn.execute("SELECT config_toml FROM user_configs WHERE username = ?",
                           (username,)).fetchone()
        if row is None:
            user = conn.execute("SELECT username FROM users WHERE username = ?",
                                (username,)).fetchone()
            if user is None:
                return None
            text = _default_config_text()
            conn.execute(
                "INSERT INTO user_configs(username, config_toml, updated_at) VALUES (?, ?, ?)",
                (username, text, time.time()))
            conn.commit()
            return text
    return row["config_toml"]


def load_user_config(username, path=None, config=None):
    """Load and validate one user's persisted config from SQLite."""
    text = user_config_text(username, path=path, config=config)
    if text is None:
        return None
    return config_mod.parse_text(text)


def save_user_config(username, text_or_dict, path=None, config=None):
    """Validate and save one user's config text or mapping."""
    username = str(username or "").strip()
    if not username:
        raise ValueError("username is empty")
    if isinstance(text_or_dict, dict):
        cfg = config_mod.clean_dict(text_or_dict)
        text = config_mod.dump(cfg)
    else:
        cfg = config_mod.parse_text(str(text_or_dict or ""))
        text = config_mod.dump(cfg)
    target = db_path(path, config)
    with _connect(target) as conn:
        user = conn.execute("SELECT username FROM users WHERE username = ?",
                            (username,)).fetchone()
        if user is None:
            raise ValueError(f"user not found: {username}")
        conn.execute(
            "INSERT INTO user_configs(username, config_toml, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(username) DO UPDATE SET config_toml = excluded.config_toml, "
            "updated_at = excluded.updated_at",
            (username, text, time.time()))
        conn.commit()
    try:
        from . import audit
        audit.log("user.config", username, "", path=target, config=config)
    except Exception:
        pass
    return cfg


def create_session(username, ttl=86400, path=None, config=None):
    username = str(username or "").strip()
    if get_user(username, path=path, config=config) is None:
        raise ValueError(f"user not found: {username}")
    token = secrets.token_urlsafe(32)
    now = time.time()
    target = db_path(path, config)
    with _connect(target) as conn:
        conn.execute(
            "INSERT INTO sessions(token, username, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token, username, now, now + float(ttl)))
        conn.commit()
    return token


def session_user(token, path=None, config=None):
    if not token:
        return None
    target = db_path(path, config)
    now = time.time()
    with _connect(target) as conn:
        row = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.username = s.username "
            "WHERE s.token = ? AND s.expires_at > ?", (str(token), now)).fetchone()
        if row is None:
            return None
        return _row_user(row)


def delete_session(token, path=None, config=None):
    if not token:
        return False
    target = db_path(path, config)
    with _connect(target) as conn:
        cur = conn.execute("DELETE FROM sessions WHERE token = ?", (str(token),))
        conn.commit()
    return cur.rowcount > 0

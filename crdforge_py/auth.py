"""Login users, roles, sessions, workspaces, and per-user configs.

Passwords are stored as SHA-512 hex digests. The CLI does not require login;
the web pages use this module when ``auth_required`` is true.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import time

from sqlalchemy import delete, select

from . import config as config_mod
from . import db
from . import roles
from .models import (ApiToken, GroupMember, LoginSession, MfaRecoveryCode,
                     ScopePermission, User, UserConfig, UserMfa)


def hash_password(password: str) -> str:
    """Return the SHA-512 hex digest of a password."""
    return hashlib.sha512(str(password).encode("utf-8")).hexdigest()


def db_path(path=None, config=None) -> str:
    if path:
        return os.path.abspath(os.path.expanduser(str(path)))
    return db.sqlite_path(config)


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
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, username)
        existing = str(user.home or "").strip() if user is not None else ""
        home = (os.path.abspath(os.path.expanduser(existing)) if existing else
                os.path.join(users_home_base(None, config), username))
        os.makedirs(home, exist_ok=True)
        try:
            os.chmod(home, 0o700)
        except OSError:
            pass
        if user is not None and existing != home:
            user.home = home
            user.updated_at = time.time()
    return home


def init_db(path=None, config=None) -> str:
    """Create the tables and return the database path."""
    target = db_path(path, config)
    with db.session_scope(path=path, config=config):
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


def _row_user(user, include_hash=False):
    if user is None:
        return None
    out = {
        "username": user.username,
        "role": user.role,
        "address": user.address,
        "home": user.home or "",
        "disabled": bool(user.disabled),
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }
    if include_hash:
        out["password_hash"] = user.password_hash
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
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, username)
        existing = user is not None
        if existing and not update:
            raise ValueError(f"user already exists: {username}")
        digest = hash_password(password)
        old_home = str(user.home or "").strip() if existing else ""
        home = (os.path.abspath(os.path.expanduser(old_home)) if old_home else
                os.path.join(users_home_base(None, config), username))
        os.makedirs(home, exist_ok=True)
        try:
            os.chmod(home, 0o700)
        except OSError:
            pass
        if existing:
            user.password_hash = digest
            user.role = role_key
            user.address = str(address or "")
            user.home = home
            user.updated_at = now
        else:
            session.add(User(
                username=username, password_hash=digest, role=role_key,
                address=str(address or ""), home=home, disabled=0,
                created_at=now, updated_at=now))
        config_row = session.get(UserConfig, username)
        if config_row is None:
            session.add(UserConfig(
                username=username, config_toml=_default_config_text(),
                updated_at=now))
    row = get_user(username, path=path, config=config)
    try:
        from . import audit
        audit.log("user.update" if existing else "user.add", username,
                  f"role={role_key}", path=path, config=config)
    except Exception:
        pass
    return row


def get_user(username, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, str(username or "").strip())
        return _row_user(user)


def list_users(path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        users = session.scalars(select(User).order_by(User.username)).all()
        return [_row_user(user) for user in users]


def verify_password(username, password, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, str(username or "").strip())
        if user is None:
            return False
        return secrets.compare_digest(user.password_hash, hash_password(password))


def authenticate(username, password, path=None, config=None):
    """Return the user record when username and password are valid."""
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, str(username or "").strip())
        if user is None or user.disabled:
            return None
        if not secrets.compare_digest(user.password_hash, hash_password(password)):
            return None
        return _row_user(user)


def remove_user(username, path=None, config=None):
    name = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, name)
        if user is None:
            return False
        session.delete(user)
        session.execute(delete(UserConfig).where(UserConfig.username == name))
        session.execute(delete(LoginSession).where(LoginSession.username == name))
        session.execute(delete(GroupMember).where(GroupMember.username == name))
        session.execute(delete(ApiToken).where(ApiToken.username == name))
        session.execute(delete(UserMfa).where(UserMfa.username == name))
        session.execute(delete(MfaRecoveryCode).where(
            MfaRecoveryCode.username == name))
        session.execute(delete(ScopePermission).where(
            ScopePermission.subject_type == "user",
            ScopePermission.subject == name))
    try:
        from . import audit
        audit.log("user.delete", name, "", path=path, config=config)
    except Exception:
        pass
    return True


delete_user = remove_user


def set_password(username, password, path=None, config=None, actor="cli"):
    username = str(username or "").strip()
    if not password:
        raise ValueError("password is empty")
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, username)
        if user is None:
            return False
        user.password_hash = hash_password(password)
        user.updated_at = time.time()
    try:
        from . import audit
        audit.log("user.password", username, "", actor=actor, path=path, config=config)
    except Exception:
        pass
    return True


def set_role(username, role, path=None, config=None, actor="cli"):
    role_key = normalize_role(role)
    username = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, username)
        if user is None:
            return False
        user.role = role_key
        user.updated_at = time.time()
    try:
        from . import audit
        audit.log("user.role", username, role_key, actor=actor, path=path, config=config)
    except Exception:
        pass
    return True


def set_address(username, address, path=None, config=None, actor="cli"):
    username = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, username)
        if user is None:
            return False
        user.address = str(address or "")
        user.updated_at = time.time()
    try:
        from . import audit
        audit.log("user.address", username, str(address or ""),
                  actor=actor, path=path, config=config)
    except Exception:
        pass
    return True


def user_config_text(username, path=None, config=None):
    username = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(UserConfig, username)
        if row is not None:
            return row.config_toml
        user = session.get(User, username)
        if user is None:
            return None
        text = _default_config_text()
        session.add(UserConfig(username=username, config_toml=text,
                               updated_at=time.time()))
        return text


def load_user_config(username, path=None, config=None):
    """Load and validate one user's persisted config from the database."""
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
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, username)
        if user is None:
            raise ValueError(f"user not found: {username}")
        row = session.get(UserConfig, username)
        now = time.time()
        if row is None:
            session.add(UserConfig(username=username, config_toml=text,
                                   updated_at=now))
        else:
            row.config_toml = text
            row.updated_at = now
    try:
        from . import audit
        audit.log("user.config", username, "", path=path, config=config)
    except Exception:
        pass
    return cfg


def set_disabled(username, disabled=True, path=None, config=None, actor="cli"):
    """Disable or enable a user. A disabled user cannot log in."""
    username = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, username)
        if user is None:
            return False
        user.disabled = 1 if disabled else 0
        user.updated_at = time.time()
        if disabled:
            session.execute(delete(LoginSession).where(LoginSession.username == username))
    try:
        from . import audit
        audit.log("user.disable" if disabled else "user.enable", username, "",
                  actor=actor, path=path, config=config)
    except Exception:
        pass
    return True


def set_disabled_many(usernames, disabled=True, path=None, config=None, actor="cli"):
    """Disable or enable several users. Return one result row per user."""
    results = []
    for username in usernames or []:
        name = str(username or "").strip()
        if not name:
            continue
        ok = set_disabled(name, disabled=disabled, path=path, config=config, actor=actor)
        results.append({"username": name, "ok": ok, "error": "" if ok else "user not found"})
    return results


def reassign_workspace(username, new_home, path=None, config=None, actor="cli"):
    """Move a user's home folder to a new path and save it on the user."""
    import shutil
    username = str(username or "").strip()
    user = get_user(username, path=path, config=config)
    if user is None:
        raise ValueError(f"user not found: {username}")
    target_dir = os.path.abspath(os.path.expanduser(str(new_home or "").strip()))
    if not str(new_home or "").strip():
        raise ValueError("workspace path is empty")
    old = str(user.get("home") or "").strip()
    old_abs = os.path.abspath(os.path.expanduser(old)) if old else ""
    if old_abs and old_abs != target_dir and os.path.isdir(old_abs):
        os.makedirs(os.path.dirname(target_dir), exist_ok=True)
        if not os.path.exists(target_dir):
            shutil.move(old_abs, target_dir)
        else:
            os.makedirs(target_dir, exist_ok=True)
            for name in os.listdir(old_abs):
                src = os.path.join(old_abs, name)
                dst = os.path.join(target_dir, name)
                if not os.path.exists(dst):
                    shutil.move(src, dst)
            try:
                os.rmdir(old_abs)
            except OSError:
                pass
    os.makedirs(target_dir, exist_ok=True)
    try:
        os.chmod(target_dir, 0o700)
    except OSError:
        pass
    with db.session_scope(path=path, config=config) as session:
        row = session.get(User, username)
        row.home = target_dir
        row.updated_at = time.time()
    try:
        from . import audit
        audit.log("user.workspace", username, target_dir, actor=actor,
                  path=path, config=config)
    except Exception:
        pass
    return target_dir


def create_session(username, ttl=86400, path=None, config=None):
    username = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        user = session.get(User, username)
        if user is None:
            raise ValueError(f"user not found: {username}")
        if user.disabled:
            raise ValueError(f"user is disabled: {username}")
        token = secrets.token_urlsafe(32)
        now = time.time()
        session.add(LoginSession(token=token, username=username, created_at=now,
                                 expires_at=now + float(ttl)))
        return token


def session_user(token, path=None, config=None):
    if not token:
        return None
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        query = (
            select(User)
            .join(LoginSession, LoginSession.username == User.username)
            .where(LoginSession.token == str(token))
            .where(LoginSession.expires_at > now)
            .where(User.disabled == 0)
        )
        user = session.scalars(query).first()
        return _row_user(user)


def delete_session(token, path=None, config=None):
    if not token:
        return False
    with db.session_scope(path=path, config=config) as session:
        result = session.execute(delete(LoginSession).where(LoginSession.token == str(token)))
        return (result.rowcount or 0) > 0


def sync_groups(username, group_names, path=None, config=None, actor="sso"):
    """Add a user to existing local groups named in an SSO claim."""
    from . import workspaces
    added = []
    for raw in group_names or []:
        try:
            key = workspaces._key(raw, "group")
        except ValueError:
            continue
        if workspaces.get_group(key, path=path, config=config) is None:
            continue
        try:
            workspaces.add_member(key, username, path=path, config=config)
            added.append(key)
        except Exception:
            continue
    return added

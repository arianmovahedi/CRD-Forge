"""Long-lived API tokens for CI jobs: scoped, hashed, and with an expiry date."""
from __future__ import annotations

import hashlib
import secrets
import time

from sqlalchemy import select

from . import audit, auth, db
from .models import ApiToken, User

SCOPES = ("read", "write", "apply", "approve", "admin")
DEFAULT_SCOPES = ("read",)
DEFAULT_DAYS = 90
MAX_DAYS = 3650


def _hash(token):
    return hashlib.sha512(str(token).encode("utf-8")).hexdigest()


def _csv(value):
    if value is None:
        return []
    if isinstance(value, str):
        parts = value.replace("\n", ",").split(",")
    else:
        parts = list(value)
    return [str(p).strip().lower() for p in parts if str(p).strip()]


def normalize_scopes(scopes=None):
    """Validate and return a sorted list of scope names."""
    items = _csv(scopes) or list(DEFAULT_SCOPES)
    out = []
    for item in items:
        if item == "*":
            return list(SCOPES)
        if item not in SCOPES:
            raise ValueError("scopes must be one of: " + ", ".join(SCOPES))
        if item not in out:
            out.append(item)
    return out


def _row(token):
    if token is None:
        return None
    now = time.time()
    revoked = float(token.revoked_at or 0)
    expires = float(token.expires_at or 0)
    return {
        "id": token.id,
        "name": token.name,
        "username": token.username,
        "scopes": _csv(token.scopes),
        "created_at": token.created_at,
        "expires_at": expires,
        "last_used_at": token.last_used_at,
        "revoked_at": revoked,
        "revoked": revoked > 0,
        "expired": expires > 0 and expires <= now,
        "active": revoked <= 0 and (expires <= 0 or expires > now),
    }


def create_token(name, username, scopes=None, expires_days=DEFAULT_DAYS,
                 path=None, config=None, actor="cli"):
    """Create a token and return it once, with the raw token value."""
    label = str(name or "").strip()
    if not label:
        raise ValueError("token name is empty")
    user = str(username or "").strip()
    if auth.get_user(user, path=path, config=config) is None:
        raise ValueError(f"user not found: {user}")
    scope_list = normalize_scopes(scopes)
    try:
        days = int(expires_days)
    except (TypeError, ValueError):
        raise ValueError("expires_days must be a whole number")
    if days < 1 or days > MAX_DAYS:
        raise ValueError(f"expires_days must be between 1 and {MAX_DAYS}")
    raw = "crdforge-api-" + secrets.token_urlsafe(32)
    token_id = db.new_id("tok")
    now = time.time()
    expires = now + days * 86400.0
    with db.session_scope(path=path, config=config) as session:
        session.add(ApiToken(
            id=token_id, name=label, username=user, token_hash=_hash(raw),
            scopes=",".join(scope_list), created_at=now, expires_at=expires,
            last_used_at=0, revoked_at=0))
    audit.log("token.create", token_id, f"{label} user={user} scopes={','.join(scope_list)} days={days}",
              actor=actor or user, path=path, config=config)
    info = get_token(token_id, path=path, config=config)
    info["token"] = raw
    return info


def get_token(token_id, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        return _row(session.get(ApiToken, str(token_id)))


def list_tokens(username=None, include_revoked=False, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        query = select(ApiToken)
        if username:
            query = query.where(ApiToken.username == str(username))
        if not include_revoked:
            query = query.where(ApiToken.revoked_at == 0)
        query = query.order_by(ApiToken.created_at.desc())
        rows = session.scalars(query).all()
        return [_row(r) for r in rows]


def revoke_token(token_id, path=None, config=None, actor="cli"):
    with db.session_scope(path=path, config=config) as session:
        token = session.get(ApiToken, str(token_id))
        if token is None or (token.revoked_at or 0) > 0:
            return False
        token.revoked_at = time.time()
    audit.log("token.revoke", str(token_id), "", actor=actor, path=path, config=config)
    return True


def verify_token(raw, path=None, config=None, scope=None):
    """Return the token row when the raw token is valid and has the scope."""
    text = str(raw or "").strip()
    if not text.startswith("crdforge-api-"):
        return None
    digest = _hash(text)
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        token = session.scalars(
            select(ApiToken).where(ApiToken.token_hash == digest)).first()
        if token is None:
            return None
        info = _row(token)
        if not info["active"]:
            return None
        user = session.get(User, token.username)
        if user is None or user.disabled:
            return None
        token.last_used_at = now
    if scope and scope not in info["scopes"]:
        return None
    return info


def token_user(raw, path=None, config=None, scope=None):
    """Return the user record for a valid API token, or None."""
    info = verify_token(raw, path=path, config=config, scope=scope)
    if info is None:
        return None
    user = auth.get_user(info["username"], path=path, config=config)
    if user is None:
        return None
    user = dict(user)
    user["api_scopes"] = list(info["scopes"])
    user["api_token"] = info["id"]
    return user


def has_scope(user, scope):
    scopes = (user or {}).get("api_scopes")
    if scopes is None:
        return True
    return scope in scopes

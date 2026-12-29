"""TOTP multi-factor authentication for local accounts.

Uses RFC 6238 time-based codes with a standard 30-second step and SHA-1.
No external package is needed: the code uses only the standard library.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse

from sqlalchemy import delete, select

from . import audit, auth, config as config_mod, db
from .models import MfaRecoveryCode, UserMfa

STEP = 30
DIGITS = 6
_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


def generate_secret(length=20):
    """Return a random base32 secret for one TOTP account."""
    raw = secrets.token_bytes(length)
    return base64.b32encode(raw).decode("ascii").rstrip("=")


def _decode_secret(secret):
    text = str(secret or "").strip().replace(" ", "").upper()
    pad = "=" * (-len(text) % 8)
    try:
        return base64.b32decode(text + pad, casefold=True)
    except Exception:
        raise ValueError("invalid MFA secret")


def totp_code(secret, timestamp=None, step=STEP, digits=DIGITS):
    """Return the TOTP code for one secret at a given time."""
    key = _decode_secret(secret)
    counter = int((time.time() if timestamp is None else float(timestamp)) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % (10 ** digits)).zfill(digits)


def verify_totp(secret, code, timestamp=None, window=1):
    """Check a TOTP code with a small clock-skew window."""
    text = str(code or "").strip().replace(" ", "")
    if len(text) != DIGITS or not text.isdigit():
        return False
    base_time = time.time() if timestamp is None else float(timestamp)
    for shift in range(-abs(int(window)), abs(int(window)) + 1):
        try:
            expected = totp_code(secret, timestamp=base_time + shift * STEP)
        except ValueError:
            return False
        if hmac.compare_digest(expected, text):
            return True
    return False


def provisioning_uri(username, secret, issuer=None, config=None):
    """Return an otpauth:// URI for QR code apps."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    label_issuer = str(cfg.get("mfa_issuer") or issuer or "crdforge").strip()
    label = urllib.parse.quote(f"{label_issuer}:{username}")
    query = urllib.parse.urlencode({
        "secret": secret, "issuer": label_issuer,
        "algorithm": "SHA1", "digits": DIGITS, "period": STEP,
    })
    return f"otpauth://totp/{label}?{query}"


def _code_hash(code):
    clean = "".join(ch for ch in str(code or "").upper() if ch.isalnum())
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()


def _new_recovery_code():
    raw = secrets.token_hex(4).upper()
    return f"{raw[:4]}-{raw[4:]}"


def setup_mfa(username, path=None, config=None, actor="cli"):
    """Create or replace a pending MFA secret and recovery codes."""
    name = str(username or "").strip()
    if auth.get_user(name, path=path, config=config) is None:
        raise ValueError(f"user not found: {name}")
    secret = generate_secret()
    codes = [_new_recovery_code() for _ in range(8)]
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(UserMfa, name)
        if row is None:
            session.add(UserMfa(username=name, secret=secret, enabled=0,
                                created_at=now, updated_at=now))
        else:
            row.secret = secret
            row.enabled = 0
            row.updated_at = now
        session.execute(delete(MfaRecoveryCode).where(
            MfaRecoveryCode.username == name))
        for code in codes:
            session.add(MfaRecoveryCode(
                id=db.new_id("mfa"), username=name,
                code_hash=_code_hash(code), used_at=0, created_at=now))
    audit.log("mfa.setup", name, "pending confirmation",
              actor=actor, path=path, config=config)
    return {
        "username": name, "secret": secret,
        "uri": provisioning_uri(name, secret, config=config),
        "recovery_codes": codes, "enabled": False,
    }


def confirm_mfa(username, code, path=None, config=None, actor="cli"):
    """Verify one TOTP code and enable MFA for the user."""
    name = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(UserMfa, name)
        if row is None:
            raise ValueError("MFA is not set up for this user")
        secret = row.secret
    if not verify_totp(secret, code):
        raise ValueError("invalid MFA code")
    with db.session_scope(path=path, config=config) as session:
        row = session.get(UserMfa, name)
        row.enabled = 1
        row.updated_at = time.time()
    audit.log("mfa.enable", name, "", actor=actor, path=path, config=config)
    return True


def disable_mfa(username, path=None, config=None, actor="cli"):
    """Disable MFA and remove the secret and recovery codes."""
    name = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(UserMfa, name)
        if row is None:
            return False
        session.delete(row)
        session.execute(delete(MfaRecoveryCode).where(
            MfaRecoveryCode.username == name))
    audit.log("mfa.disable", name, "", actor=actor, path=path, config=config)
    return True


reset_mfa = disable_mfa


def is_enabled(username, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        row = session.get(UserMfa, str(username or "").strip())
        return bool(row is not None and row.enabled)


def status(username, path=None, config=None):
    name = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(UserMfa, name)
        codes = session.scalars(
            select(MfaRecoveryCode).where(
                MfaRecoveryCode.username == name,
                MfaRecoveryCode.used_at == 0)).all()
        return {
            "username": name,
            "configured": row is not None,
            "enabled": bool(row is not None and row.enabled),
            "recovery_codes_left": len(codes),
        }


def verify_mfa(username, code, path=None, config=None, actor="cli"):
    """Verify a login code. Accepts a TOTP code or one recovery code."""
    name = str(username or "").strip()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(UserMfa, name)
        if row is None or not row.enabled:
            return True
        secret = row.secret
        recovery = session.scalars(
            select(MfaRecoveryCode).where(
                MfaRecoveryCode.username == name,
                MfaRecoveryCode.used_at == 0)).all()
    if verify_totp(secret, code):
        return True
    digest = _code_hash(code)
    for item in recovery:
        if hmac.compare_digest(item.code_hash, digest):
            with db.session_scope(path=path, config=config) as session:
                used = session.get(MfaRecoveryCode, item.id)
                if used is None or used.used_at:
                    return False
                used.used_at = time.time()
            audit.log("mfa.recovery_used", name, "", actor=actor,
                      path=path, config=config)
            return True
    return False

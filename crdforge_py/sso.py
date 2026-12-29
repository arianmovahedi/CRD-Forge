"""OIDC and SAML single sign-on for the crdforge web pages.

OIDC uses the authorization-code flow and checks the ID token signature with
the provider JWKS (the ``cryptography`` package is required for that check).
SAML uses the HTTP-Redirect login and HTTP-POST response flow.  Set
``saml_cert_file`` and install ``signxml`` to check the XML signature.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib

from . import audit, auth, db
from . import config as config_mod
from .models import Setting

_STATE_TTL = 600
_SAML_NS = {
    "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
    "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
}


# ---- small HTTP helpers ----------------------------------------------------

def _http_request(url, data=None, headers=None, method=None, timeout=15):
    req = urllib.request.Request(url, data=data, headers=headers or {},
                                 method=method or ("POST" if data else "GET"))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.getcode(), resp.read()


def _http_json(url, data=None, headers=None, timeout=15):
    code, body = _http_request(url, data=data, headers=headers, timeout=timeout)
    try:
        return json.loads(body.decode("utf-8"))
    except Exception:
        raise ValueError(f"invalid JSON from {url} (status {code})")


def _http_post_form(url, fields, headers=None, timeout=15):
    body = urllib.parse.urlencode(fields).encode("utf-8")
    hdrs = {"Content-Type": "application/x-www-form-urlencoded"}
    hdrs.update(headers or {})
    return _http_json(url, data=body, headers=hdrs, timeout=timeout)


# ---- state / nonce store ---------------------------------------------------

def _save_state(provider, nonce=""):
    state = secrets.token_urlsafe(24)
    payload = json.dumps({"provider": provider, "nonce": nonce, "ts": time.time()})
    key = f"sso_state:{state}"
    with db.session_scope() as session:
        row = session.get(Setting, key)
        now = time.time()
        if row is None:
            session.add(Setting(key=key, value=payload, updated_at=now))
        else:
            row.value = payload
            row.updated_at = now
    return state, nonce


def consume_state(state, provider=None):
    """Validate and delete one login state. Return its dict or None."""
    key = str(state or "").strip()
    if not key:
        return None
    setting_key = f"sso_state:{key}"
    with db.session_scope() as session:
        row = session.get(Setting, setting_key)
        if row is None:
            return None
        value = row.value
        session.delete(row)
    try:
        data = json.loads(value)
    except Exception:
        return None
    if time.time() - float(data.get("ts") or 0) > _STATE_TTL:
        return None
    if provider and data.get("provider") != provider:
        return None
    return data


# ---- provider settings -----------------------------------------------------

def oidc_enabled(config=None):
    cfg = config or config_mod.load_safe()
    return bool(cfg.get("oidc_enabled") and str(cfg.get("oidc_issuer") or "").strip()
                and str(cfg.get("oidc_client_id") or "").strip())


def saml_enabled(config=None):
    cfg = config or config_mod.load_safe()
    return bool(cfg.get("saml_enabled") and str(cfg.get("saml_sso_url") or "").strip())


def sso_status(config=None):
    cfg = config or config_mod.load_safe()
    return {"oidc": oidc_enabled(cfg), "saml": saml_enabled(cfg)}


def redirect_uri(kind, config=None, base_url=""):
    cfg = config or config_mod.load_safe()
    if kind == "oidc":
        configured = str(cfg.get("oidc_redirect_uri") or "").strip()
        path = "/auth/oidc/callback"
    else:
        configured = str(cfg.get("saml_acs_url") or "").strip()
        path = "/auth/saml/acs"
    if configured:
        return configured
    public = str(cfg.get("sso_public_url") or "").strip().rstrip("/")
    if public:
        return public + path
    base = str(base_url or "").strip().rstrip("/")
    return (base + path) if base else ""


# ---- OIDC ------------------------------------------------------------------

def _b64url_decode(text):
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(str(text) + pad)


def _oidc_discovery(cfg):
    issuer = str(cfg.get("oidc_issuer") or "").strip().rstrip("/")
    if issuer.endswith("/.well-known/openid-configuration"):
        url = issuer
    else:
        url = issuer + "/.well-known/openid-configuration"
    data = _http_json(url)
    if not isinstance(data, dict):
        raise ValueError("invalid OIDC discovery document")
    return data


def _verify_rs256(signing_input, signature, jwk):
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
    except ImportError:
        raise RuntimeError("OIDC signature check needs the cryptography package")
    n = int.from_bytes(_b64url_decode(jwk["n"]), "big")
    e = int.from_bytes(_b64url_decode(jwk["e"]), "big")
    key = rsa.RSAPublicNumbers(e, n).public_key()
    key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())


def _verify_jwt(token, cfg, nonce=None):
    parts = str(token or "").split(".")
    if len(parts) != 3:
        raise ValueError("invalid OIDC ID token")
    header = json.loads(_b64url_decode(parts[0]).decode("utf-8"))
    payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    now = time.time()
    if payload.get("exp") is not None and float(payload["exp"]) <= now:
        raise ValueError("OIDC ID token is expired")
    if nonce and payload.get("nonce") and payload.get("nonce") != nonce:
        raise ValueError("OIDC nonce does not match")
    issuer = str(cfg.get("oidc_issuer") or "").strip().rstrip("/")
    if issuer and payload.get("iss") and str(payload["iss"]).rstrip("/") != issuer:
        raise ValueError("OIDC issuer does not match")
    if bool(cfg.get("oidc_verify_signature", True)):
        alg = str(header.get("alg") or "")
        if alg != "RS256":
            raise ValueError(f"unsupported OIDC ID token algorithm: {alg}")
        discovery = _oidc_discovery(cfg)
        jwks = _http_json(discovery.get("jwks_uri") or "")
        keys = jwks.get("keys") if isinstance(jwks, dict) else []
        kid = header.get("kid")
        jwk = next((k for k in keys if k.get("kid") == kid), None) if kid else None
        if jwk is None and keys:
            jwk = keys[0]
        if jwk is None:
            raise ValueError("no matching OIDC signing key found")
        _verify_rs256((parts[0] + "." + parts[1]).encode("ascii"),
                      _b64url_decode(parts[2]), jwk)
    return payload


def oidc_authorize_url(config=None, base_url=""):
    cfg = config or config_mod.load_safe()
    discovery = _oidc_discovery(cfg)
    endpoint = discovery.get("authorization_endpoint")
    if not endpoint:
        raise ValueError("OIDC discovery has no authorization_endpoint")
    state, nonce = _save_state("oidc")
    redirect = redirect_uri("oidc", cfg, base_url)
    scopes = str(cfg.get("oidc_scopes") or "openid profile email").strip()
    params = {
        "client_id": str(cfg.get("oidc_client_id") or "").strip(),
        "response_type": "code",
        "scope": scopes,
        "redirect_uri": redirect,
        "state": state,
        "nonce": nonce,
    }
    joiner = "&" if "?" in endpoint else "?"
    return endpoint + joiner + urllib.parse.urlencode(params), state


def oidc_exchange(code, redirect, config=None):
    cfg = config or config_mod.load_safe()
    discovery = _oidc_discovery(cfg)
    token_endpoint = discovery.get("token_endpoint")
    if not token_endpoint:
        raise ValueError("OIDC discovery has no token_endpoint")
    data = _http_post_form(token_endpoint, {
        "grant_type": "authorization_code",
        "code": str(code or ""),
        "redirect_uri": str(redirect or ""),
        "client_id": str(cfg.get("oidc_client_id") or "").strip(),
        "client_secret": str(cfg.get("oidc_client_secret") or ""),
    })
    if not isinstance(data, dict):
        raise ValueError("invalid OIDC token response")
    if data.get("error"):
        raise ValueError(f"OIDC token error: {data.get('error')}")
    return data


def oidc_claims(token_response, cfg, nonce=None):
    claims = {}
    id_token = token_response.get("id_token")
    if id_token:
        claims.update(_verify_jwt(id_token, cfg, nonce=nonce))
    userinfo = None
    try:
        discovery = _oidc_discovery(cfg)
        userinfo = discovery.get("userinfo_endpoint")
    except Exception:
        userinfo = None
    if userinfo and token_response.get("access_token"):
        try:
            claims.update(_http_json(userinfo, headers={
                "Authorization": "Bearer " + str(token_response["access_token"])}))
        except Exception:
            pass
    return claims


def identity_from_claims(claims, cfg, provider="oidc"):
    claims = claims if isinstance(claims, dict) else {}
    username_claim = str(cfg.get("oidc_username_claim") or "preferred_username")
    groups_claim = str(cfg.get("oidc_groups_claim") or "groups")
    username = claims.get(username_claim) or claims.get("preferred_username") \
        or claims.get("email") or claims.get("sub")
    email = claims.get("email") or ""
    groups = claims.get(groups_claim) or []
    if isinstance(groups, str):
        groups = [g.strip() for g in groups.replace(",", " ").split() if g.strip()]
    return {
        "provider": provider,
        "username": str(username or "").strip(),
        "email": str(email or "").strip(),
        "groups": [str(g).strip() for g in groups if str(g).strip()],
    }


def oidc_callback(code, state, config=None, base_url=""):
    cfg = config or config_mod.load_safe()
    saved = consume_state(state, "oidc")
    if saved is None:
        raise ValueError("invalid or expired OIDC login state")
    redirect = redirect_uri("oidc", cfg, base_url)
    token_response = oidc_exchange(code, redirect, cfg)
    claims = oidc_claims(token_response, cfg, nonce=saved.get("nonce"))
    return identity_from_claims(claims, cfg, provider="oidc")


# ---- SAML ------------------------------------------------------------------

def _saml_entity(cfg):
    return str(cfg.get("saml_sp_entity_id") or "crdforge").strip()


def saml_authorize_url(config=None, base_url=""):
    cfg = config or config_mod.load_safe()
    sso_url = str(cfg.get("saml_sso_url") or "").strip()
    if not sso_url:
        raise ValueError("saml_sso_url is not set")
    state, _nonce = _save_state("saml")
    acs = redirect_uri("saml", cfg, base_url)
    entity = _saml_entity(cfg)
    request_id = "_" + secrets.token_hex(16)
    xml = (
        '<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" '
        f'ID="{request_id}" Version="2.0" IssueInstant="{time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}" '
        f'Destination="{sso_url}" AssertionConsumerServiceURL="{acs}" '
        'ProtocolBinding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST">'
        f'<saml:Issuer>{entity}</saml:Issuer>'
        '<samlp:NameIDPolicy Format="urn:oasis:names:tc:SAML:1.1:nameid-format:unspecified" '
        'AllowCreate="true"/>'
        '</samlp:AuthnRequest>'
    )
    raw = zlib.compress(xml.encode("utf-8"))[2:-4]
    encoded = base64.b64encode(raw).decode("ascii")
    joiner = "&" if "?" in sso_url else "?"
    query = urllib.parse.urlencode({"SAMLRequest": encoded, "RelayState": state})
    return sso_url + joiner + query, state


def _verify_saml_signature(xml_text, cert_file):
    cert_path = str(cert_file or "").strip()
    if not cert_path:
        return
    try:
        from signxml import XMLVerifier
    except ImportError:
        raise RuntimeError(
            "SAML signature check needs the signxml package: pip install 'crdforge-py[saml]'")
    try:
        with open(cert_path, encoding="utf-8") as fh:
            cert = fh.read()
    except OSError as exc:
        raise ValueError(f"cannot read SAML certificate: {exc}")
    try:
        XMLVerifier().verify(xml_text.encode("utf-8"), x509_cert=cert)
    except Exception as exc:
        raise ValueError(f"SAML signature check failed: {exc}")


def _saml_text(node):
    return "".join(node.itertext()).strip() if node is not None else ""


def saml_identity(xml_text, config=None, state=None):
    """Parse one SAML Response. Return identity dict, or raise ValueError."""
    cfg = config or config_mod.load_safe()
    try:
        root = ET.fromstring(str(xml_text or ""))
    except ET.ParseError as exc:
        raise ValueError(f"invalid SAML response XML: {exc}")
    status = root.find(".//samlp:StatusCode", _SAML_NS)
    if status is not None:
        value = str(status.get("Value") or "")
        if value and not value.endswith("Success"):
            raise ValueError(f"SAML login failed: {value.rsplit(':', 1)[-1]}")
    if bool(cfg.get("saml_verify_signature", True)) and str(cfg.get("saml_cert_file") or "").strip():
        _verify_saml_signature(xml_text, cfg.get("saml_cert_file"))
    assertion = root if root.tag.endswith("Assertion") else \
        root.find(".//saml:Assertion", _SAML_NS)
    if assertion is None:
        raise ValueError("SAML response has no Assertion")
    now = time.time()
    not_after = assertion.get("NotOnOrAfter")
    if not_after:
        try:
            from datetime import datetime, timezone
            stamp = datetime.strptime(not_after, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            if stamp.timestamp() < now:
                raise ValueError("SAML Assertion is expired")
        except ValueError as exc:
            if "expired" in str(exc):
                raise
    conditions = assertion.find("saml:Conditions", _SAML_NS)
    if conditions is not None:
        for cond in conditions.findall("saml:Condition", _SAML_NS):
            pass
        audiences = [a.text for a in conditions.findall(
            "saml:AudienceRestriction/saml:Audience", _SAML_NS)]
        entity = _saml_entity(cfg)
        if audiences and entity not in audiences:
            raise ValueError("SAML Audience does not match this service")
    name_id = assertion.find(".//saml:Subject/saml:NameID", _SAML_NS)
    username = _saml_text(name_id)
    attrs = {}
    for attr in assertion.findall(".//saml:AttributeStatement/saml:Attribute", _SAML_NS):
        name = str(attr.get("Name") or attr.get("FriendlyName") or "").strip()
        values = [_saml_text(v) for v in attr.findall("saml:AttributeValue", _SAML_NS)]
        values = [v for v in values if v]
        if name:
            attrs[name] = values
    user_attr = str(cfg.get("saml_username_attr") or "").strip()
    if user_attr and attrs.get(user_attr):
        username = attrs[user_attr][0]
    groups_attr = str(cfg.get("saml_groups_attr") or "groups").strip()
    groups = attrs.get(groups_attr) or []
    email = ""
    for key in ("email", "mail", "Email", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress"):
        if attrs.get(key):
            email = attrs[key][0]
            break
    return {"provider": "saml", "username": username, "email": email, "groups": groups}


def saml_callback(saml_response, relay_state, config=None):
    cfg = config or config_mod.load_safe()
    if relay_state:
        saved = consume_state(relay_state, "saml")
        if saved is None:
            raise ValueError("invalid or expired SAML login state")
    try:
        xml_text = base64.b64decode(str(saml_response or "")).decode("utf-8")
    except Exception:
        raise ValueError("invalid base64 SAML response")
    return saml_identity(xml_text, cfg, state=relay_state)


# ---- user provisioning -----------------------------------------------------

def _clean_username(name):
    text = str(name or "").strip()
    if not text or "/" in text or "\\" in text or text in (".", ".."):
        raise ValueError("SSO login has no valid username")
    if any(ch.isspace() for ch in text) or len(text) > 128:
        raise ValueError("SSO login has no valid username")
    return text


def provision_user(identity, config=None, provider=None):
    """Find or create the local user for an SSO identity and log the login."""
    cfg = config or config_mod.load_safe()
    provider = provider or identity.get("provider") or "sso"
    username = _clean_username(identity.get("username"))
    email = str(identity.get("email") or "").strip()
    if email and str(cfg.get("sso_allowed_domains") or "").strip():
        allowed = [d.strip().lower().lstrip("@") for d in
                   str(cfg.get("sso_allowed_domains")).split(",") if d.strip()]
        domain = email.rsplit("@", 1)[-1].lower() if "@" in email else ""
        if allowed and domain not in allowed:
            raise ValueError(f"email domain is not allowed: {domain or 'none'}")
    user = auth.get_user(username)
    if user is not None and user.get("disabled"):
        raise ValueError("user is disabled")
    auto_flag = "oidc_auto_create" if provider == "oidc" else "saml_auto_create"
    auto_create = bool(cfg.get(auto_flag, True))
    if user is None:
        if not auto_create:
            raise ValueError(f"user is not provisioned: {username}")
        role = str(cfg.get("sso_default_role") or "developer").strip()
        try:
            role = auth.normalize_role(role)
        except ValueError:
            role = "developer"
        try:
            user = auth.add_user(username, secrets.token_urlsafe(32), role=role,
                                 address=email)
        except ValueError as exc:
            raise ValueError(str(exc))
    elif email and email != (user.get("address") or ""):
        try:
            auth.set_address(username, email)
        except Exception:
            pass
    groups = identity.get("groups") or []
    added = []
    if groups and bool(cfg.get("sso_sync_groups", True)):
        from . import groupmap
        added = groupmap.sync_user_groups(username, groups, config=cfg,
                                          actor=provider)
    try:
        audit.log(f"sso.{provider}.login", username,
                  ("email=" + email + " " if email else "") +
                  ("groups=" + ",".join(added) if added else ""),
                  actor=f"{provider}:{username}")
    except Exception:
        pass
    user = auth.get_user(username)
    return user, added

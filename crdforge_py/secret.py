"""Secret helper: build base64 Secret data, type keys and decoded views."""
from __future__ import annotations

import base64
import binascii
import os

# Well-known Secret types with descriptions, required data keys, optional keys
# and short help for each key. The order is the picker order.
SECRET_TYPES = {
    "Opaque": {
        "description": "Arbitrary user-defined data. Use it when no standard type fits.",
        "required": [],
        "optional": [],
        "help": {},
        "extra": "Add any keys the consumer expects in data or stringData.",
    },
    "kubernetes.io/tls": {
        "description": "TLS certificate and private key (for Ingress, webhooks, and clients).",
        "required": ["tls.crt", "tls.key"],
        "optional": ["ca.crt"],
        "help": {
            "tls.crt": "PEM-encoded certificate chain (public part).",
            "tls.key": "PEM-encoded private key. Keep it secret.",
            "ca.crt": "Optional CA certificate (PEM) used to verify peers.",
        },
        "extra": "Use this type when a field asks for a TLS Secret, such as Ingress spec.tls[].secretName.",
    },
    "kubernetes.io/basic-auth": {
        "description": "Username and password pair.",
        "required": ["username", "password"],
        "optional": [],
        "help": {
            "username": "User name in plain text (put it in stringData or base64 in data).",
            "password": "Password for that user.",
        },
        "extra": "The API server checks that the keys are present.",
    },
    "kubernetes.io/ssh-auth": {
        "description": "SSH private key for SSH authentication.",
        "required": ["ssh-privatekey"],
        "optional": ["ssh-publickey"],
        "help": {
            "ssh-privatekey": "PEM-encoded SSH private key.",
            "ssh-publickey": "Optional matching public key (OpenSSH format).",
        },
        "extra": "",
    },
    "kubernetes.io/dockerconfigjson": {
        "description": "Image registry credentials as Docker config JSON.",
        "required": [".dockerconfigjson"],
        "optional": [],
        "help": {
            ".dockerconfigjson": 'JSON like {"auths":{"registry.example.io":{"username":"u","password":"p"}}}.',
        },
        "extra": "Use this type for imagePullSecrets.",
    },
    "kubernetes.io/dockercfg": {
        "description": "Legacy Docker config file format.",
        "required": [".dockercfg"],
        "optional": [],
        "help": {
            ".dockercfg": 'Legacy JSON like {"registry.example.io":{"username":"u","password":"p"}}.',
        },
        "extra": "",
    },
    "kubernetes.io/service-account-token": {
        "description": "Token for a ServiceAccount. Kubernetes usually creates it for you.",
        "required": ["token", "ca.crt", "namespace"],
        "optional": [],
        "help": {
            "token": "Bearer token for the ServiceAccount.",
            "ca.crt": "CA certificate bundle of the API server (PEM).",
            "namespace": "Namespace of the ServiceAccount.",
        },
        "extra": "",
    },
    "bootstrap.kubernetes.io/token": {
        "description": "Bootstrap token Secret used to join new nodes.",
        "required": ["token-id", "token-secret"],
        "optional": ["auth-extra-groups", "expiration", "usage-bootstrap-authentication", "usage-bootstrap-signing"],
        "help": {
            "token-id": "First part of the token (six characters).",
            "token-secret": "Second part of the token (sixteen characters).",
            "auth-extra-groups": "Optional extra groups the token authenticates as.",
            "expiration": "Optional expiry time (RFC3339).",
        },
        "extra": "",
    },
}

TYPE_ORDER = list(SECRET_TYPES.keys())

# Well-known data keys required by the built-in Secret types.
TYPE_KEYS = {name: list(info["required"]) for name, info in SECRET_TYPES.items()}
# Keep the legacy spellings that older manifests may use.
TYPE_KEYS["kubernetes.io/bootstrap-token"] = ["token-id", "token-secret"]
TYPE_KEYS[""] = []


class SecretError(ValueError):
    pass


def type_options():
    """Return the known Secret type names in picker order."""
    return list(TYPE_ORDER)


def type_info(secret_type):
    """Return description, required/optional keys and help for a type."""
    stype = secret_type or "Opaque"
    info = SECRET_TYPES.get(stype)
    if info is None:
        return {
            "type": stype,
            "description": "Custom Secret type. Kubernetes does not add or check keys for it.",
            "required": [],
            "optional": [],
            "help": {},
            "extra": "Add the keys the consumer documents.",
        }
    out = dict(info)
    out["type"] = stype
    out["required"] = list(info["required"])
    out["optional"] = list(info["optional"])
    return out


def type_description(secret_type):
    return type_info(secret_type)["description"]


def type_keys(secret_type):
    """Return the required data keys for a Secret type."""
    return list(TYPE_KEYS.get(secret_type or "", []))


def key_suggestions(secret_type):
    """Return required then optional keys for the type."""
    info = type_info(secret_type)
    out = list(info.get("required") or [])
    for key in info.get("optional") or []:
        if key not in out:
            out.append(key)
    return out


def key_help(secret_type, key):
    """Return a short help line for a data key of this Secret type."""
    info = type_info(secret_type)
    text = (info.get("help") or {}).get(key)
    if text:
        return text
    if key:
        return "Custom key for this Secret. The consumer defines its format."
    return ""


def type_hint(secret_type):
    """One-line summary shown in headers and forms."""
    info = type_info(secret_type)
    req = ", ".join(info.get("required") or []) or "none"
    return f"{info['type']}: {info['description']} Required data keys: {req}."


def field_hint(path):
    """Hint for a CRD field that references a Secret.

    Returns a short sentence naming the Secret type to create, or None when
    the field does not look like a Secret reference.
    """
    keys = [str(p).lower() for p in (path or []) if isinstance(p, str)]
    if not keys:
        return None
    last = keys[-1]
    joined = ".".join(keys)
    if "store" in last:
        return None
    if not ("secret" in last or last in ("credentials", "credential")
            or last.endswith("credential")):
        return None
    if "imagepull" in joined or "dockerconfig" in joined or "registry" in joined:
        stype = "kubernetes.io/dockerconfigjson"
    elif "tls" in joined or "cert" in joined:
        stype = "kubernetes.io/tls"
    elif "ssh" in joined:
        stype = "kubernetes.io/ssh-auth"
    elif "basic" in joined:
        stype = "kubernetes.io/basic-auth"
    else:
        stype = "Opaque"
    info = type_info(stype)
    req = ", ".join(info["required"]) or "none"
    text = f"Needs a Secret of type {stype} (required data keys: {req})."
    if info.get("extra"):
        text += " " + info["extra"]
    return text


def ensure_type_keys(values, secret_type=None, previous=None):
    """Add missing type keys to ``data`` and ``stringData`` (empty values).

    Existing keys, user-added entries and other fields are kept. When
    ``previous`` is given, empty keys that belonged to the old type and are
    not required now are removed, so changing the type updates the keys.
    """
    if not isinstance(values, dict):
        return values
    stype = secret_type if secret_type is not None else values.get("type")
    keys = type_keys(stype or "")
    old_keys = type_keys(previous or "")
    stale = [k for k in old_keys if k not in keys]
    for field in ("data", "stringData"):
        bucket = values.get(field)
        if stale and isinstance(bucket, dict):
            for old in stale:
                if old in bucket and bucket.get(old) in ("", None):
                    del bucket[old]
        if not keys:
            continue
        if not isinstance(bucket, dict):
            bucket = {}
            values[field] = bucket
        for key in keys:
            bucket.setdefault(key, "")
    return values


def encode_entries(text):
    """Parse lines into a base64 ``data`` map.

    Each non-empty, non-comment line is ``key=value`` or ``key=@/path``.
    File values are read as raw bytes.  Text values are UTF-8 encoded.
    """
    out = {}
    for lineno, raw in enumerate((text or "").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise SecretError(f"line {lineno}: expected key=value or key=@file")
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            raise SecretError(f"line {lineno}: empty key")
        if value.startswith("@"):
            path = os.path.expanduser(value[1:].strip())
            try:
                with open(path, "rb") as fh:
                    blob = fh.read()
            except OSError as exc:
                raise SecretError(f"line {lineno}: {exc}")
        else:
            blob = value.encode("utf-8")
        out[key] = base64.b64encode(blob).decode("ascii")
    if not out:
        raise SecretError("no entries given — use key=value or key=@/path")
    return out


def merge_into_secret(values, entries):
    """Merge encoded entries into ``values['data']`` (keeps existing keys)."""
    if not isinstance(values, dict):
        values = {}
    data = values.get("data")
    if not isinstance(data, dict):
        data = {}
    data.update(entries)
    values["data"] = data
    return values


def _decode_value(raw):
    if raw is None:
        return "", None, False
    if not isinstance(raw, str):
        return str(raw), None, False
    try:
        blob = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None, "not valid base64", True
    try:
        text = blob.decode("utf-8")
        return text, None, False
    except UnicodeDecodeError:
        return repr(blob), None, True


def decode_secret(values):
    """Return a decoded view of ``data`` and ``stringData``.

    Entries have ``field`` (data/stringData/required), ``key``, ``value``,
    ``encoded``, ``missing``, ``binary``, ``error`` and ``help``.  Keys
    required by the Secret type that are absent from both maps are added with
    ``missing`` set.
    """
    if not isinstance(values, dict):
        values = {}
    stype = values.get("type") or "Opaque"
    info = type_info(stype)
    entries = []
    present = set()
    data = values.get("data")
    if isinstance(data, dict):
        for key, raw in data.items():
            val, err, binary = _decode_value(raw)
            present.add(str(key))
            entries.append({
                "field": "data", "key": str(key), "value": val, "encoded": True,
                "missing": False, "binary": binary, "error": err,
                "help": key_help(stype, str(key)),
            })
    sdata = values.get("stringData")
    if isinstance(sdata, dict):
        for key, raw in sdata.items():
            present.add(str(key))
            entries.append({
                "field": "stringData", "key": str(key),
                "value": raw if isinstance(raw, str) else str(raw),
                "encoded": False, "missing": False, "binary": False,
                "error": None, "help": key_help(stype, str(key)),
            })
    required = type_keys(stype)
    for key in required:
        if key not in present:
            entries.append({
                "field": "required", "key": key, "value": None,
                "encoded": False, "missing": True, "binary": False,
                "error": "required key for this Secret type and not set",
                "help": key_help(stype, key),
            })
    return {"type": stype, "required": required, "entries": entries,
            "description": info["description"],
            "optional": list(info.get("optional") or []),
            "extra": info.get("extra") or ""}

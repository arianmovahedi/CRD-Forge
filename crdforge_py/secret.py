"""Secret helper: build base64 Secret data, type keys and decoded views."""
from __future__ import annotations

import base64
import binascii
import os

# Well-known data keys required by the built-in Secret types.
TYPE_KEYS = {
    "kubernetes.io/dockerconfigjson": [".dockerconfigjson"],
    "kubernetes.io/dockercfg": [".dockercfg"],
    "kubernetes.io/tls": ["tls.crt", "tls.key"],
    "kubernetes.io/basic-auth": ["username", "password"],
    "kubernetes.io/ssh-auth": ["ssh-privatekey"],
    "kubernetes.io/service-account-token": ["token", "ca.crt", "namespace"],
    "kubernetes.io/bootstrap-token": ["token-id", "token-secret"],
    "Opaque": [],
    "": [],
}


class SecretError(ValueError):
    pass


def type_keys(secret_type):
    """Return the required data keys for a Secret type."""
    return list(TYPE_KEYS.get(secret_type or "", []))


def ensure_type_keys(values, secret_type=None):
    """Add missing type keys to ``data`` and ``stringData`` (empty values).

    Existing keys, user-added entries and other fields are kept.
    """
    if not isinstance(values, dict):
        return values
    stype = secret_type if secret_type is not None else values.get("type")
    keys = type_keys(stype or "")
    if not keys:
        return values
    for field in ("data", "stringData"):
        bucket = values.get(field)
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
    ``encoded``, ``missing``, ``binary`` and ``error``.  Keys required by the
    Secret type that are absent from both maps are added with ``missing`` set.
    """
    if not isinstance(values, dict):
        values = {}
    stype = values.get("type") or "Opaque"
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
            })
    sdata = values.get("stringData")
    if isinstance(sdata, dict):
        for key, raw in sdata.items():
            present.add(str(key))
            entries.append({
                "field": "stringData", "key": str(key),
                "value": raw if isinstance(raw, str) else str(raw),
                "encoded": False, "missing": False, "binary": False,
                "error": None,
            })
    required = type_keys(stype)
    for key in required:
        if key not in present:
            entries.append({
                "field": "required", "key": key, "value": None,
                "encoded": False, "missing": True, "binary": False,
                "error": "required key for this Secret type and not set",
            })
    return {"type": stype, "required": required, "entries": entries}

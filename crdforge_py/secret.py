"""Secret helper: build base64 Secret data from key=value / key=@file lines."""
from __future__ import annotations

import base64
import os


class SecretError(ValueError):
    pass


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

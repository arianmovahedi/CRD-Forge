"""Saved manifest library: list and remove generated manifest files."""
from __future__ import annotations

import os

MANIFEST_EXTS = (".yaml", ".yml", ".json")


def list_manifests(directory):
    """Return saved manifests in ``directory``, newest first.

    Each row is a dict with ``name``, ``path``, ``size`` and ``mtime``.
    Missing directories return an empty list.
    """
    directory = os.path.expanduser(directory or ".")
    if not os.path.isdir(directory):
        return []
    rows = []
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    for name in names:
        if name.startswith("."):
            continue
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        if not name.lower().endswith(MANIFEST_EXTS):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        rows.append({"name": name, "path": path, "size": st.st_size,
                     "mtime": st.st_mtime})
    rows.sort(key=lambda r: (-r["mtime"], r["name"].lower()))
    return rows


def delete_manifest(path):
    """Delete one saved manifest.  Returns (ok, error)."""
    try:
        os.remove(path)
        return True, None
    except OSError as exc:
        return False, str(exc)

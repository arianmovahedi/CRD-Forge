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


# ---- manifest version history -------------------------------------------

import hashlib
import shutil
import time


def versions_root_for_config(config_path):
    """Folder next to config.toml that keeps manifest versions."""
    base = os.path.dirname(os.path.abspath(os.path.expanduser(config_path or "config.toml")))
    return os.path.join(base, "versions")


def _manifest_key(path):
    abs_path = os.path.abspath(os.path.expanduser(path))
    return hashlib.sha1(abs_path.encode("utf-8")).hexdigest()[:12]


def snapshot_file(path, versions_root):
    """Copy the current file into versions_root before it is overwritten."""
    src = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(src):
        return None
    root = os.path.expanduser(versions_root or "versions")
    folder = os.path.join(root, _manifest_key(src))
    try:
        os.makedirs(folder, exist_ok=True)
        name = os.path.basename(src)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = os.path.join(folder, f"{stamp}-{name}")
        n = 2
        while os.path.exists(dest):
            dest = os.path.join(folder, f"{stamp}-{n}-{name}")
            n += 1
        shutil.copy2(src, dest)
        with open(os.path.join(folder, "source.txt"), "w", encoding="utf-8") as fh:
            fh.write(src + "\n")
        return dest
    except OSError:
        return None


def list_versions(path, versions_root):
    """Return saved versions for one manifest path, newest first."""
    src = os.path.abspath(os.path.expanduser(path))
    folder = os.path.join(os.path.expanduser(versions_root or "versions"), _manifest_key(src))
    if not os.path.isdir(folder):
        return []
    rows = []
    for name in os.listdir(folder):
        if name == "source.txt":
            continue
        vpath = os.path.join(folder, name)
        if not os.path.isfile(vpath):
            continue
        try:
            st = os.stat(vpath)
        except OSError:
            continue
        rows.append({"name": name, "file": name, "path": vpath,
                     "mtime": st.st_mtime, "size": st.st_size})
    rows.sort(key=lambda r: (-r["mtime"], r["file"]))
    return rows


def restore_version(version_path, target_path):
    """Copy one saved version back to target_path. Returns (ok, error)."""
    try:
        if not os.path.isfile(version_path):
            return False, "version file not found"
        parent = os.path.dirname(os.path.abspath(os.path.expanduser(target_path)))
        if parent:
            os.makedirs(parent, exist_ok=True)
        shutil.copy2(version_path, target_path)
        return True, None
    except OSError as exc:
        return False, str(exc)

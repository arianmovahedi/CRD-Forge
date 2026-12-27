"""Backup and restore for manifests, Helm charts, node configs and diagrams."""
from __future__ import annotations

import io
import json
import os
import shutil
import tarfile
import time

from . import config as config_mod

_SKIP_DIRS = {"__pycache__", ".git", ".hg", ".svn", "node_modules"}
_SAVED_EXTS = (".yaml", ".yml", ".json", ".toml", ".conf", ".cfg",
               ".service", ".conflist", ".list", ".repo")


def collect_saved_files(directory):
    """Return manifest/node-config files saved directly in ``directory``."""
    directory = os.path.abspath(os.path.expanduser(directory or "."))
    if not os.path.isdir(directory):
        return []
    out = []
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []
    for name in names:
        if name.startswith("."):
            continue
        path = os.path.join(directory, name)
        if os.path.isfile(path) and name.lower().endswith(_SAVED_EXTS):
            out.append(path)
    return out


def _inside(path, parent):
    path = os.path.abspath(path)
    parent = os.path.abspath(parent)
    return path == parent or path.startswith(parent + os.sep)


def create_backup(backup_dir, sources=(), extra_files=None, meta=None):
    """Write a .tar.gz with the given source files/directories.

    ``sources`` may be files or directories.  Directories are stored under
    their basename.  Files under ``backup_dir`` are skipped so a backup does
    not include its own archive.  ``extra_files`` maps archive paths to text.
    Returns ``{'ok', 'path', 'files', 'error'}``.
    """
    backup_dir = os.path.abspath(os.path.expanduser(backup_dir or "backups"))
    try:
        os.makedirs(backup_dir, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "path": None, "files": [], "error": str(exc)}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(backup_dir, f"crdforge-backup-{stamp}.tar.gz")
    n = 2
    while os.path.exists(path):
        path = os.path.join(backup_dir, f"crdforge-backup-{stamp}-{n}.tar.gz")
        n += 1
    added = set()
    files = []
    used_roots = set()
    try:
        with tarfile.open(path, "w:gz") as tf:
            for raw in sources:
                if not raw:
                    continue
                src = os.path.abspath(os.path.expanduser(raw))
                if not os.path.exists(src):
                    continue
                if _inside(src, backup_dir):
                    continue
                if os.path.isfile(src):
                    arc = os.path.basename(src)
                    if arc in added:
                        continue
                    tf.add(src, arcname=arc)
                    added.add(arc)
                    files.append(arc)
                    continue
                root = os.path.basename(src.rstrip(os.sep)) or "files"
                if root in used_roots:
                    base = root
                    i = 2
                    while f"{base}-{i}" in used_roots:
                        i += 1
                    root = f"{base}-{i}"
                used_roots.add(root)
                for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
                    dirnames[:] = sorted(
                        d for d in dirnames
                        if d not in _SKIP_DIRS and not d.startswith(".")
                        and not _inside(os.path.join(dirpath, d), backup_dir)
                    )
                    for fname in sorted(filenames):
                        if fname.startswith("."):
                            continue
                        fpath = os.path.join(dirpath, fname)
                        if not os.path.isfile(fpath) or _inside(fpath, backup_dir):
                            continue
                        rel = os.path.relpath(fpath, src)
                        arc = os.path.join(root, rel)
                        if arc in added:
                            continue
                        tf.add(fpath, arcname=arc)
                        added.add(arc)
                        files.append(arc)
            for arc, text in (extra_files or {}).items():
                if not text:
                    continue
                arc = arc.replace("\\", "/").lstrip("/")
                if arc in added:
                    continue
                data = text.encode("utf-8")
                info = tarfile.TarInfo(arc)
                info.size = len(data)
                info.mtime = int(time.time())
                tf.addfile(info, io.BytesIO(data))
                added.add(arc)
                files.append(arc)
            info_meta = {
                "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "files": files,
            }
            if meta:
                info_meta.update(meta)
            data = json.dumps(info_meta, indent=2, sort_keys=True).encode("utf-8")
            info = tarfile.TarInfo("backup.json")
            info.size = len(data)
            info.mtime = int(time.time())
            tf.addfile(info, io.BytesIO(data))
            files.append("backup.json")
        removed = prune_backups(backup_dir)
        return {"ok": True, "path": path, "files": files, "error": None,
                "removed": removed}
    except (OSError, tarfile.TarError) as exc:
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
        return {"ok": False, "path": None, "files": [], "error": str(exc)}


def prune_backups(backup_dir, keep=None):
    """Delete the oldest backup archives so at most ``keep`` remain."""
    if keep is None:
        try:
            keep = int(config_mod.get("backup_keep") or 20)
        except (TypeError, ValueError):
            keep = 20
    keep = max(1, int(keep))
    rows = [r for r in list_backups(backup_dir)
            if str(r.get("name") or "").startswith("crdforge-backup-")]
    removed = []
    for row in rows[keep:]:
        try:
            os.remove(row["path"])
            removed.append(row["path"])
        except OSError:
            continue
    return removed


def list_backups(backup_dir):
    """Return backup archives, newest first."""
    directory = os.path.abspath(os.path.expanduser(backup_dir or "backups"))
    if not os.path.isdir(directory):
        return []
    rows = []
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    for name in names:
        if not name.endswith(".tar.gz"):
            continue
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        rows.append({"name": name, "path": path, "size": st.st_size,
                     "mtime": st.st_mtime})
    rows.sort(key=lambda r: (-r["mtime"], r["name"]))
    return rows


def restore_backup(archive, dest_dir):
    """Extract an archive into ``dest_dir``, refusing unsafe paths."""
    archive = os.path.abspath(os.path.expanduser(archive))
    dest_dir = os.path.abspath(os.path.expanduser(dest_dir))
    count = 0
    try:
        os.makedirs(dest_dir, exist_ok=True)
        with tarfile.open(archive, "r:gz") as tf:
            for member in tf.getmembers():
                name = member.name.replace("\\", "/")
                if name.startswith("/") or ".." in name.split("/"):
                    raise ValueError(f"unsafe path in archive: {member.name}")
                target = os.path.abspath(os.path.join(dest_dir, name))
                if not _inside(target, dest_dir):
                    raise ValueError(f"unsafe path in archive: {member.name}")
                if member.isdir():
                    os.makedirs(target, exist_ok=True)
                elif member.isfile():
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    with src, open(target, "wb") as fh:
                        shutil.copyfileobj(src, fh)
                    count += 1
        return {"ok": True, "path": dest_dir, "files": count, "error": None}
    except (OSError, tarfile.TarError, ValueError) as exc:
        return {"ok": False, "path": dest_dir, "files": count, "error": str(exc)}


def verify_backup(archive):
    """Check archive safety and contents without restoring anything."""
    archive = os.path.abspath(os.path.expanduser(archive))
    if not os.path.isfile(archive):
        return {"ok": False, "files": 0, "bytes": 0, "meta": {},
                "error": "backup file not found"}
    count = 0
    total = 0
    meta = {}
    warnings = []
    try:
        with tarfile.open(archive, "r:gz") as tf:
            for member in tf.getmembers():
                name = member.name.replace("\\", "/")
                if name.startswith("/") or ".." in name.split("/"):
                    return {"ok": False, "files": count, "bytes": total, "meta": {},
                            "error": f"unsafe path in archive: {member.name}"}
                if member.isfile():
                    count += 1
                    total += int(member.size or 0)
                    if name == "backup.json":
                        fh = tf.extractfile(member)
                        if fh is not None:
                            try:
                                meta = json.loads(fh.read().decode("utf-8"))
                            except Exception:
                                warnings.append("backup.json is not valid JSON")
                elif not member.isdir():
                    warnings.append(f"skipped special entry: {member.name}")
        if count == 0:
            warnings.append("archive has no files")
        return {"ok": True, "files": count, "bytes": total, "meta": meta,
                "warnings": warnings, "error": None}
    except (OSError, tarfile.TarError) as exc:
        return {"ok": False, "files": 0, "bytes": 0, "meta": {},
                "error": str(exc)}


def test_restore(archive):
    """Restore a backup into a temporary folder and verify it there."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="crdforge-restore-test-") as tmp:
        dest = os.path.join(tmp, "restore")
        res = restore_backup(archive, dest)
        check = verify_backup(archive)
        out = {"ok": bool(res.get("ok") and check.get("ok")),
               "files": res.get("files", 0), "bytes": check.get("bytes", 0),
               "path": dest, "error": res.get("error") or check.get("error"),
               "meta": check.get("meta") or {}, "warnings": check.get("warnings") or []}
        return out

"""Database backup, restore, and restore-test helpers for SQLite and PostgreSQL."""
from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.parse

from sqlalchemy import create_engine, inspect, select, func
from sqlalchemy.engine import make_url

from . import db
from . import config as config_mod
from .models import Group, Setting, TeamQuota, User


def _backup_dir(config=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    raw = str(cfg.get("backup_dir") or "backups").strip() or "backups"
    return os.path.abspath(os.path.expanduser(raw))


def _stamp():
    return time.strftime("%Y%m%d-%H%M%S")


def _sqlite_path_from_url(url):
    if not url.startswith("sqlite:"):
        raise ValueError("database is not SQLite")
    if url in ("sqlite:", "sqlite://", "sqlite:///:memory:"):
        return ""
    text = url[len("sqlite:///"):] if url.startswith("sqlite:///") else url.split("://", 1)[-1]
    return os.path.abspath(os.path.expanduser(text))


def _pg_env(url):
    env = dict(os.environ)
    if url.password:
        env["PGPASSWORD"] = str(url.password)
    return env


def _run_command(args, env=None):
    try:
        res = subprocess.run(args, env=env, capture_output=True, text=True,
                             timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if res.returncode != 0:
        return False, (res.stderr or res.stdout or "command failed").strip()
    return True, ""


def _is_sqlite_file(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def backup_database(backup_dir=None, config=None, path=None, prefix="crdforge-db"):
    """Back up the configured database. Return ok/path/backend/error."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    target_dir = os.path.abspath(os.path.expanduser(
        backup_dir or _backup_dir(cfg)))
    try:
        os.makedirs(target_dir, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "path": None, "backend": "", "bytes": 0,
                "error": str(exc)}
    url_text = db._target_url(config, path)
    backend = "postgres" if url_text.startswith(("postgres://", "postgresql")) else "sqlite"
    stamp = _stamp()
    if backend == "sqlite":
        src_path = _sqlite_path_from_url(url_text)
        if not src_path:
            return {"ok": False, "path": None, "backend": backend, "bytes": 0,
                    "error": "in-memory SQLite database cannot be backed up"}
        db.get_engine(config=config, path=path)
        dest = os.path.join(target_dir, f"{prefix}-{stamp}.db")
        n = 2
        while os.path.exists(dest):
            dest = os.path.join(target_dir, f"{prefix}-{stamp}-{n}.db")
            n += 1
        tmp = dest + ".tmp"
        try:
            src = sqlite3.connect(src_path, timeout=10)
            try:
                out = sqlite3.connect(tmp)
                try:
                    src.backup(out)
                finally:
                    out.close()
            finally:
                src.close()
            os.replace(tmp, dest)
            size = os.path.getsize(dest)
            return {"ok": True, "path": dest, "backend": "sqlite",
                    "bytes": size, "error": None}
        except (OSError, sqlite3.Error) as exc:
            for name in (tmp, dest):
                try:
                    if os.path.exists(name):
                        os.remove(name)
                except OSError:
                    pass
            return {"ok": False, "path": None, "backend": backend, "bytes": 0,
                    "error": str(exc)}
    url = make_url(url_text)
    dest = os.path.join(target_dir, f"{prefix}-{stamp}.dump")
    args = ["pg_dump", "--format=custom", "--no-owner", "--no-privileges",
            "-h", str(url.host or "localhost"), "-p", str(url.port or 5432),
            "-U", str(url.username or "postgres"), "-d", str(url.database or ""),
            "-f", dest]
    ok, err = _run_command(args, env=_pg_env(url))
    if not ok:
        return {"ok": False, "path": None, "backend": backend, "bytes": 0,
                "error": err}
    return {"ok": True, "path": dest, "backend": "postgres",
            "bytes": os.path.getsize(dest), "error": None}


def list_database_backups(backup_dir=None, config=None):
    directory = os.path.abspath(os.path.expanduser(
        backup_dir or _backup_dir(config)))
    if not os.path.isdir(directory):
        return []
    rows = []
    for name in sorted(os.listdir(directory)):
        if not name.startswith("crdforge-db-"):
            continue
        full = os.path.join(directory, name)
        if not os.path.isfile(full):
            continue
        try:
            st = os.stat(full)
        except OSError:
            continue
        rows.append({"name": name, "path": full, "size": st.st_size,
                     "mtime": st.st_mtime})
    rows.sort(key=lambda r: (-r["mtime"], r["name"]))
    return rows


def inspect_database_file(path):
    """Open one SQLite backup with SQLAlchemy ORM and return summary counts."""
    target = os.path.abspath(path)
    if not os.path.isfile(target) or not _is_sqlite_file(target):
        return {"ok": False, "path": target, "tables": [], "users": 0,
                "groups": 0, "settings": 0, "error": "not a valid SQLite database"}
    engine = None
    try:
        engine = create_engine("sqlite:///" + target)
        tables = sorted(inspect(engine).get_table_names())
        from sqlalchemy.orm import Session
        with Session(engine) as session:
            users = int(session.scalar(select(func.count()).select_from(User)) or 0)
            groups = int(session.scalar(select(func.count()).select_from(Group)) or 0)
            settings = int(session.scalar(select(func.count()).select_from(Setting)) or 0)
            quotas = int(session.scalar(select(func.count()).select_from(TeamQuota)) or 0)
        return {"ok": True, "path": target, "tables": tables, "users": users,
                "groups": groups, "settings": settings, "quotas": quotas,
                "error": None}
    except Exception as exc:
        return {"ok": False, "path": target, "tables": [], "users": 0,
                "groups": 0, "settings": 0, "error": str(exc)}
    finally:
        if engine is not None:
            engine.dispose()


def test_restore_database(archive):
    """Restore a database backup into a temp folder and check it with ORM."""
    archive = os.path.abspath(os.path.expanduser(str(archive or "")))
    if not os.path.isfile(archive):
        return {"ok": False, "files": 0, "bytes": 0,
                "error": "backup file not found"}
    if not _is_sqlite_file(archive):
        if archive.endswith(".dump"):
            ok, err = _run_command(["pg_restore", "--list", archive])
            return {"ok": ok, "files": 0, "bytes": os.path.getsize(archive),
                    "backend": "postgres", "error": None if ok else err}
        return {"ok": False, "files": 0, "bytes": os.path.getsize(archive),
                "error": "not a valid database backup"}
    with tempfile.TemporaryDirectory(prefix="crdforge-db-test-") as tmp:
        restored = os.path.join(tmp, "restore.db")
        try:
            shutil.copy2(archive, restored)
        except OSError as exc:
            return {"ok": False, "files": 0, "bytes": 0, "error": str(exc)}
        info = inspect_database_file(restored)
        return {
            "ok": bool(info.get("ok")), "files": 1,
            "bytes": os.path.getsize(restored), "backend": "sqlite",
            "tables": info.get("tables") or [], "users": info.get("users", 0),
            "groups": info.get("groups", 0),
            "settings": info.get("settings", 0),
            "error": info.get("error"),
        }


def restore_database(archive, target=None, config=None, path=None,
                     backup_dir=None):
    """Restore a SQLite or PostgreSQL backup into the configured database."""
    archive = os.path.abspath(os.path.expanduser(str(archive or "")))
    if not os.path.isfile(archive):
        return {"ok": False, "path": archive, "error": "backup file not found",
                "safety_backup": None}
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    url_text = db._target_url(config, path)
    backend = "postgres" if url_text.startswith(("postgres://", "postgresql")) else "sqlite"
    safety = None
    if backend == "sqlite":
        if not _is_sqlite_file(archive):
            return {"ok": False, "path": archive, "error": "not a valid SQLite backup",
                    "safety_backup": None}
        dest_path = os.path.abspath(os.path.expanduser(
            str(target or _sqlite_path_from_url(url_text))))
        if not dest_path:
            return {"ok": False, "path": archive,
                    "error": "target database path is empty", "safety_backup": None}
        safety_dir = _backup_dir(cfg)
        try:
            os.makedirs(safety_dir, exist_ok=True)
            if os.path.isfile(dest_path):
                safety = os.path.join(
                    safety_dir, f"crdforge-pre-restore-{_stamp()}.db")
                shutil.copy2(dest_path, safety)
            os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)
            tmp = dest_path + ".restore.tmp"
            shutil.copy2(archive, tmp)
            db.dispose(config=config, path=path)
            os.replace(tmp, dest_path)
            db.dispose(config=config, path=path)
        except OSError as exc:
            return {"ok": False, "path": dest_path, "error": str(exc),
                    "safety_backup": safety}
        info = inspect_database_file(dest_path)
        return {"ok": bool(info.get("ok")), "path": dest_path,
                "backend": "sqlite", "safety_backup": safety,
                "users": info.get("users", 0), "error": info.get("error")}
    url = make_url(url_text)
    destination = target or url.database
    parts = urllib.parse.urlsplit(url_text.replace("postgresql+psycopg://", "postgresql://"))
    args = ["pg_restore", "--clean", "--if-exists", "--no-owner",
            "--no-privileges", "-h", str(url.host or "localhost"),
            "-p", str(url.port or 5432), "-U", str(url.username or "postgres"),
            "-d", str(destination or ""), archive]
    db.dispose(config=config, path=path)
    ok, err = _run_command(args, env=_pg_env(url))
    return {"ok": ok, "path": str(destination or ""), "backend": "postgres",
            "safety_backup": None, "error": None if ok else err}

"""Scheduled database and file backups for SQLite and PostgreSQL."""
from __future__ import annotations

import json
import os
import threading
import time

from . import audit, backup, config as config_mod, db, dbbackup
from .models import Setting

_LAST_KEY = "backup_schedule:last"
_STARTED = False
_LOCK = threading.Lock()


def schedule_hours(config=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    try:
        return max(0, int(cfg.get("backup_schedule_hours") or 0))
    except (TypeError, ValueError):
        return 0


def last_run(config=None, path=None):
    with db.session_scope(path=path, config=config) as session:
        row = session.get(Setting, _LAST_KEY)
        if row is None:
            return None
        try:
            return json.loads(row.value or "{}")
        except Exception:
            return None


def _set_last(value, config=None, path=None):
    text = json.dumps(value, sort_keys=True)
    with db.session_scope(path=path, config=config) as session:
        row = session.get(Setting, _LAST_KEY)
        now = time.time()
        if row is None:
            session.add(Setting(key=_LAST_KEY, value=text, updated_at=now))
        else:
            row.value = text
            row.updated_at = now


def status(config=None, path=None, now=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    now = time.time() if now is None else float(now)
    hours = schedule_hours(cfg)
    last = last_run(config=cfg, path=path)
    last_ts = float((last or {}).get("ts") or 0)
    next_ts = (last_ts + hours * 3600) if (hours > 0 and last_ts) else (
        now if hours > 0 else 0)
    return {
        "enabled": hours > 0, "interval_hours": hours,
        "last": last, "next_run_at": next_ts,
        "due": bool(hours > 0 and (not last_ts or now >= last_ts + hours * 3600)),
        "backup_dir": dbbackup._backup_dir(cfg),
    }


def _file_sources(config=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    out = []
    for key in ("save_dir", "helm_dir", "diagram_dir"):
        raw = str(cfg.get(key) or "").strip()
        if not raw:
            continue
        target = os.path.abspath(os.path.expanduser(raw))
        if os.path.isdir(target):
            out.append(target)
    return out


def run_scheduled(config=None, path=None, force=False, now=None):
    """Run one scheduled backup when due. Return a result dict."""
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    now = time.time() if now is None else float(now)
    hours = schedule_hours(cfg)
    if not force and hours <= 0:
        return {"ok": True, "skipped": True, "reason": "schedule disabled"}
    last = last_run(config=cfg, path=path)
    last_ts = float((last or {}).get("ts") or 0)
    if not force and last_ts and now < last_ts + hours * 3600:
        return {"ok": True, "skipped": True, "reason": "backup is not due",
                "next_run_at": last_ts + hours * 3600}
    directory = dbbackup._backup_dir(cfg)
    result = {"ok": True, "skipped": False, "ts": now,
              "database": None, "files": None, "errors": []}
    if bool(cfg.get("backup_include_db", True)):
        res = dbbackup.backup_database(backup_dir=directory, config=cfg,
                                       path=path)
        result["database"] = res
        if not res.get("ok"):
            result["ok"] = False
            result["errors"].append("database: " + str(res.get("error")))
    if bool(cfg.get("backup_include_files", True)):
        res = backup.create_backup(
            directory, sources=_file_sources(cfg),
            meta={"kind": "scheduled", "database": (
                (result.get("database") or {}).get("path") or "")})
        result["files"] = res
        if not res.get("ok"):
            result["ok"] = False
            result["errors"].append("files: " + str(res.get("error")))
    _set_last(result, config=cfg, path=path)
    try:
        audit.log("backup.scheduled", "ok" if result["ok"] else "failed",
                  "; ".join(result["errors"]), actor="scheduler",
                  path=path, config=cfg)
    except Exception:
        pass
    return result


def scheduler_loop(stop_event=None, config=None, path=None, poll_seconds=60):
    while stop_event is None or not stop_event.is_set():
        try:
            run_scheduled(config=config, path=path)
        except Exception:
            pass
        if stop_event is not None:
            stop_event.wait(poll_seconds)
        else:
            time.sleep(poll_seconds)


def start_scheduler(config=None, path=None, poll_seconds=60, stop_event=None):
    """Start one background scheduler thread. Safe to call more than once."""
    global _STARTED
    with _LOCK:
        if _STARTED:
            return None
        _STARTED = True
    thread = threading.Thread(
        target=scheduler_loop,
        kwargs={"config": config, "path": path, "poll_seconds": poll_seconds,
                "stop_event": stop_event},
        name="crdforge-backup-scheduler", daemon=True)
    thread.start()
    return thread


def format_status(data):
    lines = [
        f"schedule: {'enabled' if data['enabled'] else 'disabled'} "
        f"every {data['interval_hours']} hour(s)",
        f"backup_dir: {data['backup_dir']}",
        f"due: {'yes' if data['due'] else 'no'}",
    ]
    last = data.get("last")
    if last:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S",
                              time.localtime(float(last.get("ts") or 0)))
        lines.append(f"last run: {stamp} ok={last.get('ok')}")
        db_row = last.get("database") or {}
        if db_row.get("path"):
            lines.append(f"  database: {db_row['path']}")
        file_row = last.get("files") or {}
        if file_row.get("path"):
            lines.append(f"  files: {file_row['path']}")
    else:
        lines.append("last run: never")
    if data.get("next_run_at"):
        stamp = time.strftime("%Y-%m-%d %H:%M:%S",
                              time.localtime(float(data["next_run_at"])))
        lines.append(f"next run: {stamp}")
    return "\n".join(lines)

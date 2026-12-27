"""Global search over templates, manifests, notes, and audit entries."""
from __future__ import annotations

import os
import time

from sqlalchemy import select

from . import auth, config as config_mod, db, notes, templates, workspaces
from .models import AuditLog

TYPES = ("manifest", "template", "note", "audit")


def _snippet(text, query, width=120):
    raw = str(text or "")
    low = raw.lower()
    idx = low.find(query.lower())
    if idx < 0:
        line = next((ln.strip() for ln in raw.splitlines() if ln.strip()), "")
        return line[:width]
    start = max(0, idx - 40)
    end = min(len(raw), idx + len(query) + 80)
    out = raw[start:end].replace("\n", " ").strip()
    if start > 0:
        out = "..." + out
    if end < len(raw):
        out = out + "..."
    return out[:width]


def _norm_types(types):
    if not types:
        return list(TYPES)
    if isinstance(types, str):
        items = [x.strip().lower() for x in types.split(",") if x.strip()]
    else:
        items = [str(x).strip().lower() for x in types if str(x).strip()]
    return [x for x in items if x in TYPES] or list(TYPES)


def _manifest_roots(group=None, config=None):
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    if group:
        info = workspaces.get_group(group, config=cfg)
        return [info["workspace"]] if info and info.get("workspace") else []
    roots = []
    save_dir = str(cfg.get("save_dir") or "").strip()
    if save_dir and save_dir != ".":
        roots.append(os.path.abspath(os.path.expanduser(save_dir)))
    else:
        roots.append(os.getcwd())
    try:
        ws_home = workspaces.workspaces_home(cfg)
        if os.path.isdir(ws_home):
            roots.append(ws_home)
    except Exception:
        pass
    try:
        users_home = auth.users_home_base(None, cfg)
        if os.path.isdir(users_home):
            roots.append(users_home)
    except Exception:
        pass
    out = []
    for root in roots:
        if root not in out and os.path.isdir(root):
            out.append(root)
    return out


def _search_manifests(query, group=None, limit=100, config=None):
    results = []
    seen = set()
    scanned = 0
    max_files = 2000
    max_bytes = 1024 * 1024
    for root in _manifest_roots(group=group, config=config):
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
            for name in sorted(files):
                if scanned >= max_files:
                    return results
                if not name.lower().endswith((".yaml", ".yml")):
                    continue
                path = os.path.join(base, name)
                if path in seen:
                    continue
                seen.add(path)
                scanned += 1
                try:
                    if os.path.getsize(path) > max_bytes:
                        continue
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                except OSError:
                    continue
                if query in name.lower() or query in text.lower():
                    results.append({
                        "type": "manifest", "title": name, "path": path,
                        "snippet": _snippet(text if query in text.lower() else name, query),
                        "updated_at": os.path.getmtime(path),
                    })
                    if len(results) >= limit:
                        return results
    return results


def _search_templates(query, group=None, limit=100):
    results = []
    for tpl in templates.list_templates(group=group):
        hay = " ".join((tpl["name"], tpl["description"], tpl["body"])).lower()
        if query not in hay:
            continue
        results.append({
            "type": "template", "title": tpl["name"],
            "path": f"template:{tpl['name']}", "group": tpl["group"],
            "snippet": _snippet(tpl["body"] if query in tpl["body"].lower()
                                else tpl["description"] or tpl["name"], query),
            "updated_at": tpl["updated_at"],
        })
        if len(results) >= limit:
            break
    return results


def _search_notes(query, group=None, limit=100):
    results = []
    for row in notes.list_notes():
        hay = " ".join((row["path"], row["author"], row["note"])).lower()
        if query not in hay:
            continue
        results.append({
            "type": "note", "title": row["author"] or "note",
            "path": row["path"], "id": row["id"],
            "snippet": _snippet(row["note"], query),
            "updated_at": row["updated_at"],
        })
        if len(results) >= limit:
            break
    return results


def _search_audit(query, group=None, limit=100, config=None):
    results = []
    with db.session_scope(config=config) as session:
        rows = session.scalars(
            select(AuditLog).order_by(AuditLog.ts.desc()).limit(2000)).all()
    for row in rows:
        hay = " ".join((row.actor, row.action, row.target, row.detail)).lower()
        if query not in hay:
            continue
        results.append({
            "type": "audit", "title": row.action,
            "path": row.target or row.id, "id": row.id,
            "actor": row.actor, "action": row.action,
            "snippet": _snippet((row.detail or row.target) + f" ({row.actor})", query),
            "updated_at": row.ts,
        })
        if len(results) >= limit:
            break
    return results


def search(query, types=None, group=None, limit=100, config=None):
    """Search selected kinds and return a list of result rows."""
    needle = str(query or "").strip().lower()
    if not needle:
        return []
    wanted = _norm_types(types)
    limit = max(1, int(limit or 100))
    rows = []
    if "manifest" in wanted:
        rows.extend(_search_manifests(needle, group=group, limit=limit, config=config))
    if "template" in wanted:
        rows.extend(_search_templates(needle, group=group, limit=limit))
    if "note" in wanted:
        rows.extend(_search_notes(needle, group=group, limit=limit))
    if "audit" in wanted:
        rows.extend(_search_audit(needle, group=group, limit=limit, config=config))
    rows.sort(key=lambda r: float(r.get("updated_at") or 0), reverse=True)
    return rows[:limit]


def format_results(rows):
    if not rows:
        return "no matches"
    lines = []
    for row in rows:
        stamp = ""
        if row.get("updated_at"):
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(float(row["updated_at"])))
        lines.append(f"{row['type']:<8} {row['title']}  {row['path']}")
        lines.append(f"         {stamp}  {row['snippet']}")
    return "\n".join(lines)

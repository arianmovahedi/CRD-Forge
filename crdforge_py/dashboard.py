"""Team dashboard: quota use, pending approvals, and drift per team."""
from __future__ import annotations

import json
import time

from sqlalchemy import select

from . import approvals, db, drift, teamquota, workspaces
from .models import TeamDrift


def _drift_row(row):
    if row is None:
        return None
    try:
        rows = json.loads(row.rows or "[]")
    except Exception:
        rows = []
    return {
        "group": row.group_name, "context": row.context,
        "directory": row.directory, "changed": row.changed,
        "in_sync": row.in_sync, "missing": row.missing,
        "error": row.error, "rows": rows, "scanned_at": row.scanned_at,
    }


def get_team_drift(group, path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        return _drift_row(session.get(TeamDrift, workspaces._key(group, "group")))


def scan_team_drift(group, context=None, path=None, config=None, actor="cli"):
    """Run a drift scan for one group workspace and save the summary."""
    info = workspaces.get_group(group, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {group}")
    result = drift.scan(context, info["workspace"])
    counts = result.get("counts") or {}
    rows = [{"name": r.get("name", ""), "path": r.get("path", ""),
             "status": r.get("status", ""), "detail": r.get("detail", "")}
            for r in (result.get("rows") or [])]
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(TeamDrift, info["name"])
        if row is None:
            row = TeamDrift(group_name=info["name"], scanned_at=now)
            session.add(row)
        row.context = str(context or "")
        row.directory = info["workspace"]
        row.in_sync = int(counts.get("in-sync") or 0)
        row.changed = int(counts.get("changed") or 0)
        row.missing = int(counts.get("missing") or 0)
        row.error = int(counts.get("error") or 0)
        row.rows = json.dumps(rows)
        row.scanned_at = now
    return get_team_drift(info["name"], path=path, config=config)


def team_summary(group, path=None, config=None):
    info = workspaces.get_group(group, path=path, config=config)
    if info is None:
        return None
    key = info["name"]
    try:
        quota = teamquota.check_quota(key, path=path, config=config)
    except ValueError:
        quota = {"group": key, "quota": None, "usage": {}, "checks": [],
                 "ok": True}
    pending = approvals.list_requests(status="pending", group=key,
                                      path=path, config=config)
    drift_row = get_team_drift(key, path=path, config=config)
    worst = 0
    for check in quota.get("checks") or []:
        if check.get("percent") is not None:
            worst = max(worst, int(check["percent"]))
    return {
        "group": key, "members": len(info.get("members") or []),
        "workspace": info.get("workspace") or "",
        "quota": quota,
        "quota_worst_percent": worst,
        "quota_ok": bool(quota.get("ok", True)),
        "pending_approvals": len(pending),
        "pending_approval_rows": pending,
        "drift": drift_row,
    }


def team_dashboard(path=None, config=None):
    """Return dashboard rows for all teams."""
    teams = []
    for group in workspaces.list_groups(path=path, config=config):
        summary = team_summary(group["name"], path=path, config=config)
        if summary is not None:
            teams.append(summary)
    totals = {
        "teams": len(teams),
        "pending_approvals": sum(t["pending_approvals"] for t in teams),
        "quota_over": sum(
            1 for t in teams if any(not c.get("ok", True)
                                    for c in (t["quota"].get("checks") or []))),
        "drift_teams": sum(1 for t in teams
                           if t["drift"] and
                           (t["drift"]["changed"] + t["drift"]["missing"] +
                            t["drift"]["error"]) > 0),
    }
    return {"generated_at": time.time(), "totals": totals, "teams": teams}


def format_dashboard(data):
    lines = [
        f"teams: {data['totals']['teams']}  "
        f"pending approvals: {data['totals']['pending_approvals']}  "
        f"quota over: {data['totals']['quota_over']}  "
        f"drift teams: {data['totals']['drift_teams']}",
    ]
    for team in data.get("teams") or []:
        quota = team["quota"]
        checks = ", ".join(c.get("message", "") for c in quota.get("checks") or [])
        drift_row = team.get("drift")
        if drift_row:
            drift_text = (f"changed={drift_row['changed']} "
                          f"missing={drift_row['missing']} "
                          f"error={drift_row['error']} "
                          f"in-sync={drift_row['in_sync']}")
        else:
            drift_text = "not scanned"
        lines.append(
            f"{team['group']:<18} pending={team['pending_approvals']:<3} "
            f"quota={'OK' if team['quota_ok'] else 'OVER'} "
            f"({team['quota_worst_percent']}%)  drift: {drift_text}")
        if checks:
            lines.append("  " + checks)
    return "\n".join(lines)

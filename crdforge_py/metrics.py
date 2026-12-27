"""Small Prometheus text exporter and health checks for the web apps."""
from __future__ import annotations

import threading
import time

from sqlalchemy import func, select

from . import db
from .models import (ApiToken, ApplyVersion, AuditLog, ChangeRequest, Group,
                     ManifestNote, TeamQuota, Template, User)

_START = time.time()
_LOCK = threading.Lock()
_HTTP = {}


def inc_http(service, method="GET", status=200):
    key = (str(service or "web"), str(method or "GET").upper(), int(status or 0))
    with _LOCK:
        _HTTP[key] = _HTTP.get(key, 0) + 1


def http_counts():
    with _LOCK:
        return dict(_HTTP)


def _escape(text):
    return str(text).replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n")


def _line(name, help_text, value, labels=""):
    out = [f"# HELP {name} {help_text}", f"# TYPE {name} gauge"]
    out.append(f"{name}{labels} {value}")
    return out


def _db_counts(config=None):
    with db.session_scope(config=config) as session:
        def count(model, *filters):
            query = select(func.count()).select_from(model)
            for condition in filters:
                query = query.where(condition)
            return int(session.scalar(query) or 0)
        now = time.time()
        return {
            "users": count(User),
            "users_disabled": count(User, User.disabled == 1),
            "groups": count(Group),
            "templates": count(Template),
            "approvals": count(ChangeRequest),
            "approvals_pending": count(ChangeRequest, ChangeRequest.status == "pending"),
            "notes": count(ManifestNote),
            "audit_entries": count(AuditLog),
            "api_tokens_active": count(
                ApiToken, ApiToken.revoked_at == 0, ApiToken.expires_at > now),
            "apply_versions": count(ApplyVersion),
            "team_quotas": count(TeamQuota),
        }


def health(service="web", config=None):
    """Return a health payload after a small database check."""
    payload = {"ok": True, "service": service, "version": "0.1.0"}
    try:
        with db.session_scope(config=config) as session:
            session.execute(select(1)).first()
        payload["database"] = "ok"
    except Exception as exc:
        payload["ok"] = False
        payload["database"] = "error"
        payload["error"] = str(exc)
    return payload


def render(service="web", config=None):
    """Return Prometheus text for one service."""
    counts = _db_counts(config)
    labels = f'{{service="{_escape(service)}"}}'
    lines = [
        "# HELP crdforge_info Build information for crdforge.",
        "# TYPE crdforge_info gauge",
        f'crdforge_info{{service="{_escape(service)}",version="0.1.0"}} 1',
        "# HELP crdforge_uptime_seconds Seconds since this process started.",
        "# TYPE crdforge_uptime_seconds gauge",
        f"crdforge_uptime_seconds{labels} {max(0.0, time.time() - _START):.3f}",
    ]
    helps = {
        "users": "Total login users.",
        "users_disabled": "Disabled login users.",
        "groups": "Team groups.",
        "templates": "Saved templates.",
        "approvals": "Approval requests.",
        "approvals_pending": "Pending approval requests.",
        "notes": "Manifest notes.",
        "audit_entries": "Audit log entries.",
        "api_tokens_active": "Active API tokens.",
        "apply_versions": "Recorded applied manifest versions.",
        "team_quotas": "Team quotas.",
    }
    for key, help_text in helps.items():
        lines.extend(_line(f"crdforge_{key}", help_text, counts.get(key, 0)))
    lines.extend([
        "# HELP crdforge_http_requests_total HTTP requests handled by the web app.",
        "# TYPE crdforge_http_requests_total counter",
    ])
    for (svc, method, status), n in sorted(http_counts().items()):
        lines.append(
            f'crdforge_http_requests_total{{service="{_escape(svc)}",'
            f'method="{_escape(method)}",status="{status}"}} {n}')
    return "\n".join(lines) + "\n"

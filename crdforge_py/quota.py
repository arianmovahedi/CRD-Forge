"""Namespace ResourceQuota usage parsing and rows."""
from __future__ import annotations

import re

_SUFFIXES = {
    "": 1.0,
    "n": 1e-9, "u": 1e-6, "m": 1e-3,
    "k": 1e3, "M": 1e6, "G": 1e9, "T": 1e12, "P": 1e15, "E": 1e18,
    "Ki": 1024.0, "Mi": 1024.0 ** 2, "Gi": 1024.0 ** 3,
    "Ti": 1024.0 ** 4, "Pi": 1024.0 ** 5, "Ei": 1024.0 ** 6,
}
_QTY_RE = re.compile(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([a-zA-Z]*)\s*$")


def parse_quantity(text):
    """Parse a Kubernetes quantity into a float, or return None."""
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return float(text)
    m = _QTY_RE.match(str(text or ""))
    if not m:
        return None
    num = float(m.group(1))
    suffix = m.group(2)
    if suffix not in _SUFFIXES:
        return None
    return num * _SUFFIXES[suffix]


def percent(used, hard):
    """Return used/hard as 0..100+ int, or None when it cannot be computed."""
    u = parse_quantity(used)
    h = parse_quantity(hard)
    if u is None or h is None or h <= 0:
        return None
    return int(round((u / h) * 100.0))


def level(pct):
    if pct is None:
        return "unknown"
    if pct >= 100:
        return "full"
    if pct >= 80:
        return "warn"
    return "ok"


def row_from_quota(item):
    """Return one row for a ResourceQuota object from kubectl JSON."""
    meta = item.get("metadata") if isinstance(item, dict) else {}
    meta = meta if isinstance(meta, dict) else {}
    status = item.get("status") if isinstance(item, dict) else {}
    status = status if isinstance(status, dict) else {}
    hard = status.get("hard") if isinstance(status.get("hard"), dict) else {}
    used = status.get("used") if isinstance(status.get("used"), dict) else {}
    entries = []
    worst = 0
    known = False
    for resource in sorted(set(hard) | set(used)):
        h = hard.get(resource, "")
        u = used.get(resource, "0")
        pct = percent(u, h)
        lvl = level(pct)
        if pct is not None:
            known = True
            worst = max(worst, pct)
        entries.append({
            "resource": str(resource), "used": str(u), "hard": str(h),
            "percent": pct, "level": lvl,
        })
    labels = meta.get("labels") if isinstance(meta.get("labels"), dict) else {}
    return {
        "namespace": str(meta.get("namespace") or ""),
        "name": str(meta.get("name") or ""),
        "team": str(labels.get("crdforge.io/team") or ""),
        "labels": {str(k): str(v) for k, v in labels.items()},
        "entries": entries,
        "worst": worst if known else None,
        "level": level(worst) if known else "unknown",
    }


def rows_from_items(items):
    rows = []
    for item in items or []:
        if isinstance(item, dict):
            rows.append(row_from_quota(item))
    rows.sort(key=lambda r: (r["namespace"], r["name"]))
    return rows

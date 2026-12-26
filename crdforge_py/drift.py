"""Folder drift view: compare saved manifests with live cluster objects."""
from __future__ import annotations

from . import cluster, manifestlib


def classify(result):
    """Return (status, detail) for one kubectl diff result.

    Status is ``in-sync``, ``changed``, ``missing``, or ``error``.
    """
    out = (getattr(result, "out", "") or "").strip()
    err = (getattr(result, "err", "") or "").strip()
    low = err.lower()
    if "not found" in low or "notfound" in low:
        first = next((ln.strip() for ln in err.splitlines() if ln.strip()), err)
        return "missing", first
    if not getattr(result, "ok", False):
        first = next((ln.strip() for ln in (err or out).splitlines() if ln.strip()),
                     "diff failed")
        return "error", first
    if out:
        lines = [ln for ln in out.splitlines() if ln.strip()]
        return "changed", f"{len(lines)} diff line(s)"
    return "in-sync", "no differences"


def scan(context, directory):
    """Compare all manifests in ``directory`` with the cluster."""
    files = manifestlib.list_manifests(directory)
    rows = []
    for item in files:
        res = cluster.diff_manifest(context, item["path"])
        status, detail = classify(res)
        rows.append({
            "name": item["name"],
            "path": item["path"],
            "status": status,
            "detail": detail,
            "output": "\n".join(x for x in ((res.out or "").strip(),
                                             (res.err or "").strip()) if x),
        })
    counts = {"in-sync": 0, "changed": 0, "missing": 0, "error": 0}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {"directory": directory, "rows": rows, "counts": counts,
            "changed": counts["changed"] + counts["missing"] + counts["error"]}

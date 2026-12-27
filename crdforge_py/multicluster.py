"""Multi-cluster summary dashboard."""
from __future__ import annotations

from . import cluster


def dashboard(contexts=None):
    """Collect summary rows for several kubeconfig contexts."""
    found = cluster.list_contexts()
    names = list(contexts) if contexts else list(found.get("contexts") or [])
    current = found.get("current")
    rows = []
    totals = {"contexts": len(names), "ok": 0, "nodes": 0, "ready_nodes": 0,
              "namespaces": 0, "pods": 0, "running_pods": 0, "problem_pods": 0,
              "workloads": 0}
    for name in names:
        snap = cluster.cluster_overview(name)
        ok = bool(snap.get("ok"))
        pods = snap.get("pods") or {}
        workloads = sum((snap.get("workloads") or {}).values())
        row = {
            "context": name,
            "current": name == current,
            "ok": ok,
            "error": snap.get("error"),
            "version": snap.get("version") or "unknown",
            "nodes": snap.get("node_count") or 0,
            "ready_nodes": snap.get("ready_nodes") or 0,
            "namespaces": snap.get("namespace_count") or 0,
            "pods": pods.get("total") or 0,
            "running_pods": pods.get("running") or 0,
            "pending_pods": pods.get("pending") or 0,
            "failed_pods": pods.get("failed") or 0,
            "problem_pods": len(snap.get("problem_pods") or []),
            "restarts": snap.get("pod_restarts") or 0,
            "workloads": workloads,
            "cpu_pct": (snap.get("summary") or {}).get("cpu_pct"),
            "mem_pct": (snap.get("summary") or {}).get("mem_pct"),
        }
        rows.append(row)
        if ok:
            totals["ok"] += 1
        totals["nodes"] += row["nodes"]
        totals["ready_nodes"] += row["ready_nodes"]
        totals["namespaces"] += row["namespaces"]
        totals["pods"] += row["pods"]
        totals["running_pods"] += row["running_pods"]
        totals["problem_pods"] += row["problem_pods"]
        totals["workloads"] += row["workloads"]
    return {
        "ok": bool(rows) and totals["ok"] == len(rows),
        "current": current,
        "contexts": rows,
        "totals": totals,
        "error": found.get("error"),
    }


def format_dashboard(data):
    rows = (data or {}).get("contexts") or []
    if not rows:
        return "no kubeconfig contexts found" + (f": {data.get('error')}" if data.get("error") else "")
    lines = [
        f"{'CTX':2} {'CONTEXT':28} {'STATUS':7} {'VERSION':12} {'NODES':7} {'NS':4} {'PODS':6} {'RUN':5} {'BAD':4} {'RESTARTS':8} {'CPU%':6} {'MEM%':6}",
    ]
    for r in rows:
        mark = "*" if r["current"] else ""
        status = "OK" if r["ok"] else "FAIL"
        version = str(r["version"])[:12]
        nodes = f"{r['ready_nodes']}/{r['nodes']}"
        cpu = "-" if r["cpu_pct"] is None else str(r["cpu_pct"])
        mem = "-" if r["mem_pct"] is None else str(r["mem_pct"])
        lines.append(
            f"{mark:2} {str(r['context'])[:28]:28} {status:7} {version:12} "
            f"{nodes:7} {r['namespaces']:<4} {r['pods']:<6} {r['running_pods']:<5} "
            f"{r['problem_pods']:<4} {r['restarts']:<8} {cpu:<6} {mem:<6}")
    totals = data.get("totals") or {}
    lines.append(
        f"total: {totals.get('contexts', 0)} contexts, {totals.get('ok', 0)} reachable, "
        f"{totals.get('nodes', 0)} nodes, {totals.get('pods', 0)} pods, "
        f"{totals.get('problem_pods', 0)} problem pods")
    return "\n".join(lines)

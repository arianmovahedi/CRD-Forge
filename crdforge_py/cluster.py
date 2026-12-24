"""Live cluster helpers: contexts, dashboard data, logs, import, apply, diff.

All kubectl and helm calls go through this module so tests can patch a
single runner.  Every helper returns plain data and never raises for a
missing binary.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass


@dataclass
class RunResult:
    ok: bool
    out: str = ""
    err: str = ""
    code: int = 0
    missing: bool = False


def _run(binary, args, timeout=25):
    try:
        p = subprocess.run([binary] + list(args), capture_output=True, text=True,
                           timeout=timeout)
    except FileNotFoundError:
        return RunResult(False, "", f"{binary} is not installed or not on PATH",
                         code=127, missing=True)
    except subprocess.TimeoutExpired:
        return RunResult(False, "", f"{binary} timed out after {timeout}s", code=124)
    except OSError as exc:
        return RunResult(False, "", str(exc), code=1)
    err = (p.stderr or "").strip()
    return RunResult(p.returncode == 0, p.stdout or "", err, p.returncode)


def run(args, timeout=25):
    """Run kubectl with args -> RunResult."""
    return _run("kubectl", args, timeout)


def _ctx_args(context):
    return ["--context", context] if context else []


def list_contexts():
    """Return {'contexts': [names], 'current': name|None, 'error': msg|None}."""
    r = run(["config", "get-contexts", "-o", "name"])
    if not r.ok:
        return {"contexts": [], "current": None, "error": r.err or "no kubeconfig"}
    names = [ln.strip() for ln in r.out.splitlines() if ln.strip()]
    cur = run(["config", "current-context"])
    current = cur.out.strip() if cur.ok else ""
    return {"contexts": names, "current": current or None, "error": None}


def current_context():
    r = run(["config", "current-context"])
    if r.ok and r.out.strip():
        return r.out.strip()
    return ""


def _json(args):
    r = run(args)
    if not r.ok:
        return None, r
    try:
        return json.loads(r.out or "{}"), r
    except (ValueError, TypeError) as exc:
        return None, RunResult(False, r.out, f"could not parse kubectl output: {exc}")


def _parse_usage(text):
    lines = []
    for raw in (text or "").splitlines():
        parts = raw.split()
        if len(parts) >= 3:
            name, cpu, mem = parts[0], parts[1], parts[2]
            pct = parts[3] if len(parts) > 3 else ""
            lines.append(f"{name}  cpu {cpu}  mem {mem}" + (f"  {pct}" if pct else ""))
    return lines


def cluster_overview(context=None):
    """Collect a dashboard snapshot for the selected context."""
    ctx = _ctx_args(context)
    data = {
        "ok": True, "error": None, "context": context or current_context(),
        "version": "unknown", "namespaces": [], "namespace_count": 0,
        "nodes": [], "node_count": 0, "ready_nodes": 0,
        "pods": {"total": 0, "running": 0, "pending": 0, "failed": 0,
                 "succeeded": 0, "other": 0},
        "usage": [], "usage_available": False, "usage_error": None,
        "cluster_ip": "",
    }

    ver, r = _json(["version", "-o", "json"] + ctx)
    if ver and isinstance(ver.get("serverVersion"), dict):
        data["version"] = ver["serverVersion"].get("gitVersion") or "unknown"
    elif not r.ok and not r.missing:
        data["error"] = r.err or "could not read the server version"

    ns, r = _json(["get", "namespaces", "-o", "json"] + ctx)
    if ns is not None:
        data["namespaces"] = sorted(
            str(item.get("metadata", {}).get("name", ""))
            for item in ns.get("items", []) if isinstance(item, dict)
        )
        data["namespaces"] = [n for n in data["namespaces"] if n]
        data["namespace_count"] = len(data["namespaces"])
    elif r.missing:
        data["ok"] = False
        data["error"] = r.err
        return data
    elif not r.ok:
        data["ok"] = False
        data["error"] = r.err or "could not list namespaces"
        return data

    nodes, r = _json(["get", "nodes", "-o", "json"] + ctx)
    if nodes is not None:
        rows = []
        for item in nodes.get("items", []):
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            status = item.get("status") or {}
            ready = False
            for cond in status.get("conditions", []) or []:
                if cond.get("type") == "Ready" and cond.get("status") == "True":
                    ready = True
            info = status.get("nodeInfo") or {}
            rows.append({
                "name": meta.get("name", ""),
                "ready": ready,
                "kubelet": info.get("kubeletVersion", ""),
                "os": info.get("osImage", ""),
            })
        data["nodes"] = rows
        data["node_count"] = len(rows)
        data["ready_nodes"] = sum(1 for n in rows if n["ready"])

    pods, r = _json(["get", "pods", "-A", "-o", "json"] + ctx)
    if pods is not None:
        for item in pods.get("items", []):
            if not isinstance(item, dict):
                continue
            phase = str((item.get("status") or {}).get("phase") or "Unknown").lower()
            counts = data["pods"]
            counts["total"] += 1
            if phase in ("running", "pending", "failed", "succeeded"):
                counts[phase] += 1
            else:
                counts["other"] += 1

    top = run(["top", "nodes", "--no-headers"] + ctx)
    if top.ok:
        data["usage"] = _parse_usage(top.out)
        data["usage_available"] = bool(data["usage"])
    else:
        data["usage_error"] = top.err or "metrics are not available"

    return data


def list_pods(context=None):
    """Return {'pods': [...], 'error': msg|None} for every namespace."""
    pods, r = _json(["get", "pods", "-A", "-o", "json"] + _ctx_args(context))
    if pods is None:
        return {"pods": [], "error": r.err or "could not list pods"}
    rows = []
    for item in pods.get("items", []):
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        status = item.get("status") or {}
        spec = item.get("spec") or {}
        restarts = 0
        containers = []
        for cs in status.get("containerStatuses", []) or []:
            restarts += int(cs.get("restartCount") or 0)
            containers.append(str(cs.get("name") or ""))
        if not containers:
            containers = [str(c.get("name") or "")
                          for c in spec.get("containers", []) or [] if isinstance(c, dict)]
        rows.append({
            "name": str(meta.get("name") or ""),
            "namespace": str(meta.get("namespace") or "default"),
            "phase": str(status.get("phase") or "Unknown"),
            "restarts": restarts,
            "node": str(spec.get("nodeName") or ""),
            "containers": [c for c in containers if c],
        })
    rows.sort(key=lambda x: (x["namespace"], x["name"]))
    return {"pods": rows, "error": None}


def pod_logs(context, namespace, name, tail=200, container=None, previous=False):
    args = ["logs", name, "-n", namespace, "--tail", str(tail)]
    if container:
        args += ["-c", container]
    if previous:
        args.append("--previous")
    args += _ctx_args(context)
    return run(args, timeout=30)


def get_object(context, kind, name, namespace=None):
    args = ["get", kind, name, "-o", "yaml"]
    if namespace:
        args += ["-n", namespace]
    args += _ctx_args(context)
    return run(args)


def apply_manifest(context, path):
    args = ["apply", "-f", path] + _ctx_args(context)
    return run(args, timeout=60)


def diff_manifest(context, path):
    args = ["diff", "-f", path] + _ctx_args(context)
    r = run(args, timeout=60)
    # kubectl diff exits 1 when there are differences, 0 when there are none.
    if r.code in (0, 1) and not r.missing:
        return RunResult(True, r.out, r.err, r.code)
    return r


def helm_apply(context, release, chart_dir, namespace=None):
    args = ["upgrade", "--install", release, chart_dir]
    if context:
        args += ["--kube-context", context]
    if namespace:
        args += ["-n", namespace, "--create-namespace"]
    return _run("helm", args, timeout=120)

"""Live cluster helpers: contexts, dashboard data, logs, import, apply, diff.

All kubectl and helm calls go through this module so tests can patch a
single runner.  Every helper returns plain data and never raises for a
missing binary.
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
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


def _pct_number(text):
    try:
        return max(0.0, min(100.0, float(str(text).strip().rstrip("%"))))
    except (TypeError, ValueError):
        return None


def _parse_usage(text):
    lines = []
    for raw in (text or "").splitlines():
        parts = raw.split()
        if len(parts) >= 3:
            name, cpu, mem = parts[0], parts[1], parts[2]
            pct = parts[3] if len(parts) > 3 else ""
            extra = ("  " + " ".join(parts[3:])) if len(parts) > 3 else ""
            lines.append(f"{name}  cpu {cpu}  mem {mem}{extra}")
    return lines


def _parse_node_usage(text):
    rows = []
    for raw in (text or "").splitlines():
        parts = raw.split()
        if len(parts) < 5:
            continue
        name, cpu, cpu_txt, mem, mem_txt = parts[:5]
        rows.append({
            "name": name,
            "cpu": cpu,
            "cpu_text": cpu_txt,
            "cpu_pct": _pct_number(cpu_txt),
            "mem": mem,
            "mem_text": mem_txt,
            "mem_pct": _pct_number(mem_txt),
        })
    return rows


def _parse_pod_usage(text):
    rows = []
    for raw in (text or "").splitlines():
        parts = raw.split()
        if len(parts) < 4:
            continue
        name, cpu, mem = parts[0], parts[1], parts[2]
        ns = parts[3] if len(parts) > 3 else ""
        rows.append({"name": name, "namespace": ns, "cpu": cpu, "mem": mem})
    return rows


def _node_row(item):
    meta = item.get("metadata") or {}
    spec = item.get("spec") or {}
    status = item.get("status") or {}
    labels = meta.get("labels") or {}
    roles = sorted(
        k.split("/", 1)[1] for k in labels
        if isinstance(k, str) and k.startswith("node-role.kubernetes.io/")
        and k.split("/", 1)[1]
    )
    conditions = {}
    ready = False
    for cond in status.get("conditions", []) or []:
        if not isinstance(cond, dict):
            continue
        ctype = str(cond.get("type") or "")
        cstatus = str(cond.get("status") or "")
        conditions[ctype] = cstatus
        if ctype == "Ready" and cstatus == "True":
            ready = True
    addresses = {}
    for addr in status.get("addresses", []) or []:
        if isinstance(addr, dict) and addr.get("type") and addr.get("address"):
            addresses[str(addr["type"])] = str(addr["address"])
    capacity = status.get("capacity") or {}
    allocatable = status.get("allocatable") or {}
    info = status.get("nodeInfo") or {}
    taints = []
    for taint in spec.get("taints", []) or []:
        if isinstance(taint, dict) and taint.get("key"):
            effect = taint.get("effect")
            taints.append(str(taint["key"]) + (f":{effect}" if effect else ""))
    return {
        "name": meta.get("name", ""),
        "ready": ready,
        "roles": roles or ["worker"],
        "internal_ip": addresses.get("InternalIP", ""),
        "external_ip": addresses.get("ExternalIP", ""),
        "kubelet": info.get("kubeletVersion", ""),
        "os": info.get("osImage", ""),
        "os_name": info.get("operatingSystem", ""),
        "kernel": info.get("kernelVersion", ""),
        "runtime": info.get("containerRuntimeVersion", ""),
        "architecture": info.get("architecture", ""),
        "cpu_capacity": str(capacity.get("cpu") or ""),
        "mem_capacity": str(capacity.get("memory") or ""),
        "pods_capacity": str(capacity.get("pods") or ""),
        "cpu_allocatable": str(allocatable.get("cpu") or ""),
        "mem_allocatable": str(allocatable.get("memory") or ""),
        "pods_allocatable": str(allocatable.get("pods") or ""),
        "unschedulable": bool(spec.get("unschedulable")),
        "taints": taints,
        "pressure": [
            name for name in ("MemoryPressure", "DiskPressure", "PIDPressure")
            if conditions.get(name) == "True"
        ],
    }


def cluster_overview(context=None):
    """Collect a dashboard snapshot for the selected context."""
    ctx = _ctx_args(context)
    data = {
        "ok": True, "error": None, "context": context or current_context(),
        "version": "unknown", "server": {},
        "namespaces": [], "namespace_count": 0,
        "nodes": [], "node_count": 0, "ready_nodes": 0,
        "pods": {"total": 0, "running": 0, "pending": 0, "failed": 0,
                 "succeeded": 0, "other": 0},
        "pod_namespace_counts": {}, "problem_pods": [],
        "pod_restarts": 0, "pod_crashloop": 0,
        "workloads": {},
        "usage": [], "node_usage": [], "usage_available": False,
        "usage_error": None,
        "top_pods": [], "top_pods_available": False, "top_pods_error": None,
        "summary": {"cpu_pct": None, "mem_pct": None},
        "cluster_ip": "",
    }

    ver, r = _json(["version", "-o", "json"] + ctx)
    if ver and isinstance(ver.get("serverVersion"), dict):
        sv = ver["serverVersion"]
        data["version"] = sv.get("gitVersion") or "unknown"
        data["server"] = {
            "gitVersion": data["version"],
            "platform": sv.get("platform") or "",
            "gitCommit": sv.get("gitCommit") or "",
            "goVersion": sv.get("goVersion") or "",
        }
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
            rows.append(_node_row(item))
        data["nodes"] = rows
        data["node_count"] = len(rows)
        data["ready_nodes"] = sum(1 for n in rows if n["ready"])

    pods, r = _json(["get", "pods", "-A", "-o", "json"] + ctx)
    if pods is not None:
        ns_counts = {}
        for item in pods.get("items", []):
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            status = item.get("status") or {}
            phase_raw = str(status.get("phase") or "Unknown")
            phase = phase_raw.lower()
            counts = data["pods"]
            counts["total"] += 1
            if phase in ("running", "pending", "failed", "succeeded"):
                counts[phase] += 1
            else:
                counts["other"] += 1
            namespace = str(meta.get("namespace") or "default")
            ns_counts[namespace] = ns_counts.get(namespace, 0) + 1
            restarts = 0
            crashloop = False
            for cs in status.get("containerStatuses", []) or []:
                if not isinstance(cs, dict):
                    continue
                restarts += int(cs.get("restartCount") or 0)
                waiting = (cs.get("state") or {}).get("waiting") or {}
                if waiting.get("reason") == "CrashLoopBackOff":
                    crashloop = True
            data["pod_restarts"] += restarts
            if crashloop:
                data["pod_crashloop"] += 1
            if (phase != "running" and phase != "succeeded") or crashloop or restarts > 0:
                if len(data["problem_pods"]) < 12:
                    data["problem_pods"].append({
                        "name": str(meta.get("name") or ""),
                        "namespace": namespace,
                        "phase": phase_raw,
                        "restarts": restarts,
                        "crashloop": crashloop,
                    })
        data["pod_namespace_counts"] = dict(sorted(
            ns_counts.items(), key=lambda kv: (-kv[1], kv[0])))

    workloads, r = _json([
        "get", "deployments,statefulsets,daemonsets,jobs,cronjobs,services,ingresses",
        "-A", "-o", "json"] + ctx)
    if workloads is not None:
        counts = {}
        for item in workloads.get("items", []):
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "").strip()
            if kind:
                counts[kind] = counts.get(kind, 0) + 1
        data["workloads"] = dict(sorted(counts.items()))

    top = run(["top", "nodes", "--no-headers"] + ctx)
    if top.ok:
        data["usage"] = _parse_usage(top.out)
        data["node_usage"] = _parse_node_usage(top.out)
        data["usage_available"] = bool(data["usage"])
        cpu_vals = [u["cpu_pct"] for u in data["node_usage"] if u["cpu_pct"] is not None]
        mem_vals = [u["mem_pct"] for u in data["node_usage"] if u["mem_pct"] is not None]
        data["summary"] = {
            "cpu_pct": round(sum(cpu_vals) / len(cpu_vals), 1) if cpu_vals else None,
            "mem_pct": round(sum(mem_vals) / len(mem_vals), 1) if mem_vals else None,
        }
    else:
        data["usage_error"] = top.err or "metrics are not available"

    top_pods = run(["top", "pods", "-A", "--no-headers"] + ctx)
    if top_pods.ok:
        data["top_pods"] = _parse_pod_usage(top_pods.out)
        data["top_pods_available"] = bool(data["top_pods"])
    else:
        data["top_pods_error"] = top_pods.err or "pod metrics are not available"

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


def dry_run_manifest(context, path):
    """Server-side dry run of a manifest file."""
    args = ["apply", "--dry-run=server", "-f", path] + _ctx_args(context)
    return run(args, timeout=60)


def diff_manifest(context, path):
    args = ["diff", "-f", path] + _ctx_args(context)
    r = run(args, timeout=60)
    # kubectl diff exits 1 when there are differences, 0 when there are none.
    if r.code in (0, 1) and not r.missing:
        return RunResult(True, r.out, r.err, r.code)
    return r


def helm_apply(context, release, chart_dir, namespace=None, dry_run=False):
    args = ["upgrade", "--install", release, chart_dir]
    if context:
        args += ["--kube-context", context]
    if namespace:
        args += ["-n", namespace, "--create-namespace"]
    if dry_run:
        args.append("--dry-run=server")
    return _run("helm", args, timeout=120)


# ---- resource lists, actions, events, port-forward ------------------------

NAMESPACED_KINDS = {
    "pods", "deployments", "statefulsets", "daemonsets", "replicasets",
    "services", "configmaps", "secrets", "jobs", "cronjobs", "ingresses",
}

KIND_SINGULAR = {
    "pods": "pod", "deployments": "deployment", "statefulsets": "statefulset",
    "daemonsets": "daemonset", "replicasets": "replicaset", "services": "service",
    "configmaps": "configmap", "secrets": "secret", "jobs": "job",
    "cronjobs": "cronjob", "ingresses": "ingress", "nodes": "node",
}


def list_namespaces(context=None):
    """Return {'namespaces': [names], 'error': msg|None}."""
    data, r = _json(["get", "namespaces", "-o", "json"] + _ctx_args(context))
    if data is None:
        return {"namespaces": [], "error": r.err or "could not list namespaces"}
    names = sorted(str((i.get("metadata") or {}).get("name") or "")
                   for i in data.get("items", []) if isinstance(i, dict))
    return {"namespaces": [n for n in names if n], "error": None}


def _resource_row(kind, item):
    meta = item.get("metadata") or {}
    spec = item.get("spec") or {}
    status = item.get("status") or {}
    name = str(meta.get("name") or "")
    ns = str(meta.get("namespace") or "")
    row = {"name": name, "namespace": ns, "status": "", "detail": "",
           "containers": [], "replicas": None, "node": "", "restarts": 0}
    if kind == "pods":
        row["status"] = str(status.get("phase") or "Unknown")
        restarts = 0
        containers = []
        for cs in status.get("containerStatuses", []) or []:
            if not isinstance(cs, dict):
                continue
            restarts += int(cs.get("restartCount") or 0)
            cname = str(cs.get("name") or "")
            if cname:
                containers.append(cname)
        if not containers:
            containers = [str(c.get("name") or "")
                          for c in spec.get("containers", []) or []
                          if isinstance(c, dict) and c.get("name")]
        row["restarts"] = restarts
        row["containers"] = containers
        row["node"] = str(spec.get("nodeName") or "")
        row["detail"] = f"restarts:{restarts}" + (f"  node:{row['node']}" if row["node"] else "")
    elif kind in ("deployments", "statefulsets", "daemonsets", "replicasets"):
        desired = spec.get("replicas")
        desired = int(desired) if isinstance(desired, int) and not isinstance(desired, bool) else 1
        ready = status.get("readyReplicas")
        ready = int(ready) if isinstance(ready, int) and not isinstance(ready, bool) else 0
        row["replicas"] = desired
        row["status"] = f"{ready}/{desired}"
        row["detail"] = f"ready {ready}/{desired}"
    elif kind == "services":
        row["status"] = str(spec.get("type") or "ClusterIP")
        ports = []
        for p in spec.get("ports", []) or []:
            if isinstance(p, dict) and p.get("port") is not None:
                ports.append(str(p["port"]))
        row["detail"] = ("ports:" + ",".join(ports)) if ports else str(spec.get("clusterIP") or "")
    elif kind == "nodes":
        ready = False
        for cond in status.get("conditions", []) or []:
            if isinstance(cond, dict) and cond.get("type") == "Ready" and cond.get("status") == "True":
                ready = True
        row["status"] = "Ready" if ready else "NotReady"
        info = status.get("nodeInfo") or {}
        row["detail"] = str(info.get("kubeletVersion") or "")
    elif kind == "jobs":
        succeeded = status.get("succeeded") or 0
        completions = spec.get("completions")
        row["status"] = "Complete" if succeeded else "Running"
        row["detail"] = f"succeeded {succeeded}" + (f"/{completions}" if completions else "")
    elif kind == "cronjobs":
        row["status"] = "Suspended" if spec.get("suspend") else "Active"
        row["detail"] = str(spec.get("schedule") or "")
    elif kind == "ingresses":
        rules = spec.get("rules") or []
        hosts = [str((r or {}).get("host") or "") for r in rules if isinstance(r, dict)]
        row["status"] = ", ".join(h for h in hosts if h)[:24] or "-"
        row["detail"] = f"{len(rules)} rule(s)"
    elif kind == "secrets":
        row["status"] = str(item.get("type") or values_type(item) or "Opaque")
        data = item.get("data")
        row["detail"] = f"{len(data)} key(s)" if isinstance(data, dict) else ""
    elif kind == "configmaps":
        data = item.get("data")
        row["status"] = "data" if data else "-"
        row["detail"] = f"{len(data)} key(s)" if isinstance(data, dict) else ""
    else:
        row["status"] = "-"
    return row


def values_type(item):
    """Secret type is a top-level field, not under spec."""
    return item.get("type") if isinstance(item, dict) else None


def list_resources(context, kind, namespace=None):
    """Return {'rows': [...], 'error': msg|None} for one resource kind."""
    args = ["get", kind]
    if kind in NAMESPACED_KINDS:
        if namespace:
            args += ["-n", namespace]
        else:
            args.append("-A")
    args += ["-o", "json"]
    data, r = _json(args + _ctx_args(context))
    if data is None:
        return {"rows": [], "error": r.err or f"could not list {kind}"}
    rows = []
    for item in data.get("items", []):
        if not isinstance(item, dict):
            continue
        rows.append(_resource_row(kind, item))
    rows.sort(key=lambda x: (x["namespace"], x["name"]))
    return {"rows": rows, "error": None}


def delete_resource(context, kind, name, namespace=None):
    args = ["delete", kind, name]
    if namespace:
        args += ["-n", namespace]
    return run(args + _ctx_args(context), timeout=60)


def scale_resource(context, kind, name, replicas, namespace=None):
    args = ["scale", f"{kind}/{name}", f"--replicas={replicas}"]
    if namespace:
        args += ["-n", namespace]
    return run(args + _ctx_args(context), timeout=60)


def restart_resource(context, kind, name, namespace=None):
    args = ["rollout", "restart", f"{kind}/{name}"]
    if namespace:
        args += ["-n", namespace]
    return run(args + _ctx_args(context), timeout=60)


def get_events(context, namespace=None):
    """Return {'events': [...], 'error': msg|None}, newest first."""
    args = ["get", "events"]
    if namespace:
        args += ["-n", namespace]
    else:
        args.append("-A")
    args += ["-o", "json"]
    data, r = _json(args + _ctx_args(context))
    if data is None:
        return {"events": [], "error": r.err or "could not list events"}
    rows = []
    for item in data.get("items", []):
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        obj = item.get("involvedObject") or {}
        when = (item.get("lastTimestamp") or item.get("eventTime")
                or meta.get("creationTimestamp") or "")
        rows.append({
            "type": str(item.get("type") or "Normal"),
            "reason": str(item.get("reason") or ""),
            "object": f"{obj.get('kind', '')}/{obj.get('name', '')}".strip("/"),
            "namespace": str(obj.get("namespace") or meta.get("namespace") or ""),
            "message": str(item.get("message") or "").strip(),
            "count": int(item.get("count") or 1),
            "time": str(when),
        })
    rows.sort(key=lambda x: (x["time"], x["namespace"], x["reason"]), reverse=True)
    return {"events": rows, "error": None, "metrics": event_metrics(rows)}


def event_metrics(events):
    """Summary counts for the events viewer."""
    events = [e for e in (events or []) if isinstance(e, dict)]
    warnings = sum(1 for e in events if str(e.get("type") or "").lower() == "warning")
    normal = sum(1 for e in events if str(e.get("type") or "").lower() == "normal")
    objects = {str(e.get("object") or "") for e in events if e.get("object")}
    namespaces = {str(e.get("namespace") or "") for e in events if e.get("namespace")}
    reasons = {}
    for e in events:
        reason = str(e.get("reason") or "")
        if reason:
            reasons[reason] = reasons.get(reason, 0) + 1
    return {
        "total": len(events),
        "warnings": warnings,
        "normal": normal,
        "other": len(events) - warnings - normal,
        "objects": len(objects),
        "namespaces": len(namespaces),
        "repeats": sum(max(0, int(e.get("count") or 1) - 1) for e in events),
        "top_reason": max(reasons.items(), key=lambda kv: kv[1])[0] if reasons else "",
    }


def filter_events(events, query):
    """Return events whose fields contain ``query`` (case-insensitive)."""
    q = str(query or "").strip().lower()
    if not q:
        return list(events or [])
    out = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        hay = " ".join(str(ev.get(k) or "") for k in
                       ("type", "reason", "object", "namespace", "message"))
        if q in hay.lower():
            out.append(ev)
    return out


def summarize_logs(text):
    """Count lines, bytes and common severity markers in log output."""
    raw = str(text or "")
    lines = raw.splitlines()
    errors = 0
    warnings = 0
    fatals = 0
    for line in lines:
        low = line.lower()
        if any(tok in low for tok in ("fatal", "panic", "exception")):
            fatals += 1
        if "error" in low or "err=" in low or "\berr\b" in low:
            errors += 1
        if "warn" in low or "warn=" in low:
            warnings += 1
    return {
        "lines": len(lines),
        "bytes": len(raw.encode("utf-8")),
        "errors": errors,
        "warnings": warnings,
        "fatals": fatals,
    }


def port_forward_command(context, kind, name, namespace, local_port, remote_port):
    """Build the kubectl port-forward argv list."""
    args = ["port-forward", f"{kind}/{name}", f"{local_port}:{remote_port}"]
    if namespace:
        args += ["-n", namespace]
    args += _ctx_args(context)
    return ["kubectl"] + args


def port_forward_text(context, kind, name, namespace, local_port, remote_port):
    return " ".join(shlex.quote(a) for a in
                    port_forward_command(context, kind, name, namespace,
                                         local_port, remote_port))


def start_port_forward(context, kind, name, namespace, local_port, remote_port):
    """Start kubectl port-forward in the background.

    Returns {'ok', 'pid', 'command', 'log', 'error'}.
    """
    args = port_forward_command(context, kind, name, namespace, local_port, remote_port)
    command = " ".join(shlex.quote(a) for a in args)
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in str(name))
    log = os.path.join(tempfile.gettempdir(),
                       f"crdforge-port-forward-{safe}-{local_port}.log")
    try:
        with open(log, "wb") as fh:
            proc = subprocess.Popen(args, stdout=fh, stderr=subprocess.STDOUT,
                                    start_new_session=True)
    except FileNotFoundError:
        return {"ok": False, "pid": None, "command": command, "log": log,
                "error": "kubectl is not installed or not on PATH"}
    except OSError as exc:
        return {"ok": False, "pid": None, "command": command, "log": log,
                "error": str(exc)}
    return {"ok": True, "pid": proc.pid, "command": command, "log": log,
            "error": None}

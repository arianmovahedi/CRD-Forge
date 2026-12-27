"""Live cluster helpers: contexts, dashboard data, logs, import, apply, diff.

All kubectl and helm calls go through this module so tests can patch a
single runner.  Every helper returns plain data and never raises for a
missing binary.
"""
from __future__ import annotations

import base64
import json
import os
import shlex
import ssl
import subprocess
import tempfile
import time
from dataclasses import dataclass

import yaml

from . import applyops, config as config_mod, impact, portforward, quota


@dataclass
class RunResult:
    ok: bool
    out: str = ""
    err: str = ""
    code: int = 0
    missing: bool = False


def _configured_timeout():
    try:
        value = int(config_mod.get("command_timeout") or 30)
    except (TypeError, ValueError):
        value = 30
    return max(1, value)


def _kubeconfig_args():
    path = str(config_mod.get("kubeconfig") or "").strip()
    if not path:
        return []
    return ["--kubeconfig", os.path.expanduser(path)]


def _run(binary, args, timeout=None):
    if timeout is None:
        timeout = _configured_timeout()
    args = list(args)
    if binary in ("kubectl", "helm") and "--kubeconfig" not in args:
        args = _kubeconfig_args() + args
    try:
        p = subprocess.run([binary] + args, capture_output=True, text=True,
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


def run(args, timeout=None):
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


def parse_cani_request(text):
    """Parse a kubectl auth can-i request line.

    Format: ``verb resource [name] [-n namespace] [--subresource=name]
    [--as user] [--as-group group]``.  Returns a dict or raises ValueError.
    """
    words = shlex.split(text or "")
    if len(words) < 2:
        raise ValueError("use: verb resource [name] [-n namespace]")
    req = {"verb": words[0], "resource": words[1], "name": None,
           "namespace": None, "subresource": None, "as_user": None,
           "as_group": None}
    if req["verb"].startswith("-") or req["resource"].startswith("-"):
        raise ValueError("start with the verb, e.g. get pods")
    rest = words[2:]
    i = 0
    positioned = []
    while i < len(rest):
        w = rest[i]
        if w in ("-n", "--namespace") and i + 1 < len(rest):
            req["namespace"] = rest[i + 1]
            i += 2
        elif w.startswith("--namespace="):
            req["namespace"] = w.split("=", 1)[1]
            i += 1
        elif w.startswith("--subresource="):
            req["subresource"] = w.split("=", 1)[1]
            i += 1
        elif w in ("--as",) and i + 1 < len(rest):
            req["as_user"] = rest[i + 1]
            i += 2
        elif w.startswith("--as="):
            req["as_user"] = w.split("=", 1)[1]
            i += 1
        elif w in ("--as-group",) and i + 1 < len(rest):
            req["as_group"] = rest[i + 1]
            i += 2
        elif w.startswith("--as-group="):
            req["as_group"] = w.split("=", 1)[1]
            i += 1
        elif w.startswith("-"):
            raise ValueError(f"unknown option: {w}")
        else:
            positioned.append(w)
            i += 1
    if len(positioned) > 1:
        raise ValueError("give at most one resource name after verb and resource")
    if positioned:
        req["name"] = positioned[0]
    return req


def can_i(context, request):
    """Run kubectl auth can-i for a parsed request dict."""
    args = ["auth", "can-i", request["verb"], request["resource"]]
    if request.get("name"):
        args.append(request["name"])
    if request.get("namespace"):
        args += ["-n", request["namespace"]]
    if request.get("subresource"):
        args.append(f"--subresource={request['subresource']}")
    if request.get("as_user"):
        args += ["--as", request["as_user"]]
    if request.get("as_group"):
        args += ["--as-group", request["as_group"]]
    args += _ctx_args(context)
    return run(args)


def can_i_allowed(result):
    """Return True/False for a can-i result, or None when unclear."""
    out = ((result.out or "") + "\n" + (result.err or "")).strip().lower()
    first = out.splitlines()[0] if out else ""
    if first.startswith("yes"):
        return True
    if first.startswith("no"):
        return False
    return None


def list_finalizers(context, kind, namespace=None):
    """List objects of ``kind`` that carry metadata.finalizers.

    Terminating objects (deletionTimestamp set) are listed first.
    """
    args = ["get", kind, "-o", "json"]
    if namespace:
        args += ["-n", namespace]
    else:
        args.append("-A")
    args += _ctx_args(context)
    data, r = _json(args)
    if data is None:
        return {"rows": [], "error": r.err or r.out or "could not list objects", "kind": kind}
    rows = []
    for item in data.get("items", []) or []:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        fins = meta.get("finalizers") or []
        if not isinstance(fins, list) or not fins:
            continue
        rows.append({
            "kind": str(item.get("kind") or kind),
            "name": str(meta.get("name") or ""),
            "namespace": str(meta.get("namespace") or ""),
            "finalizers": [str(x) for x in fins],
            "deleting": bool(meta.get("deletionTimestamp")),
            "deleted_at": str(meta.get("deletionTimestamp") or ""),
        })
    rows.sort(key=lambda x: (not x["deleting"], x["namespace"], x["name"]))
    return {"rows": rows, "error": None, "kind": kind}


def remove_finalizers(context, kind, name, namespace, remaining):
    """Patch metadata.finalizers to ``remaining`` (empty removes the list)."""
    remaining = [str(x) for x in (remaining or [])]
    body = {"metadata": {"finalizers": remaining if remaining else None}}
    args = ["patch", kind, name]
    if namespace:
        args += ["-n", namespace]
    args += ["-p", json.dumps(body), "--type=merge"] + _ctx_args(context)
    return run(args, timeout=60)


def object_ready(context, ref):
    """Fetch one resource and classify its Ready state."""
    label = applyops.ref_label(ref)
    r = get_object(context, ref.get("resource") or ref.get("kind") or "",
                   ref.get("name") or "", ref.get("namespace") or None)
    if not r.ok:
        msg = (r.err or r.out or "").strip()
        low = msg.lower()
        if "notfound" in low or "not found" in low:
            return {"ref": ref, "label": label, "ok": False, "exists": False,
                    "state": "missing", "reason": "object not found",
                    "message": msg[:300], "conditions": []}
        return {"ref": ref, "label": label, "ok": False, "exists": None,
                "state": "error", "reason": "kubectl get failed",
                "message": msg[:300], "conditions": []}
    try:
        obj = yaml.safe_load(r.out) or {}
    except yaml.YAMLError as exc:
        return {"ref": ref, "label": label, "ok": False, "exists": True,
                "state": "error", "reason": "invalid YAML from cluster",
                "message": str(exc)[:300], "conditions": []}
    st = applyops.ready_state(obj)
    return {"ref": ref, "label": label, "ok": st["state"] == "ready",
            "exists": True, "state": st["state"], "reason": st["reason"],
            "message": st["message"], "conditions": st["conditions"]}


def check_ready(context, refs):
    """One readiness snapshot for a list of resource refs."""
    results = [object_ready(context, ref) for ref in (refs or [])]
    return {"results": results,
            "ok": bool(results) and all(x.get("ok") for x in results)}


def wait_ready(context, refs, timeout=60, interval=1.5,
               sleep=time.sleep, clock=time.monotonic):
    """Poll refs until all are ready or ``timeout`` seconds pass."""
    start = clock()
    checks = 0
    out = {"results": [], "ok": False, "timed_out": False,
           "checks": 0, "elapsed": 0.0}
    while True:
        checks += 1
        snap = check_ready(context, refs)
        elapsed = max(0.0, clock() - start)
        out.update(snap)
        out["checks"] = checks
        out["elapsed"] = round(elapsed, 1)
        if snap["ok"]:
            return out
        if elapsed >= timeout:
            out["timed_out"] = True
            return out
        sleep(min(interval, max(0.0, timeout - elapsed)))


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


def quota_overview(context=None, namespace=None):
    """Read namespaces' ResourceQuota usage in one kubectl call."""
    args = ["get", "resourcequotas"]
    if namespace:
        args += ["-n", namespace]
    else:
        args.append("-A")
    args += ["-o", "json"]
    data, r = _json(args + _ctx_args(context))
    if data is None:
        return {"rows": [], "error": r.err or "could not list resource quotas"}
    rows = quota.rows_from_items(data.get("items") or [])
    return {"rows": rows, "error": None}


def _impact_items(context, resource, namespace=None, errors=None):
    """Fetch item dicts for an impact check; return [] on failure."""
    args = ["get", resource]
    if resource in NAMESPACED_KINDS:
        if namespace:
            args += ["-n", namespace]
        else:
            args.append("-A")
    args += ["-o", "json", "--request-timeout=10s"]
    data, r = _json(args + _ctx_args(context))
    if data is None:
        if errors is not None:
            first = (r.err or r.out or f"could not list {resource}").strip()
            errors.append(first.splitlines()[0] if first else f"could not list {resource}")
        return []
    return [x for x in (data.get("items") or []) if isinstance(x, dict)]


def _meta_of(item):
    meta = item.get("metadata") if isinstance(item, dict) else None
    return meta if isinstance(meta, dict) else {}


def delete_impact(context, kind, name, namespace=None):
    """Return objects that depend on one resource before a delete."""
    kind = str(kind or "")
    name = str(name or "")
    namespace = str(namespace or "")
    deps = []
    notes = []
    errors = []

    def add(dep_kind, dep_name, dep_ns, reason):
        deps.append(impact.dependent(dep_kind, dep_name, dep_ns, reason))

    if kind == "namespaces":
        for rk in ("pods", "deployments", "statefulsets", "daemonsets",
                   "services", "configmaps", "secrets", "persistentvolumeclaims",
                   "jobs", "cronjobs", "ingresses"):
            for item in _impact_items(context, rk, name, errors):
                m = _meta_of(item)
                add(kind_label(rk), m.get("name", ""), m.get("namespace") or name,
                    "in this namespace")
    elif kind == "nodes":
        for pod in _impact_items(context, "pods", None, errors):
            if impact.pod_on_node(pod, name):
                m = _meta_of(pod)
                add("Pod", m.get("name", ""), m.get("namespace", ""),
                    "runs on this node")
    elif kind == "storageclasses":
        for pvc in _impact_items(context, "persistentvolumeclaims", None, errors):
            spec = pvc.get("spec") or {}
            if str(spec.get("storageClassName") or "") == name:
                m = _meta_of(pvc)
                add("PersistentVolumeClaim", m.get("name", ""),
                    m.get("namespace", ""), "uses this StorageClass")
    elif kind == "persistentvolumeclaims":
        for pod in _impact_items(context, "pods", None, errors):
            if impact.pod_uses_pvc(pod, name, namespace):
                m = _meta_of(pod)
                add("Pod", m.get("name", ""), m.get("namespace", ""),
                    "mounts this PVC")
    elif kind == "persistentvolumes":
        for pvc in _impact_items(context, "persistentvolumeclaims", None, errors):
            if str((pvc.get("spec") or {}).get("volumeName") or "") == name:
                m = _meta_of(pvc)
                add("PersistentVolumeClaim", m.get("name", ""),
                    m.get("namespace", ""), "is bound to this PV")
    elif kind in ("secrets", "configmaps", "serviceaccounts"):
        dep_kind = {"secrets": "Secret", "configmaps": "ConfigMap",
                    "serviceaccounts": "ServiceAccount"}[kind]
        for pod in _impact_items(context, "pods", None, errors):
            if dep_kind == "Secret":
                used = impact.pod_uses_secret(pod, name, namespace)
                why = "uses this Secret"
            elif dep_kind == "ConfigMap":
                used = impact.pod_uses_secret(pod, name, namespace, kind="ConfigMap")
                why = "uses this ConfigMap"
            else:
                used = impact.pod_references_service_account(pod, name, namespace)
                why = "runs as this ServiceAccount"
            if used:
                m = _meta_of(pod)
                add("Pod", m.get("name", ""), m.get("namespace", ""), why)
        if dep_kind == "Secret":
            for sa in _impact_items(context, "serviceaccounts", None, errors):
                meta = _meta_of(sa)
                if namespace and str(meta.get("namespace") or "") != namespace:
                    continue
                for ref in sa.get("imagePullSecrets") or []:
                    if isinstance(ref, dict) and ref.get("name") == name:
                        add("ServiceAccount", meta.get("name", ""),
                            meta.get("namespace", ""), "pulls images with this Secret")
    elif kind == "services":
        for ing in _impact_items(context, "ingresses", None, errors):
            if impact.ingress_uses_service(ing, name, namespace):
                m = _meta_of(ing)
                add("Ingress", m.get("name", ""), m.get("namespace", ""),
                    "routes traffic to this Service")
    elif kind in ("deployments", "statefulsets", "daemonsets"):
        args = ["get", kind, name]
        if namespace:
            args += ["-n", namespace]
        args += ["-o", "json", "--request-timeout=10s"]
        data, r = _json(args + _ctx_args(context))
        selector = {}
        if data is None:
            first = (r.err or r.out or "could not read the workload").strip()
            errors.append(first.splitlines()[0] if first else "could not read the workload")
        else:
            selector = (((data.get("spec") or {}).get("selector") or {})
                        .get("matchLabels") or {})
            for pod in _impact_items(context, "pods", namespace or None, errors):
                m = _meta_of(pod)
                if impact._labels_match(selector, m.get("labels") or {}) \
                        or impact._owner_matches(pod, kind[:-1].title(), name):
                    add("Pod", m.get("name", ""), m.get("namespace", ""),
                        "selected by this workload")
    elif kind in ("customresourcedefinitions", "crds"):
        data, r = _json(["get", name, "-A", "-o", "json",
                         "--request-timeout=10s"] + _ctx_args(context))
        if data is None:
            first = (r.err or r.out or "could not list custom resources").strip()
            errors.append(first.splitlines()[0] if first else "could not list custom resources")
        else:
            for item in data.get("items") or []:
                if not isinstance(item, dict):
                    continue
                m = _meta_of(item)
                add(str(item.get("kind") or "Resource"), m.get("name", ""),
                    m.get("namespace", ""), "custom resource from this CRD")
    else:
        notes.append("No dependency rule matches this resource kind.")

    ns_label = f" -n {namespace}" if namespace else ""
    return impact.summarize(f"{kind}/{name}{ns_label}", deps, errors,
                            notes)


def kind_label(resource):
    labels = {
        "pods": "Pod", "deployments": "Deployment", "statefulsets": "StatefulSet",
        "daemonsets": "DaemonSet", "services": "Service",
        "configmaps": "ConfigMap", "secrets": "Secret", "jobs": "Job",
        "cronjobs": "CronJob", "ingresses": "Ingress",
        "persistentvolumeclaims": "PersistentVolumeClaim",
    }
    return labels.get(resource, resource[:-1].title() if resource.endswith("s") else resource)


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
    args = _kubeconfig_args() + ["port-forward", f"{kind}/{name}",
                                 f"{local_port}:{remote_port}"]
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
    portforward.add({
        "pid": proc.pid, "context": context or "", "kind": kind,
        "name": name, "namespace": namespace or "", "local": local_port,
        "remote": remote_port, "command": command, "log": log,
    })
    return {"ok": True, "pid": proc.pid, "command": command, "log": log,
            "error": None}


def _raw_text(args, context=None, timeout=20):
    return run(list(args) + _ctx_args(context), timeout=timeout)


def _parse_cert_metrics(text, source):
    """Parse Prometheus certificate expiry metrics into rows."""
    rows = []
    now = time.time()
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        metric = parts[0]
        base = metric.split("{", 1)[0]
        low = base.lower()
        if "cert" not in low:
            continue
        if not any(tok in low for tok in ("expir", "ttl", "not_after", "notafter")):
            continue
        try:
            value = float(parts[1])
        except ValueError:
            continue
        if value <= 0:
            continue
        label = base
        if "{" in metric:
            inside = metric.split("{", 1)[1].rsplit("}", 1)[0]
            for piece in inside.split(","):
                if "=" in piece:
                    k, v = piece.split("=", 1)
                    if k.strip() in ("name", "cn", "common_name", "issuer", "dns"):
                        label = v.strip().strip('"') or label
                        break
        if "ttl" in low:
            expiry = now + value
            exp_text = time.strftime("%Y-%m-%d", time.gmtime(expiry))
            days = int(value // 86400)
        elif value > 1_000_000_000:
            expiry = value
            exp_text = time.strftime("%Y-%m-%d", time.gmtime(expiry))
            days = int((expiry - now) // 86400)
        else:
            continue
        rows.append({"source": source, "name": label, "days": days,
                     "expires": exp_text})
    return rows


def certificate_expiry(context=None):
    """Check API server and kubelet certificate expiry from metrics."""
    certs = []
    errors = []
    api = _raw_text(["get", "--raw", "/metrics"], context)
    if api.ok:
        certs += [c for c in _parse_cert_metrics(api.out, "apiserver")
                  if c["source"] == "apiserver"]
    else:
        errors.append(api.err or "could not read API server metrics")
    r = run(["get", "nodes", "-o", "name"] + _ctx_args(context))
    node_names = []
    if r.ok:
        for line in r.out.splitlines():
            line = line.strip()
            if line.startswith("node/"):
                node_names.append(line.split("/", 1)[1])
    else:
        data, r2 = _json(["get", "nodes", "-o", "json"] + _ctx_args(context))
        if data:
            node_names = [str((i.get("metadata") or {}).get("name") or "")
                          for i in data.get("items", []) if isinstance(i, dict)]
            node_names = [n for n in node_names if n]
        else:
            errors.append(r2.err or r.err or "could not list nodes")
    for name in node_names:
        path = "/api/v1/nodes/" + name + "/proxy/metrics/certificates"
        res = _raw_text(["get", "--raw", path], context)
        if res.ok:
            certs += _parse_cert_metrics(res.out, name)
        else:
            errors.append(f"{name}: {res.err or 'kubelet certificate metrics unavailable'}")
    # De-duplicate and sort by urgency.
    seen = set()
    uniq = []
    for c in certs:
        key = (c.get("source"), c.get("name"), c.get("expires"))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(c)
    uniq.sort(key=lambda c: (c.get("days") is None, c.get("days", 99999)))
    return {"certs": uniq, "error": "; ".join(errors[:3]) if errors and not uniq else None,
            "errors": errors}


def parse_pem_expiry(pem):
    """Return (days_left, notAfter_text) for a PEM certificate or (None, '')."""
    text = str(pem or "")
    begin = text.find("-----BEGIN CERTIFICATE-----")
    if begin < 0:
        return None, ""
    end = text.find("-----END CERTIFICATE-----", begin)
    if end < 0:
        return None, ""
    cert = text[begin:end + len("-----END CERTIFICATE-----")] + "\n"
    path = None
    try:
        fd, path = tempfile.mkstemp(prefix="crdforge-cert-", suffix=".pem")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(cert)
        decoded = ssl._ssl._test_decode_cert(path)
        not_after = decoded.get("notAfter") or ""
        ts = ssl.cert_time_to_seconds(not_after)
        days = int((ts - time.time()) // 86400)
        return days, not_after
    except Exception:
        return None, ""
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass


def ingress_certificates(context=None):
    """List Ingress hosts and TLS certificate expiry data."""
    ctx = _ctx_args(context)
    out = {"ingresses": [], "certificates": [], "tls_secrets": [],
           "error": None, "cert_error": None}
    data, r = _json(["get", "ingresses", "-A", "-o", "json"] + ctx)
    if data is None:
        out["error"] = r.err or "could not list ingresses"
    else:
        for item in data.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            spec = item.get("spec") or {}
            hosts, backends = [], []
            for rule in spec.get("rules") or []:
                if not isinstance(rule, dict):
                    continue
                host = str(rule.get("host") or "*")
                hosts.append(host)
                http = rule.get("http") or {}
                for path in http.get("paths") or []:
                    if not isinstance(path, dict):
                        continue
                    backend = path.get("backend") or {}
                    svc = backend.get("service") or {}
                    port = svc.get("port") or {}
                    name = svc.get("name") or (backend.get("serviceName") or "")
                    pnum = port.get("number") or port.get("name") or ""
                    if name:
                        backends.append(f"{name}:{pnum}" if pnum else str(name))
            default = spec.get("defaultBackend") or {}
            if default:
                svc = default.get("service") or {}
                if svc.get("name"):
                    backends.append(f"{svc['name']} (default)")
            tls = []
            for t in spec.get("tls") or []:
                if isinstance(t, dict):
                    secret = str(t.get("secretName") or "")
                    for h in t.get("hosts") or []:
                        tls.append(f"{h} → {secret}" if secret else str(h))
            out["ingresses"].append({
                "name": meta.get("name", ""), "namespace": meta.get("namespace", ""),
                "class": str(spec.get("ingressClassName") or
                             meta.get("annotations", {}).get("kubernetes.io/ingress.class") or ""),
                "hosts": hosts, "tls": tls, "backends": sorted(set(backends)),
            })
    cm, r = _json(["get", "certificates.cert-manager.io", "-A", "-o", "json"] + ctx)
    if cm is not None:
        for item in cm.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            spec = item.get("spec") or {}
            status = item.get("status") or {}
            ready = False
            for cond in status.get("conditions") or []:
                if isinstance(cond, dict) and cond.get("type") == "Ready" \
                        and str(cond.get("status")) == "True":
                    ready = True
            expiry = str(status.get("notAfter") or status.get("renewalTime") or "")
            days = None
            if expiry:
                try:
                    from datetime import datetime, timezone
                    txt = expiry.replace("Z", "+00:00")
                    ts = datetime.fromisoformat(txt).timestamp()
                    days = int((ts - time.time()) // 86400)
                except Exception:
                    days = None
            out["certificates"].append({
                "name": meta.get("name", ""), "namespace": meta.get("namespace", ""),
                "dns": list(spec.get("dnsNames") or []),
                "issuer": str((spec.get("issuerRef") or {}).get("name") or ""),
                "ready": ready, "expires": expiry[:10], "days": days,
            })
    else:
        out["cert_error"] = r.err or "cert-manager certificates not available"
    secrets, r = _json(["get", "secrets", "-A", "-o", "json"] + ctx)
    if secrets is not None:
        for item in secrets.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "kubernetes.io/tls":
                continue
            meta = item.get("metadata") or {}
            raw = (item.get("data") or {}).get("tls.crt") or ""
            pem = ""
            try:
                pem = base64.b64decode(raw).decode("utf-8", "replace")
            except Exception:
                pem = ""
            days, not_after = parse_pem_expiry(pem)
            out["tls_secrets"].append({
                "name": meta.get("name", ""), "namespace": meta.get("namespace", ""),
                "days": days, "not_after": not_after,
            })
    return out


def storage_overview(context=None):
    """PVCs, StorageClasses, and Longhorn volumes for the storage screen."""
    ctx = _ctx_args(context)
    out = {"pvcs": [], "classes": [], "volumes": [], "error": None,
           "volume_error": None}
    data, r = _json(["get", "pvc", "-A", "-o", "json"] + ctx)
    if data is None:
        out["error"] = r.err or "could not list PVCs"
    else:
        for item in data.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            spec = item.get("spec") or {}
            status = item.get("status") or {}
            cap = (status.get("capacity") or {}).get("storage") or \
                  (spec.get("resources") or {}).get("requests", {}).get("storage") or ""
            out["pvcs"].append({
                "name": meta.get("name", ""), "namespace": meta.get("namespace", ""),
                "phase": str(status.get("phase") or ""),
                "capacity": str(cap), "class": str(spec.get("storageClassName") or ""),
                "volume": str(spec.get("volumeName") or ""),
                "modes": ",".join(str(m) for m in (spec.get("accessModes") or [])),
            })
    data, r = _json(["get", "storageclasses", "-o", "json"] + ctx)
    if data is not None:
        for item in data.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            out["classes"].append({
                "name": meta.get("name", ""),
                "provisioner": str(item.get("provisioner") or ""),
                "reclaim": str(item.get("reclaimPolicy") or "Delete"),
                "binding": str(item.get("volumeBindingMode") or "Immediate"),
                "expands": bool(item.get("allowVolumeExpansion")),
            })
    vols, r = _json(["get", "volumes.longhorn.io", "-A", "-o", "json"] + ctx)
    if vols is not None:
        for item in vols.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            spec = item.get("spec") or {}
            status = item.get("status") or {}
            out["volumes"].append({
                "name": meta.get("name", ""), "namespace": meta.get("namespace", ""),
                "state": str(status.get("state") or ""),
                "robustness": str(status.get("robustness") or ""),
                "size": str(spec.get("size") or ""),
                "actual": str(status.get("actualSize") or ""),
                "node": str(status.get("currentNodeID") or ""),
            })
    else:
        out["volume_error"] = r.err or "longhorn volumes not available"
    return out


def rbac_overview(context=None):
    """Summarise RBAC bindings and flag broad permissions."""
    ctx = _ctx_args(context)
    out = {"bindings": [], "roles": [], "findings": [], "error": None,
           "summary": {"bindings": 0, "cluster_admin": 0, "wildcards": 0}}
    crs, r = _json(["get", "clusterroles", "-o", "json"] + ctx)
    crbs, r2 = _json(["get", "clusterrolebindings", "-o", "json"] + ctx)
    roles, r3 = _json(["get", "roles", "-A", "-o", "json"] + ctx)
    rbs, r4 = _json(["get", "rolebindings", "-A", "-o", "json"] + ctx)
    if crs is None and crbs is None:
        out["error"] = r.err or "could not list RBAC objects"
        return out
    role_rules = {}
    for item in (crs or {}).get("items", []) or []:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        name = str(meta.get("name") or "")
        rules = item.get("rules") or []
        role_rules[("", name)] = rules
        verbs, resources, groups, wild = set(), set(), set(), False
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            vr = rule.get("verbs") or []
            rs = rule.get("resources") or []
            gr = rule.get("apiGroups") or []
            verbs.update(str(x) for x in vr)
            resources.update(str(x) for x in rs)
            groups.update(str(x) for x in gr)
            if "*" in vr or "*" in rs:
                wild = True
        if wild:
            out["summary"]["wildcards"] += 1
            out["roles"].append({"name": name, "scope": "cluster",
                                 "wildcard": True, "rules": len(rules),
                                 "verbs": sorted(verbs), "resources": sorted(resources)})
            if name != "cluster-admin":
                out["findings"].append({
                    "code": "rbac-wildcard", "severity": "medium",
                    "target": f"ClusterRole/{name}",
                    "message": "ClusterRole grants wildcard verbs or resources",
                    "hint": "Limit verbs and resources to what the role needs."})
    for item in (roles or {}).get("items", []) or []:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        ns = str(meta.get("namespace") or "")
        name = str(meta.get("name") or "")
        role_rules[(ns, name)] = item.get("rules") or []

    def add_binding(kind, item, scope):
        meta = item.get("metadata") or {}
        name = str(meta.get("name") or "")
        role = item.get("roleRef") or {}
        rname = str(role.get("name") or "")
        ns = str(meta.get("namespace") or scope)
        subjects = []
        for s in item.get("subjects") or []:
            if isinstance(s, dict):
                subjects.append({"kind": str(s.get("kind") or ""),
                                 "name": str(s.get("name") or ""),
                                 "namespace": str(s.get("namespace") or "")})
        rows = role_rules.get(("" if scope == "cluster" else ns, rname), [])
        wild = any("*" in (rule.get("verbs") or []) or "*" in (rule.get("resources") or [])
                   for rule in rows if isinstance(rule, dict))
        admin = scope == "cluster" and rname == "cluster-admin"
        if admin:
            out["summary"]["cluster_admin"] += 1
            out["findings"].append({
                "code": "rbac-cluster-admin", "severity": "high",
                "target": f"{kind}/{name}",
                "message": "cluster-admin binding to " + ", ".join(
                    f"{s['kind']}/{s['name']}" for s in subjects) if subjects else "cluster-admin binding",
                "hint": "Use a narrower ClusterRole for users and service accounts."})
        out["bindings"].append({
            "kind": kind, "name": name, "scope": scope,
            "namespace": "" if scope == "cluster" else ns,
            "role": rname, "role_kind": str(role.get("kind") or ""),
            "subjects": subjects, "wildcard": wild, "admin": admin,
            "rules": len(rows),
        })

    for item in (crbs or {}).get("items", []) or []:
        if isinstance(item, dict):
            add_binding("ClusterRoleBinding", item, "cluster")
    for item in (rbs or {}).get("items", []) or []:
        if isinstance(item, dict):
            add_binding("RoleBinding", item, "namespace")
    out["summary"]["bindings"] = len(out["bindings"])
    out["bindings"].sort(key=lambda b: (not b["admin"], not b["wildcard"], b["name"]))
    return out


def node_health(context=None):
    """Node conditions, pressure, usage, and certificate expiry."""
    ctx = _ctx_args(context)
    out = {"nodes": [], "error": None, "summary": {"total": 0, "ready": 0,
           "pressure": 0, "cordoned": 0}, "certs": [], "cert_error": None}
    data, r = _json(["get", "nodes", "-o", "json"] + ctx)
    if data is None:
        out["error"] = r.err or "could not list nodes"
        return out
    usage = {}
    top = run(["top", "nodes"] + ctx)
    if top.ok:
        for row in _parse_node_usage(top.out):
            usage[row["name"]] = row
    certs = certificate_expiry(context)
    cert_rows = certs.get("certs") or []
    out["certs"] = cert_rows
    out["cert_error"] = certs.get("error")
    for item in data.get("items", []) or []:
        if not isinstance(item, dict):
            continue
        row = _node_row(item)
        conds = {}
        for cond in (item.get("status") or {}).get("conditions", []) or []:
            if isinstance(cond, dict) and cond.get("type"):
                conds[str(cond["type"])] = str(cond.get("status") or "")
        row["conditions"] = conds
        row["schedulable"] = not row.get("unschedulable")
        u = usage.get(row["name"])
        row["cpu_pct"] = u.get("cpu_pct") if u else None
        row["cpu_text"] = u.get("cpu_text") if u else ""
        row["mem_pct"] = u.get("mem_pct") if u else None
        row["mem_text"] = u.get("mem_text") if u else ""
        node_certs = [c for c in cert_rows if c.get("source") == row["name"]]
        row["cert_days"] = min((c["days"] for c in node_certs
                                if c.get("days") is not None), default=None)
        out["nodes"].append(row)
        out["summary"]["total"] += 1
        if row.get("ready"):
            out["summary"]["ready"] += 1
        if row.get("pressure"):
            out["summary"]["pressure"] += 1
        if row.get("unschedulable"):
            out["summary"]["cordoned"] += 1
    return out


def cordon_node(context, name, unschedulable=True):
    verb = "cordon" if unschedulable else "uncordon"
    return run([verb, name] + _ctx_args(context), timeout=60)


def drain_node(context, name, force=False):
    args = ["drain", name, "--ignore-daemonsets", "--delete-emptydir-data"]
    if force:
        args.append("--force")
    return run(args + _ctx_args(context), timeout=300)


def _helm(args, context=None, timeout=30):
    argv = list(args)
    if context:
        argv += ["--kube-context", context]
    return _run("helm", argv, timeout=timeout)


def helm_history(context, release, namespace="default"):
    r = _helm(["history", release, "-n", namespace, "-o", "json"], context)
    if not r.ok:
        return {"revisions": [], "error": r.err or "helm history failed"}
    try:
        data = json.loads(r.out or "[]")
    except ValueError as exc:
        return {"revisions": [], "error": f"could not parse helm history: {exc}"}
    rows = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        rows.append({
            "revision": int(item.get("revision") or 0),
            "updated": str(item.get("updated") or ""),
            "status": str(item.get("status") or ""),
            "chart": str(item.get("chart") or ""),
            "app_version": str(item.get("app_version") or ""),
            "description": str(item.get("description") or ""),
        })
    rows.sort(key=lambda x: x["revision"], reverse=True)
    return {"revisions": rows, "error": None}


def helm_values(context, release, revision=None, namespace="default"):
    args = ["get", "values", release, "-n", namespace, "-o", "yaml"]
    if revision:
        args += ["--revision", str(revision)]
    return _helm(args, context, timeout=40)


def helm_rollback(context, release, revision, namespace="default"):
    args = ["rollback", release, str(revision), "-n", namespace]
    return _helm(args, context, timeout=120)



def label_resource(context, kind, name, namespace, key, value):
    args = ["label", kind, name, f"{key}={value}", "--overwrite"]
    if namespace:
        args += ["-n", namespace]
    return run(args + _ctx_args(context), timeout=60)

"""Per-team quotas for CPU, memory, storage, and namespace count.

Usage is computed from Team manifests (YAML files in the group workspace or a
folder you pass) with Kubernetes quantities from the existing ``quota`` module.
"""
from __future__ import annotations

import os
import time

import yaml
from sqlalchemy import select

from . import audit, db, quota, workspaces
from .models import TeamQuota

RESOURCE_KEYS = ("cpu", "memory", "storage")


def _row(row):
    if row is None:
        return None
    return {
        "group": row.group_name,
        "cpu": row.cpu,
        "memory": row.memory,
        "storage": row.storage,
        "namespaces": int(row.namespaces or 0),
        "updated_at": row.updated_at,
    }


def set_quota(group, cpu="", memory="", storage="", namespaces=None,
              path=None, config=None, actor="cli"):
    """Create or update the quota for one team group."""
    info = workspaces.get_group(group, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {group}")
    key = info["name"]
    for label, value in (("cpu", cpu), ("memory", memory), ("storage", storage)):
        if str(value or "").strip() and quota.parse_quantity(value) is None:
            raise ValueError(f"invalid {label} quantity: {value}")
    try:
        ns = int(namespaces or 0)
    except (TypeError, ValueError):
        raise ValueError("namespaces must be a whole number")
    if ns < 0:
        raise ValueError("namespaces must be zero or more")
    now = time.time()
    with db.session_scope(path=path, config=config) as session:
        row = session.get(TeamQuota, key)
        if row is None:
            row = TeamQuota(group_name=key)
            session.add(row)
        row.cpu = str(cpu or "").strip()
        row.memory = str(memory or "").strip()
        row.storage = str(storage or "").strip()
        row.namespaces = ns
        row.updated_at = now
    audit.log("quota.set", key, f"cpu={cpu} memory={memory} storage={storage} namespaces={ns}",
              actor=actor, path=path, config=config)
    return get_quota(key, path=path, config=config)


def get_quota(group, path=None, config=None):
    key = str(group or "").strip().lower().replace("-", "_").replace(" ", "_")
    with db.session_scope(path=path, config=config) as session:
        return _row(session.get(TeamQuota, key))


def list_quotas(path=None, config=None):
    with db.session_scope(path=path, config=config) as session:
        rows = session.scalars(select(TeamQuota).order_by(TeamQuota.group_name)).all()
        return [_row(r) for r in rows]


def delete_quota(group, path=None, config=None, actor="cli"):
    key = str(group or "").strip().lower().replace("-", "_").replace(" ", "_")
    with db.session_scope(path=path, config=config) as session:
        row = session.get(TeamQuota, key)
        if row is None:
            return False
        session.delete(row)
    audit.log("quota.remove", key, "", actor=actor, path=path, config=config)
    return True


def _pct(used, limit):
    if not limit or limit <= 0:
        return None
    return int(round((used / limit) * 100.0))


def _request_value(resources, name):
    if not isinstance(resources, dict):
        return None
    value = resources.get(name)
    return quota.parse_quantity(value) if value is not None else None


def _container_totals(spec):
    cpu = 0.0
    memory = 0.0
    if not isinstance(spec, dict):
        return cpu, memory
    containers = []
    for field in ("containers", "initContainers", "ephemeralContainers"):
        items = spec.get(field)
        if isinstance(items, list):
            containers.extend(c for c in items if isinstance(c, dict))
    for container in containers:
        res = container.get("resources") if isinstance(container.get("resources"), dict) else {}
        req = res.get("requests") if isinstance(res.get("requests"), dict) else {}
        lim = res.get("limits") if isinstance(res.get("limits"), dict) else {}
        cpu_val = _request_value(req, "cpu")
        if cpu_val is None:
            cpu_val = _request_value(lim, "cpu")
        mem_val = _request_value(req, "memory")
        if mem_val is None:
            mem_val = _request_value(lim, "memory")
        cpu += cpu_val or 0.0
        memory += mem_val or 0.0
    return cpu, memory


def _doc_totals(doc, usage):
    if not isinstance(doc, dict):
        return
    kind = str(doc.get("kind") or "").strip()
    meta = doc.get("metadata") if isinstance(doc.get("metadata"), dict) else {}
    ns = str(meta.get("namespace") or "").strip()
    if kind == "Namespace":
        name = str(meta.get("name") or "").strip()
        if name:
            usage["namespaces"].add(name)
    elif ns:
        usage["namespaces"].add(ns)
    spec = doc.get("spec") if isinstance(doc.get("spec"), dict) else {}
    if kind == "Pod":
        cpu, mem = _container_totals(spec)
        usage["cpu"] += cpu
        usage["memory"] += mem
    elif kind in ("Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job"):
        template = spec.get("template") if isinstance(spec.get("template"), dict) else {}
        pod_spec = template.get("spec") if isinstance(template.get("spec"), dict) else {}
        cpu, mem = _container_totals(pod_spec)
        replicas = spec.get("replicas", 1)
        try:
            replicas = max(0, int(replicas))
        except (TypeError, ValueError):
            replicas = 1
        usage["cpu"] += cpu * replicas
        usage["memory"] += mem * replicas
    elif kind == "CronJob":
        job = spec.get("jobTemplate") if isinstance(spec.get("jobTemplate"), dict) else {}
        template = job.get("spec") if isinstance(job.get("spec"), dict) else {}
        template = template.get("template") if isinstance(template.get("template"), dict) else {}
        pod_spec = template.get("spec") if isinstance(template.get("spec"), dict) else {}
        cpu, mem = _container_totals(pod_spec)
        usage["cpu"] += cpu
        usage["memory"] += mem
    elif kind == "PersistentVolumeClaim":
        res = spec.get("resources") if isinstance(spec.get("resources"), dict) else {}
        req = res.get("requests") if isinstance(res.get("requests"), dict) else {}
        usage["storage"] += _request_value(req, "storage") or 0.0


def _yaml_files(paths):
    out = []
    for item in paths or []:
        if not item:
            continue
        target = os.path.abspath(os.path.expanduser(str(item)))
        if os.path.isfile(target):
            out.append(target)
        elif os.path.isdir(target):
            for root, _dirs, files in os.walk(target):
                for name in sorted(files):
                    if name.lower().endswith((".yaml", ".yml")):
                        out.append(os.path.join(root, name))
    return out


def manifests_usage(paths):
    """Sum CPU, memory, storage, and namespaces from manifest files."""
    usage = {"cpu": 0.0, "memory": 0.0, "storage": 0.0, "namespaces": set(),
             "files": 0}
    for file_path in _yaml_files(paths):
        try:
            with open(file_path, encoding="utf-8") as fh:
                text = fh.read()
            docs = list(yaml.safe_load_all(text))
        except (OSError, yaml.YAMLError):
            continue
        usage["files"] += 1
        for doc in docs:
            _doc_totals(doc, usage)
    result = dict(usage)
    result["namespace_list"] = sorted(usage["namespaces"])
    result["namespaces"] = len(usage["namespaces"])
    return result


def workspace_usage(group, path=None, config=None):
    info = workspaces.get_group(group, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {group}")
    usage = manifests_usage([info["workspace"]])
    usage["group"] = info["name"]
    usage["workspace"] = info["workspace"]
    return usage


def check_quota(group, paths=None, path=None, config=None):
    """Compare team usage with the team quota. Return quota, usage, and checks."""
    info = workspaces.get_group(group, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {group}")
    key = info["name"]
    limits = get_quota(key, path=path, config=config)
    if paths:
        usage = manifests_usage(paths)
    else:
        usage = workspace_usage(key, path=path, config=config)
    checks = []
    if limits is not None:
        for resource in RESOURCE_KEYS:
            limit_text = limits.get(resource) or ""
            limit_val = quota.parse_quantity(limit_text) if limit_text else None
            used = float(usage.get(resource) or 0.0)
            pct = _pct(used, limit_val)
            ok = True if limit_val is None else used <= limit_val
            checks.append({
                "resource": resource, "used": used, "limit": limit_text,
                "limit_value": limit_val, "percent": pct, "ok": ok,
                "message": (f"{resource}: {used:g} / {limit_text} ({pct}%)"
                            if limit_val is not None else f"{resource}: {used:g}"),
            })
        ns_limit = int(limits.get("namespaces") or 0)
        used_ns = int(usage.get("namespaces") or 0)
        ns_ok = True if ns_limit <= 0 else used_ns <= ns_limit
        checks.append({
            "resource": "namespaces", "used": used_ns, "limit": ns_limit,
            "limit_value": ns_limit or None,
            "percent": _pct(used_ns, ns_limit) if ns_limit else None,
            "ok": ns_ok,
            "message": (f"namespaces: {used_ns} / {ns_limit}" if ns_limit
                        else f"namespaces: {used_ns}"),
        })
    return {
        "group": key,
        "quota": limits,
        "usage": usage,
        "checks": checks,
        "ok": all(c["ok"] for c in checks),
    }


def resource_quota_doc(group, namespace, name="crdforge-team-quota",
                       cpu="", memory="", storage="", path=None, config=None):
    """Return one Kubernetes ResourceQuota dict linked to a team quota."""
    info = workspaces.get_group(group, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {group}")
    key = info["name"]
    limits = get_quota(key, path=path, config=config) or {}
    hard = {}
    values = {
        "requests.cpu": str(cpu or limits.get("cpu") or "").strip(),
        "requests.memory": str(memory or limits.get("memory") or "").strip(),
        "requests.storage": str(storage or limits.get("storage") or "").strip(),
    }
    for entry, value in values.items():
        if value:
            hard[entry] = value
    return {
        "apiVersion": "v1",
        "kind": "ResourceQuota",
        "metadata": {
            "name": name,
            "namespace": str(namespace or "").strip(),
            "labels": {"crdforge.io/team": key,
                       "app.kubernetes.io/managed-by": "crdforge"},
        },
        "spec": {"hard": hard},
    }


def resource_quota_manifest(group, namespace, name="crdforge-team-quota",
                            cpu="", memory="", storage="", path=None,
                            config=None):
    """Return YAML text for the linked Kubernetes ResourceQuota."""
    import yaml
    doc = resource_quota_doc(group, namespace, name=name, cpu=cpu,
                             memory=memory, storage=storage,
                             path=path, config=config)
    return yaml.safe_dump(doc, sort_keys=False)


def cluster_usage(group, context=None, path=None, config=None):
    """Read live ResourceQuota rows that carry this team label."""
    from . import cluster
    info = workspaces.get_group(group, path=path, config=config)
    if info is None:
        raise ValueError(f"group not found: {group}")
    key = info["name"]
    result = cluster.quota_overview(context)
    rows = [r for r in (result.get("rows") or [])
            if str(r.get("team") or "") == key]
    return {"group": key, "rows": rows, "error": result.get("error")}


def format_check(result):
    lines = [f"group: {result['group']}"]
    quota_row = result.get("quota")
    if quota_row is None:
        lines.append("quota: none")
    else:
        lines.append("quota: cpu={cpu} memory={memory} storage={storage} namespaces={namespaces}".format(
            **quota_row))
    for check in result.get("checks") or []:
        mark = "OK" if check["ok"] else "OVER"
        lines.append(f"  {mark:<4} {check['message']}")
    if not result.get("checks"):
        usage = result.get("usage") or {}
        lines.append(f"  usage: cpu={usage.get('cpu', 0):g} memory={usage.get('memory', 0):g} "
                     f"storage={usage.get('storage', 0):g} namespaces={usage.get('namespaces', 0)}")
    return "\n".join(lines)

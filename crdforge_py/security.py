"""Security checks for manifests and live clusters."""
from __future__ import annotations

from . import cluster

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}
SCORE_COST = {"high": 15, "medium": 7, "low": 3, "info": 0}

_WORKLOAD_KINDS = ("Pod", "Deployment", "StatefulSet", "DaemonSet",
                   "ReplicaSet", "Job", "CronJob", "ReplicationController")


def _pod_spec_for(kind, values):
    spec = values.get("spec") or {}
    if not isinstance(spec, dict):
        return None
    if kind == "Pod":
        return spec
    if kind == "CronJob":
        job = spec.get("jobTemplate") or {}
        jspec = job.get("spec") if isinstance(job, dict) else {}
        tpl = (jspec or {}).get("template") if isinstance(jspec, dict) else {}
        return (tpl or {}).get("spec") if isinstance(tpl, dict) else None
    tpl = spec.get("template")
    if isinstance(tpl, dict):
        pspec = tpl.get("spec")
        return pspec if isinstance(pspec, dict) else None
    return None


def _find(code, severity, target, message, hint):
    return {"code": code, "severity": severity, "target": target,
            "message": message, "hint": hint}


def scan_pod_spec(spec, target, kind="Pod"):
    """Return security findings for one pod spec dict."""
    out = []
    if not isinstance(spec, dict):
        return out
    if spec.get("hostNetwork"):
        out.append(_find("host-network", "high", target,
                         "hostNetwork is true",
                         "Use a normal pod network. Add a NetworkPolicy if needed."))
    if spec.get("hostPID"):
        out.append(_find("host-pid", "high", target,
                         "hostPID is true", "Disable hostPID unless a node agent needs it."))
    if spec.get("hostIPC"):
        out.append(_find("host-ipc", "medium", target,
                         "hostIPC is true", "Disable hostIPC unless it is required."))
    volumes = spec.get("volumes") or []
    for vol in volumes if isinstance(volumes, list) else []:
        if isinstance(vol, dict) and "hostPath" in vol:
            out.append(_find("host-path", "high", target,
                             "hostPath volume: " + str(vol.get("name") or "?"),
                             "Mount a PVC or config object instead of a host path."))
    containers = []
    for field in ("initContainers", "containers", "ephemeralContainers"):
        items = spec.get(field) or []
        if isinstance(items, list):
            containers += [(field, c) for c in items if isinstance(c, dict)]
    for field, c in containers:
        cname = str(c.get("name") or "container")
        where = f"{target} [{cname}]"
        image = str(c.get("image") or "")
        if image:
            tag = image.rsplit("/", 1)[-1]
            if ":" not in tag and "@" not in image:
                out.append(_find("image-latest", "medium", where,
                                 f"image has no tag and defaults to latest ({image})",
                                 "Pin a version or digest."))
            elif tag.endswith(":latest") or tag.endswith(":Latest"):
                out.append(_find("image-latest", "medium", where,
                                 f"image uses the latest tag ({image})",
                                 "Pin a version or digest."))
        sec = c.get("securityContext") or {}
        if isinstance(sec, dict):
            if sec.get("privileged"):
                out.append(_find("privileged", "high", where,
                                 "container runs privileged",
                                 "Remove privileged. Add only needed capabilities."))
            if sec.get("allowPrivilegeEscalation") is not False:
                out.append(_find("privilege-escalation", "medium", where,
                                 "allowPrivilegeEscalation is not false",
                                 "Set securityContext.allowPrivilegeEscalation: false."))
            if sec.get("runAsUser") == 0:
                out.append(_find("run-as-root", "high", where,
                                 "container runs as UID 0",
                                 "Set a non-zero runAsUser."))
            if sec.get("readOnlyRootFilesystem") is not True:
                out.append(_find("writable-rootfs", "low", where,
                                 "root filesystem is writable",
                                 "Set readOnlyRootFilesystem: true and mount writable paths."))
            caps = sec.get("capabilities") or {}
            adds = caps.get("add") if isinstance(caps, dict) else None
            if adds:
                out.append(_find("capabilities", "medium", where,
                                 "adds capabilities: " + ", ".join(str(a) for a in adds),
                                 "Drop ALL and add only what the app needs."))
        env = c.get("env") or []
        for e in env if isinstance(env, list) else []:
            if isinstance(e, dict) and isinstance(e.get("valueFrom"), dict) \
                    and e["valueFrom"].get("secretKeyRef"):
                out.append(_find("secret-env", "low", where,
                                 f"Secret {e['valueFrom']['secretKeyRef'].get('name', '?')} used as an env var",
                                 "Mount Secrets as files when the app supports it."))
        res = c.get("resources") or {}
        limits = res.get("limits") if isinstance(res, dict) else None
        requests = res.get("requests") if isinstance(res, dict) else None
        if not limits:
            out.append(_find("no-limits", "medium", where,
                             "no CPU/memory limits",
                             "Set resources.limits for CPU and memory."))
        if not requests:
            out.append(_find("no-requests", "low", where,
                             "no CPU/memory requests",
                             "Set resources.requests so the scheduler can plan."))
    return out


def scan_manifest(docs):
    """Scan ``[(crd, values), ...]`` or plain manifest dicts."""
    findings = []
    for idx, pair in enumerate(docs or []):
        if isinstance(pair, tuple) and len(pair) == 2:
            crd, values = pair
            kind = getattr(crd, "kind", "") if crd is not None else ""
            values = values if isinstance(values, dict) else {}
        elif isinstance(pair, dict):
            values = pair
            kind = str(values.get("kind") or "")
        else:
            continue
        if not kind:
            kind = str(values.get("kind") or "Resource")
        meta = values.get("metadata") if isinstance(values.get("metadata"), dict) else {}
        name = str(meta.get("name") or f"doc-{idx + 1}")
        ns = str(meta.get("namespace") or "")
        target = f"{kind}/{name}" + (f" ({ns})" if ns else "")
        if kind in _WORKLOAD_KINDS:
            spec = _pod_spec_for(kind, values)
            findings += scan_pod_spec(spec, target, kind)
        if kind == "Service":
            spec = values.get("spec") or {}
            if isinstance(spec, dict) and spec.get("type") in ("NodePort", "LoadBalancer"):
                findings.append(_find("public-service", "low", target,
                                      f"Service type {spec.get('type')} exposes ports outside the cluster",
                                      "Use ClusterIP plus an Ingress with TLS if possible."))
        if kind == "Secret" and isinstance(values.get("stringData"), dict):
            findings.append(_find("secret-stringdata", "low", target,
                                  "Secret uses stringData (plain text in the file)",
                                  "Store the Secret outside the manifest or encrypt it."))
    return summarize(findings)


def summarize(findings):
    findings = sorted(findings, key=lambda f: (SEVERITY_ORDER.get(f.get("severity"), 9),
                                              f.get("code", ""), f.get("target", "")))
    counts = {"high": 0, "medium": 0, "low": 0, "info": 0}
    score = 100
    for f in findings:
        sev = f.get("severity", "info")
        counts[sev] = counts.get(sev, 0) + 1
        score -= SCORE_COST.get(sev, 0)
    return {"findings": findings, "counts": counts,
            "score": max(0, min(100, score)), "total": len(findings)}


def scan_cluster(context=None):
    """Collect a security report for the active cluster."""
    ctx = cluster._ctx_args(context)
    findings = []
    errors = []

    pods, r = cluster._json(["get", "pods", "-A", "-o", "json"] + ctx)
    if pods is None:
        errors.append(r.err or "could not list pods")
    else:
        for item in pods.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            target = f"Pod/{meta.get('name', '?')} ({meta.get('namespace', '')})"
            findings += scan_pod_spec(item.get("spec") or {}, target, "Pod")
            if (item.get("spec") or {}).get("serviceAccountName") == "default":
                pass
            if not (item.get("spec") or {}).get("serviceAccountName"):
                findings.append(_find("default-service-account", "low", target,
                                      "Pod uses the default service account",
                                      "Create a dedicated service account with only needed rights."))

    svcs, r = cluster._json(["get", "services", "-A", "-o", "json"] + ctx)
    if svcs is None:
        errors.append(r.err or "could not list services")
    else:
        for item in svcs.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata") or {}
            spec = item.get("spec") or {}
            if spec.get("type") in ("NodePort", "LoadBalancer"):
                findings.append(_find("public-service", "medium",
                                      f"Service/{meta.get('name', '?')} ({meta.get('namespace', '')})",
                                      f"Service type {spec.get('type')} is reachable from outside",
                                      "Use ClusterIP and an Ingress with TLS where possible."))

    nodes, r = cluster._json(["get", "nodes", "-o", "json"] + ctx)
    if nodes is None:
        errors.append(r.err or "could not list nodes")
    else:
        for item in nodes.get("items", []) or []:
            if not isinstance(item, dict):
                continue
            row = cluster._node_row(item)
            name = row.get("name") or "?"
            if not row.get("ready"):
                findings.append(_find("node-not-ready", "high", f"Node/{name}",
                                      "Node is not Ready", "Check kubelet and node network."))
            if row.get("pressure"):
                findings.append(_find("node-pressure", "medium", f"Node/{name}",
                                      "Node pressure: " + ", ".join(row["pressure"]),
                                      "Free disk, memory, or PIDs on the node."))
            if not row.get("taints"):
                pass

    certs = cluster.certificate_expiry(context)
    for cert in certs.get("certs") or []:
        days = cert.get("days")
        if days is None:
            continue
        if days < 0:
            findings.append(_find("cert-expired", "high",
                                  f"Certificate {cert.get('name')} ({cert.get('source')})",
                                  f"Certificate expired {abs(days)} day(s) ago",
                                  "Renew or rotate the certificate now."))
        elif days <= 30:
            findings.append(_find("cert-expiry", "high" if days <= 7 else "medium",
                                  f"Certificate {cert.get('name')} ({cert.get('source')})",
                                  f"Certificate expires in {days} day(s)",
                                  "Plan a renewal before it expires."))

    rbac = cluster.rbac_overview(context)
    findings += rbac.get("findings") or []
    if rbac.get("error"):
        errors.append(rbac["error"])

    report = summarize(findings)
    report["errors"] = errors
    report["context"] = context or cluster.current_context()
    report["cert_count"] = len(certs.get("certs") or [])
    return report

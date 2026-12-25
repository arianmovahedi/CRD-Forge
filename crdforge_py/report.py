"""Cluster report export as Markdown or HTML."""
from __future__ import annotations

import html as htmlmod


def build_report_data(context=None):
    """Collect dashboard, health, security, and resource data."""
    from . import cluster, security
    return {
        "context": context or cluster.current_context(),
        "overview": cluster.cluster_overview(context),
        "security": security.scan_cluster(context),
        "nodes": cluster.node_health(context),
        "ingress": cluster.ingress_certificates(context),
        "storage": cluster.storage_overview(context),
        "rbac": cluster.rbac_overview(context),
    }


def markdown(data):
    ctx = data.get("context") or "(current context)"
    ov = data.get("overview") or {}
    sec = data.get("security") or {}
    nodes = data.get("nodes") or {}
    ing = data.get("ingress") or {}
    store = data.get("storage") or {}
    rbac = data.get("rbac") or {}
    lines = [f"# crdforge cluster report — {ctx}", ""]
    lines += ["## Summary", "",
              f"- Kubernetes version: {ov.get('version', 'unknown')}",
              f"- Nodes ready: {ov.get('ready_nodes', 0)}/{ov.get('node_count', 0)}",
              f"- Namespaces: {ov.get('namespace_count', 0)}",
              f"- Pods: {(ov.get('pods') or {}).get('total', 0)}",
              f"- Security score: {sec.get('score', 100)}/100",
              f"- Security findings: {sec.get('total', 0)}", ""]
    lines += ["## Security findings", ""]
    findings = sec.get("findings") or []
    if not findings:
        lines.append("No findings.")
    for f in findings:
        lines.append(f"- **[{str(f.get('severity', '')).upper()}] {f.get('target', '')}** — {f.get('message', '')}")
        if f.get("hint"):
            lines.append(f"  - fix: {f['hint']}")
    lines += ["", "## Nodes", "",
              "| Node | Ready | Pressure | Cordoned | Cert days |",
              "| --- | --- | --- | --- | --- |"]
    for n in nodes.get("nodes") or []:
        lines.append(f"| {n.get('name', '')} | {'yes' if n.get('ready') else 'no'} | "
                     f"{', '.join(n.get('pressure') or []) or '-'} | "
                     f"{'yes' if n.get('unschedulable') else 'no'} | "
                     f"{n.get('cert_days') if n.get('cert_days') is not None else '-'} |")
    lines += ["", "## Certificates", "",
              "| Source | Name | Expires | Days left |",
              "| --- | --- | --- | --- |"]
    certs = (nodes.get("certs") or []) + (ing.get("tls_secrets") or [])
    if not certs:
        lines.append("| - | no certificate expiry data | - | - |")
    for c in certs:
        lines.append(f"| {c.get('source', c.get('namespace', ''))} | {c.get('name', '')} | "
                     f"{c.get('expires', c.get('not_after', ''))} | {c.get('days') if c.get('days') is not None else '-'} |")
    lines += ["", "## Ingress", ""]
    for r in ing.get("ingresses") or []:
        lines.append(f"- {r.get('namespace')}/{r.get('name')}: hosts {', '.join(r.get('hosts') or []) or '-'}; "
                     f"backends {', '.join(r.get('backends') or []) or '-'}; TLS {', '.join(r.get('tls') or []) or '-'}")
    if not ing.get("ingresses"):
        lines.append("No ingress resources.")
    lines += ["", "## Storage", ""]
    for p in store.get("pvcs") or []:
        lines.append(f"- PVC {p.get('namespace')}/{p.get('name')} — {p.get('phase')} {p.get('capacity') or ''} "
                     f"(class {p.get('class') or '-'})")
    if not store.get("pvcs"):
        lines.append("No PVCs.")
    lines += ["", "## RBAC", "",
              f"- Bindings: {rbac.get('summary', {}).get('bindings', 0)}",
              f"- cluster-admin bindings: {rbac.get('summary', {}).get('cluster_admin', 0)}",
              f"- Wildcard ClusterRoles: {rbac.get('summary', {}).get('wildcards', 0)}", ""]
    for b in rbac.get("bindings") or []:
        subs = ", ".join(f"{s.get('kind')}/{s.get('name')}" for s in b.get("subjects") or [])
        flags = " (admin)" if b.get("admin") else (" (wildcard)" if b.get("wildcard") else "")
        lines.append(f"- {b.get('kind')} {b.get('name')} → {b.get('role')}{flags}: {subs or '-'}")
    return "\n".join(lines) + "\n"


def html(data):
    md = markdown(data)
    out = ["<!doctype html>", "<html><head><meta charset='utf-8'>",
           "<title>crdforge cluster report</title>",
           "<style>body{font-family:system-ui,sans-serif;margin:2rem;line-height:1.5}"
           "h1,h2{color:#1f6feb}code,pre{background:#f6f8fa;padding:2px 4px}"
           "table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:4px 8px}</style>",
           "</head><body><pre>", htmlmod.escape(md), "</pre></body></html>"]
    return "\n".join(out)

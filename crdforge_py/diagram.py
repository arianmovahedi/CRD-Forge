"""Deployment view: boxes model, Mermaid text and a pure-Python PNG writer."""
from __future__ import annotations

import json
import os
import re
import struct
import time
import zlib

CLUSTER_KINDS = {
    "Namespace", "Node", "ClusterRole", "ClusterRoleBinding", "PersistentVolume",
    "StorageClass", "CustomResourceDefinition", "PriorityClass", "ClusterIssuer",
    "MutatingWebhookConfiguration", "ValidatingWebhookConfiguration",
    "ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding",
}
WORKLOAD_KINDS = {"Deployment", "StatefulSet", "DaemonSet", "ReplicaSet",
                  "ReplicationController", "Job", "CronJob"}
SERVICE_KINDS = {"Service"}


def _dict(v):
    return v if isinstance(v, dict) else {}


def _list(v):
    return v if isinstance(v, list) else []


def _safe_id(text):
    s = re.sub(r"[^A-Za-z0-9_]", "_", text)
    if not s or s[0].isdigit():
        s = "n_" + s
    return s


def _containers(pod_spec):
    out = []
    for c in _list(_dict(pod_spec).get("containers")):
        if not isinstance(c, dict):
            continue
        image = str(c.get("image") or "")
        if image:
            out.append(image)
    return out


def _ports(spec):
    out = []
    for p in _list(_dict(spec).get("ports")):
        if not isinstance(p, dict):
            continue
        port = p.get("port")
        if port is None:
            continue
        proto = str(p.get("protocol") or "TCP")
        out.append(f"{port}/{proto}")
    return out


def _selector(spec):
    sel = _dict(_dict(spec).get("selector"))
    if isinstance(sel.get("matchLabels"), dict):
        return {str(k): str(v) for k, v in sel["matchLabels"].items()}
    if sel and all(isinstance(v, str) for v in sel.values()):
        return {str(k): str(v) for k, v in sel.items()}
    return {}


def _workload_refs(pod_spec):
    refs = []
    ps = _dict(pod_spec)
    for v in _list(ps.get("volumes")):
        if not isinstance(v, dict):
            continue
        cm = _dict(v.get("configMap")).get("name")
        if cm:
            refs.append(("ConfigMap", str(cm)))
        sec = _dict(v.get("secret")).get("secretName")
        if sec:
            refs.append(("Secret", str(sec)))
        pvc = _dict(v.get("persistentVolumeClaim")).get("claimName")
        if pvc:
            refs.append(("PersistentVolumeClaim", str(pvc)))
        proj = _dict(v.get("projected"))
        for src in _list(proj.get("sources")):
            if not isinstance(src, dict):
                continue
            cm = _dict(src.get("configMap")).get("name")
            if cm:
                refs.append(("ConfigMap", str(cm)))
            sec = _dict(src.get("secret")).get("name")
            if sec:
                refs.append(("Secret", str(sec)))
    sa = ps.get("serviceAccountName") or ps.get("serviceAccount")
    if isinstance(sa, str) and sa:
        refs.append(("ServiceAccount", sa))
    for ips in _list(ps.get("imagePullSecrets")):
        name = _dict(ips).get("name")
        if name:
            refs.append(("Secret", str(name)))
    for c in _list(ps.get("containers")) + _list(ps.get("initContainers")):
        if not isinstance(c, dict):
            continue
        for ef in _list(c.get("envFrom")):
            if not isinstance(ef, dict):
                continue
            cm = _dict(ef.get("configMapRef")).get("name")
            if cm:
                refs.append(("ConfigMap", str(cm)))
            sec = _dict(ef.get("secretRef")).get("name")
            if sec:
                refs.append(("Secret", str(sec)))
        for env in _list(c.get("env")):
            if not isinstance(env, dict):
                continue
            vf = _dict(env.get("valueFrom"))
            cm = _dict(vf.get("configMapKeyRef")).get("name")
            if cm:
                refs.append(("ConfigMap", str(cm)))
            sec = _dict(vf.get("secretKeyRef")).get("name")
            if sec:
                refs.append(("Secret", str(sec)))
    return refs


def _flatten_docs(docs):
    """Expand Kubernetes ``List`` documents into their items."""
    out = []
    for crd, values in docs or []:
        if crd is None or not isinstance(values, dict):
            continue
        kind = getattr(crd, "kind", "") or str(values.get("kind") or "")
        if (kind.endswith("List") and isinstance(values.get("items"), list)):
            for item in values.get("items") or []:
                if isinstance(item, dict):
                    item_kind = str(item.get("kind") or "Resource")
                    out.append((_KindOnly(item_kind), item))
            continue
        out.append((crd, values))
    return out


class _KindOnly:
    def __init__(self, kind):
        self.kind = kind


def build_model(docs, context=""):
    """Build a deployment model from ``[(crd, values), ...]``."""
    items = []
    links = []
    counter = 0
    namespace_names = set()
    declared_namespaces = set()
    for crd, values in _flatten_docs(docs or []):
        kind = getattr(crd, "kind", "") or "Resource"
        meta = _dict(values.get("metadata"))
        name = str(meta.get("name") or "(unnamed)")
        if kind == "Namespace":
            ns = name
            declared_namespaces.add(ns)
            continue
        if isinstance(meta.get("namespace"), str) and meta["namespace"]:
            ns = meta["namespace"]
        elif kind in CLUSTER_KINDS:
            ns = "(cluster)"
        else:
            ns = "default"
        namespace_names.add(ns)
        spec = _dict(values.get("spec"))
        labels = {str(k): str(v) for k, v in _dict(meta.get("labels")).items()}
        pod_labels = dict(labels)
        pod_spec = {}
        replicas = None
        if kind in WORKLOAD_KINDS:
            if kind == "CronJob":
                pod_spec = _dict(_dict(_dict(spec.get("jobTemplate")).get("spec"))
                                 .get("template")).get("spec") or {}
                replicas = 1
            else:
                template = _dict(spec.get("template"))
                pod_spec = _dict(template.get("spec"))
                pod_labels.update({str(k): str(v)
                                   for k, v in _dict(_dict(template.get("metadata"))
                                                     .get("labels")).items()})
                if kind == "DaemonSet":
                    replicas = 1
                elif kind == "Job":
                    replicas = int(spec.get("completions") or 1)
                else:
                    r = spec.get("replicas")
                    replicas = int(r) if isinstance(r, int) and not isinstance(r, bool) else 1
        elif kind == "Pod":
            pod_spec = spec
        counter += 1
        item = {
            "id": _safe_id(f"{kind}_{ns}_{name}_{counter}"),
            "kind": kind, "name": name, "namespace": ns,
            "labels": labels, "pod_labels": pod_labels,
            "selector": _selector(spec) if kind in SERVICE_KINDS else {},
            "replicas": replicas,
            "images": _containers(pod_spec),
            "ports": _ports(spec) if kind in SERVICE_KINDS else [],
            "service_type": str(spec.get("type") or "ClusterIP") if kind in SERVICE_KINDS else "",
            "refs": _workload_refs(pod_spec) if kind in WORKLOAD_KINDS or kind == "Pod" else [],
            "links": [],
        }
        if kind == "Ingress":
            item["backends"] = []
            default_svc = _dict(_dict(_dict(spec.get("defaultBackend"))
                                      .get("service"))).get("name")
            if default_svc:
                item["backends"].append(str(default_svc))
            for tls in _list(spec.get("tls")):
                sec = _dict(tls).get("secretName")
                if sec:
                    item["refs"].append(("Secret", str(sec)))
            for rule in _list(spec.get("rules")):
                rule = _dict(rule)
                for path in _list(_dict(rule.get("http")).get("paths")):
                    backend = _dict(_dict(path).get("backend"))
                    svc = _dict(backend.get("service")).get("name")
                    if not svc:
                        svc = backend.get("serviceName")
                    if svc:
                        item["backends"].append(str(svc))
        items.append(item)

    by_kind_name = {}
    by_ns_kind_name = {}
    for it in items:
        by_kind_name.setdefault((it["kind"], it["name"]), []).append(it)
        by_ns_kind_name.setdefault((it["namespace"], it["kind"], it["name"]), []).append(it)

    def add_link(a, b, label=""):
        if a is b:
            return
        for link in links:
            if link["from"] == a["id"] and link["to"] == b["id"]:
                return
        links.append({"from": a["id"], "to": b["id"], "label": label,
                      "from_label": f"{a['kind']}/{a['name']}",
                      "to_label": f"{b['kind']}/{b['name']}"})
        if b["id"] not in a["links"]:
            a["links"].append(b["id"])

    for svc in [i for i in items if i["kind"] == "Service"]:
        sel = svc["selector"]
        if not sel:
            continue
        for target in items:
            if target is svc or target["kind"] in CLUSTER_KINDS:
                continue
            if target["namespace"] != svc["namespace"]:
                continue
            if target["kind"] in WORKLOAD_KINDS or target["kind"] == "Pod":
                pl = target["pod_labels"]
                if all(pl.get(k) == v for k, v in sel.items()):
                    add_link(svc, target, "selects")
    for ing in [i for i in items if i["kind"] == "Ingress"]:
        for svc_name in ing.get("backends", []):
            for svc in by_ns_kind_name.get((ing["namespace"], "Service", svc_name), []):
                add_link(ing, svc, "routes to")
    for src in items:
        for ref_kind, ref_name in src["refs"]:
            for target in by_ns_kind_name.get((src["namespace"], ref_kind, ref_name), []):
                add_link(src, target, "uses")

    groups = []
    for ns in sorted(namespace_names | declared_namespaces):
        group_items = [i for i in items if i["namespace"] == ns]
        order = {"Service": 0, "Ingress": 0}
        group_items.sort(key=lambda i: (order.get(i["kind"], 1),
                                        WORKLOAD_KINDS and i["kind"] not in WORKLOAD_KINDS,
                                        i["kind"], i["name"]))
        groups.append({"name": ns, "items": group_items})
    return {"context": context or "", "namespaces": groups, "links": links,
            "item_count": len(items)}


def _detail_lines(item):
    lines = []
    if item["kind"] == "Service":
        ports = ", ".join(item["ports"]) or "no ports"
        lines.append(f"{item['service_type']}  ports: {ports}")
        if item["selector"]:
            sel = ", ".join(f"{k}={v}" for k, v in sorted(item["selector"].items()))
            lines.append(f"selector: {sel}")
    elif item["kind"] in WORKLOAD_KINDS:
        if item["replicas"] is not None:
            note = " (one per node)" if item["kind"] == "DaemonSet" else ""
            lines.append(f"replicas: {item['replicas']}{note}")
        if item["images"]:
            lines.append("image: " + ", ".join(item["images"]))
    elif item["kind"] == "Pod":
        if item["images"]:
            lines.append("image: " + ", ".join(item["images"]))
    elif item["kind"] == "Ingress":
        backends = ", ".join(item.get("backends") or [])
        if backends:
            lines.append("backends: " + backends)
    return lines


def _item_label(item):
    parts = [f"{item['kind']}: {item['name']}"]
    parts.extend(_detail_lines(item))
    return "<br/>".join(p.replace('"', "'") for p in parts)


MERMAID_CLASSDEFS = [
    "classDef ingress fill:#6e40c9,stroke:#a371f7,stroke-width:2px,color:#ffffff,font-weight:bold;",
    "classDef service fill:#0969da,stroke:#58a6ff,stroke-width:2px,color:#ffffff,font-weight:bold;",
    "classDef workload fill:#1a7f37,stroke:#3fb950,stroke-width:2px,color:#ffffff;",
    "classDef pod fill:#1a7f37,stroke:#3fb950,stroke-width:2px,color:#ffffff;",
    "classDef job fill:#0e7490,stroke:#22d3ee,stroke-width:2px,color:#ffffff;",
    "classDef config fill:#9a6700,stroke:#d29922,stroke-width:2px,color:#ffffff;",
    "classDef secret fill:#a40e26,stroke:#f85149,stroke-width:2px,color:#ffffff;",
    "classDef other fill:#374151,stroke:#6b7280,stroke-width:2px,color:#ffffff;",
]


def _mermaid_class(item):
    kind = item.get("kind") or ""
    if kind == "Ingress":
        return "ingress"
    if kind == "Service":
        return "service"
    if kind in ("Job", "CronJob"):
        return "job"
    if kind == "Pod":
        return "pod"
    if kind in WORKLOAD_KINDS:
        return "workload"
    if kind == "ConfigMap":
        return "config"
    if kind == "Secret":
        return "secret"
    return "other"


def _mermaid_shape(item):
    """Return the node shape for one item (rounded by kind)."""
    iid = item["id"]
    label = _item_label(item)
    kind = item.get("kind") or ""
    if kind == "Ingress":
        return f'{iid}{{"{label}"}}'
    if kind == "Service":
        return f'{iid}(["{label}"])'
    if kind in ("ConfigMap", "Secret"):
        return f'{iid}[("{label}")]'
    if kind in WORKLOAD_KINDS or kind == "Pod":
        return f'{iid}("{label}")'
    return f'{iid}["{label}"]'


def _mermaid_category(item):
    kind = item.get("kind") or ""
    if kind in ("Ingress", "Service"):
        return "net"
    if kind in WORKLOAD_KINDS or kind == "Pod":
        return "work"
    if kind in ("ConfigMap", "Secret"):
        return "cfg"
    return "other"


def mermaid_text(model):
    """Return a coloured, sectioned Mermaid flowchart for the deployment model."""
    init = {
        "theme": "base",
        "themeVariables": {
            "primaryColor": "#1f6feb",
            "primaryTextColor": "#ffffff",
            "primaryBorderColor": "#58a6ff",
            "lineColor": "#58a6ff",
            "secondaryColor": "#238636",
            "tertiaryColor": "#6e40c9",
            "background": "#0d1117",
            "clusterBkg": "#0d1117",
            "clusterBorder": "#30363d",
            "titleColor": "#c9d1d9",
            "edgeLabelBackground": "#161b22",
            "fontFamily": "Inter, ui-sans-serif, system-ui, sans-serif",
        },
        "flowchart": {
            "curve": "basis",
            "htmlLabels": True,
            "nodeSpacing": 42,
            "rankSpacing": 70,
            "padding": 12,
        },
        "themeCSS": (
            ".edgePath path { animation: crdforge-dash 1.2s linear infinite; "
            "stroke-linecap: round; } "
            "@keyframes crdforge-dash { from { stroke-dashoffset: 24; } "
            "to { stroke-dashoffset: 0; } } "
            ".edgeLabel { border-radius: 6px; padding: 2px 6px; font-weight: 600; } "
            ".cluster-label { font-weight: 700; letter-spacing: .3px; }"
        ),
    }
    lines = ["%%{init: " + json.dumps(init) + "}%%", "flowchart LR"]
    lines.extend("  " + d for d in MERMAID_CLASSDEFS)
    if not model.get("namespaces"):
        lines.append('  empty(["no resources yet"]):::other')
        return "\n".join(lines) + "\n"
    styles = []
    for ns in model["namespaces"]:
        gid = _safe_id("ns_" + ns["name"])
        lines.append(f'  subgraph {gid}["namespace: {ns["name"]}"]')
        lines.append("    direction TB")
        buckets = {"net": [], "work": [], "cfg": [], "other": []}
        for item in ns["items"]:
            buckets[_mermaid_category(item)].append(item)
        meta = (
            ("net", "Network", "#58a6ff"),
            ("work", "Workloads", "#3fb950"),
            ("cfg", "Config & Secrets", "#d29922"),
            ("other", "Other", "#8b949e"),
        )
        for key, title, color in meta:
            items = buckets[key]
            if not items:
                continue
            sub_id = _safe_id(f"ns_{ns['name']}_{key}_section")
            lines.append(f'    subgraph {sub_id}["{title}"]')
            lines.append("      direction LR")
            for item in items:
                cls = _mermaid_class(item)
                lines.append(f"      {_mermaid_shape(item)}:::{cls}")
            lines.append("    end")
            styles.append(
                f"  style {sub_id} fill:#111827,stroke:{color},"
                f"stroke-width:1px,stroke-dasharray:3 3,color:{color},rx:10,ry:10")
        lines.append("  end")
        styles.insert(0, (
            f"  style {gid} fill:#0d1117,stroke:#30363d,stroke-width:2px,"
            "color:#c9d1d9,rx:14,ry:14"))

    link_groups = {"routes to": [], "selects": [], "uses": [], "": []}
    link_index = 0
    for lk in model.get("links") or []:
        label = lk.get("label") or ""
        arrow = {"routes to": "==>", "selects": "-->", "uses": "-.->"}.get(label, "-->")
        if label:
            lines.append(f'  {lk["from"]} {arrow}|{label}| {lk["to"]}')
        else:
            lines.append(f'  {lk["from"]} {arrow} {lk["to"]}')
        link_groups.setdefault(label, []).append(link_index)
        link_index += 1
    lines.extend(styles)
    link_styles = (
        ("routes to", "stroke:#a371f7,stroke-width:3px,stroke-dasharray:10 5"),
        ("selects", "stroke:#58a6ff,stroke-width:2px,stroke-dasharray:4 4"),
        ("uses", "stroke:#d29922,stroke-width:2px,stroke-dasharray:2 4"),
        ("", "stroke:#58a6ff,stroke-width:2px"),
    )
    for label, css in link_styles:
        indices = link_groups.get(label) or []
        if indices:
            lines.append(f"  linkStyle {','.join(str(i) for i in indices)} {css}")
    return "\n".join(lines) + "\n"


def _wrap_text(text, width):
    """Wrap text to width without dropping characters (keeps leading indent)."""
    width = max(1, int(width))
    out = []
    for raw in str(text or "").split("\n"):
        if len(raw) <= width:
            out.append(raw)
            continue
        lead = raw[:len(raw) - len(raw.lstrip(" \t"))]
        body = raw.strip()
        avail = max(1, width - len(lead))
        while len(body) > avail:
            cut = body.rfind(" ", 0, avail + 1)
            if cut <= 0:
                cut = avail
            out.append(lead + body[:cut].rstrip())
            body = body[cut:].strip()
        out.append(lead + body)
    return out or [""]


def boxes_text(model, width=None):
    """Return a simple ASCII boxes view (wraps lines; width=None shows full lines)."""
    if not model.get("namespaces"):
        return ["(no documents yet — select a CRD or open a chart first)"]
    logical = []
    for ns in model["namespaces"]:
        lines = []
        for item in ns["items"]:
            lines.append(f"[{item['kind']}] {item['name']}")
            for d in _detail_lines(item):
                lines.append("  " + d)
            for lk in model["links"]:
                if lk["from"] == item["id"]:
                    ln = f"  `--> {lk['to_label']}" + (f" ({lk['label']})" if lk.get("label") else "")
                    lines.append(ln)
        logical.append((ns, lines))
    if width is None:
        needed = max([len("(no resources)") + 4]
                     + [len(f" namespace: {ns['name']} ") + 4 for ns, _ in logical]
                     + [len(line) + 4 for _, lines in logical for line in lines])
        width = max(64, needed)
    inner = max(20, width - 4)
    out = []
    for ns, lines in logical:
        title = f" namespace: {ns['name']} "
        top = "+-" + title + "-" * max(0, width - len(title) - 3) + "+"
        out.append(top)
        if not ns["items"]:
            out.append("| " + "(no resources)".ljust(inner) + " |")
        else:
            for line in lines:
                for wrapped in _wrap_text(line, inner):
                    out.append("| " + wrapped[:inner].ljust(inner) + " |")
        out.append("+" + "-" * (inner + 2) + "+")
        out.append("")
    return out


# ---- pure-Python PNG renderer --------------------------------------------

_FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "10101", "01010"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    " ": ["00000"] * 7,
    ".": ["00000", "00000", "00000", "00000", "00000", "00110", "00110"],
    ",": ["00000", "00000", "00000", "00000", "00110", "00100", "01000"],
    ":": ["00000", "00110", "00110", "00000", "00110", "00110", "00000"],
    ";": ["00000", "00110", "00110", "00000", "00110", "00100", "01000"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    "_": ["00000", "00000", "00000", "00000", "00000", "00000", "11111"],
    "/": ["00001", "00001", "00010", "00100", "01000", "10000", "10000"],
    "\\": ["10000", "10000", "01000", "00100", "00010", "00001", "00001"],
    "+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
    "=": ["00000", "00000", "11111", "00000", "11111", "00000", "00000"],
    "[": ["01110", "01000", "01000", "01000", "01000", "01000", "01110"],
    "]": ["01110", "00010", "00010", "00010", "00010", "00010", "01110"],
    "(": ["00010", "00100", "01000", "01000", "01000", "00100", "00010"],
    ")": ["01000", "00100", "00010", "00010", "00010", "00100", "01000"],
    "<": ["00010", "00100", "01000", "10000", "01000", "00100", "00010"],
    ">": ["01000", "00100", "00010", "00001", "00010", "00100", "01000"],
    "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    "?": ["01110", "10001", "00001", "00010", "00100", "00000", "00100"],
    "#": ["01010", "01010", "11111", "01010", "11111", "01010", "01010"],
    "*": ["00000", "00100", "10101", "01110", "10101", "00100", "00000"],
    "'": ["00100", "00100", "01000", "00000", "00000", "00000", "00000"],
    "\"": ["01010", "01010", "10100", "00000", "00000", "00000", "00000"],
    "%": ["11001", "11001", "00010", "00100", "01000", "10011", "10011"],
    "&": ["01100", "10010", "10100", "01000", "10101", "10010", "01101"],
    "@": ["01110", "10001", "10111", "10101", "10111", "10000", "01110"],
    "|": ["00100", "00100", "00100", "00100", "00100", "00100", "00100"],
    "~": ["00000", "00000", "01000", "10101", "00010", "00000", "00000"],
    "`": ["01000", "00100", "00010", "00000", "00000", "00000", "00000"],
}

BG = (16, 23, 32)
WHITE = (235, 240, 245)
CYAN = (86, 204, 242)
BLUE = (64, 132, 224)
GREEN = (80, 200, 120)
YELLOW = (240, 200, 80)
GRAY = (130, 145, 160)
BORDER = (60, 78, 96)


class _Canvas:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.buf = bytearray(BG * (width * height))

    def px(self, x, y, color):
        if 0 <= x < self.width and 0 <= y < self.height:
            i = (y * self.width + x) * 3
            self.buf[i:i + 3] = bytes(color)

    def rect(self, x, y, w, h, color):
        for yy in range(max(0, y), min(self.height, y + h)):
            for xx in range(max(0, x), min(self.width, x + w)):
                self.px(xx, yy, color)

    def frame(self, x, y, w, h, color, thickness=2):
        self.rect(x, y, w, thickness, color)
        self.rect(x, y + h - thickness, w, thickness, color)
        self.rect(x, y, thickness, h, color)
        self.rect(x + w - thickness, y, thickness, h, color)

    def text(self, x, y, text, color, scale=2):
        cx = x
        for ch in str(text).upper():
            glyph = _FONT.get(ch, _FONT["?"])
            for row, bits in enumerate(glyph):
                for col, bit in enumerate(bits):
                    if bit == "1":
                        self.rect(cx + col * scale, y + row * scale, scale, scale, color)
            cx += 6 * scale
        return cx

    def text_width(self, text, scale=2):
        return len(str(text)) * 6 * scale

    def png(self):
        stride = self.width * 3
        raw = bytearray()
        for y in range(self.height):
            raw.append(0)
            raw.extend(self.buf[y * stride:(y + 1) * stride])

        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data
                    + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff))

        ihdr = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
                + chunk(b"IEND", b""))


def _item_png_lines(item, model):
    lines = [f"{item['kind']}: {item['name']}"]
    lines.extend(_detail_lines(item))
    for lk in model["links"]:
        if lk["from"] == item["id"]:
            ln = f"  --> {lk['to_label']}"
            if lk.get("label"):
                ln += f" ({lk['label']})"
            lines.append(ln)
    return lines


def render_png(model, path, context=""):
    """Render the deployment model to a PNG file (all lines wrapped, never cut)."""
    scale = 2
    char_w = 6 * scale
    line_h = 10 * scale
    max_chars = 100
    pad = 24
    ns_gap = 22
    title = "DEPLOYMENT VIEW"
    if context:
        title += f"  ·  {context}"
    title_lines = _wrap_text(title, max_chars)
    blocks = []
    for ns in model.get("namespaces", []):
        lines = []
        if not ns["items"]:
            lines.append(("(NO RESOURCES)", GRAY))
        for item in ns["items"]:
            color = BLUE if item["kind"] == "Service" else (
                GREEN if item["kind"] in WORKLOAD_KINDS or item["kind"] == "Pod" else CYAN)
            item_lines = _item_png_lines(item, model)
            for li, text in enumerate(item_lines):
                c = color
                if li > 0 and text.lstrip().startswith("-->"):
                    c = GRAY
                for wrapped in _wrap_text(text, max_chars):
                    lines.append((wrapped, c))
            lines.append(("", 0))
        blocks.append((ns, lines))
    longest = max([len(t) for t in title_lines]
                  + [len("CRDFORGE DEPLOYMENT DIAGRAM")]
                  + [len(f"NAMESPACE: {ns['name']}") for ns, _ in blocks]
                  + [len(text) for _, lines in blocks for text, _c in lines
                     if text] + [60])
    width = max(960, pad * 2 + longest * char_w + 12)
    total_h = pad + 66
    for bi, (ns, lines) in enumerate(blocks):
        box_h = len(lines) * line_h + 50
        total_h += box_h + (ns_gap if bi < len(blocks) - 1 else 0)
    total_h += pad
    if not blocks:
        total_h = 260
    height = max(240, total_h)
    canvas = _Canvas(width, height)
    canvas.rect(0, 0, width, 4, CYAN)
    ty = pad
    for tl in title_lines:
        canvas.text(pad, ty, tl, CYAN, scale)
        ty += line_h
    canvas.text(pad, ty + 8, "CRDFORGE DEPLOYMENT DIAGRAM", GRAY, 2)
    y = pad + 66
    if not blocks:
        for wrapped in _wrap_text("NO RESOURCES YET - SELECT A CRD OR OPEN A CHART",
                                  max_chars):
            canvas.text(pad, y, wrapped, GRAY, scale)
            y += line_h
    for ns, lines in blocks:
        box_h = len(lines) * line_h + 50
        canvas.frame(pad - 8, y, width - (pad - 8) * 2, box_h, BORDER, 2)
        header = f"NAMESPACE: {ns['name']}"
        canvas.text(pad + 8, y + 10, header, YELLOW, scale)
        iy = y + 42
        for text, c in lines:
            if text:
                canvas.text(pad + 18, iy, text, c, scale)
            iy += line_h
        y += box_h + ns_gap
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(canvas.png())
    return path


def save_diagram(model, directory, context="", prefix="deploy"):
    """Save ``<prefix>-<timestamp>.png`` and ``.mmd`` into ``directory``."""
    directory = os.path.abspath(os.path.expanduser(directory or "diagrams"))
    os.makedirs(directory, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = os.path.join(directory, f"{prefix}-{stamp}")
    n = 2
    while os.path.exists(base + ".png") or os.path.exists(base + ".mmd"):
        base = os.path.join(directory, f"{prefix}-{stamp}-{n}")
        n += 1
    png_path = base + ".png"
    mmd_path = base + ".mmd"
    render_png(model, png_path, context=context)
    with open(mmd_path, "w", encoding="utf-8") as fh:
        fh.write(mermaid_text(model))
    return {"png": png_path, "mmd": mmd_path}

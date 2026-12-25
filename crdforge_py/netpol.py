"""Small NetworkPolicy builder with a rule form."""
from __future__ import annotations

import yaml

FIELDS = [
    ("name", "Policy name", "deny-all"),
    ("namespace", "Namespace", "default"),
    ("pod_selector", "Pod selector (key=value, comma separated)", ""),
    ("policy_types", "Policy types (Ingress, Egress)", "Ingress"),
    ("allow_ingress", "Allow ingress (from_namespace=ns,pod=app=web,cidr=10.0.0.0/8)", ""),
    ("allow_egress", "Allow egress (to pod=app=db,cidr=10.0.0.0/8)", ""),
]


def _pairs(text):
    out = {}
    for piece in str(text or "").split(","):
        if "=" in piece:
            k, v = piece.split("=", 1)
            k, v = k.strip(), v.strip()
            if k and v:
                out[k] = v
    return out


def _selector(labels):
    if not labels:
        return {}
    return {"matchLabels": labels}


def _peer(text):
    """Build one NetworkPolicy peer from a small key=value form."""
    data = {}
    pod_labels = {}
    for key, val in _pairs(text).items():
        if key in ("pod", "pod_selector", "labels"):
            pod_labels.update(_pairs(val))
        else:
            data[key] = val
    peer = {}
    ns = data.pop("from_namespace", data.pop("to_namespace", data.pop("namespace", "")))
    cidr = data.pop("cidr", "")
    pod_labels.update({k: v for k, v in data.items() if k not in ("pod",)})
    if ns:
        peer["namespaceSelector"] = _selector({"kubernetes.io/metadata.name": ns})
    if pod_labels:
        peer["podSelector"] = _selector(pod_labels)
    if cidr:
        peer["ipBlock"] = {"cidr": cidr}
    return peer or {}


def build_policy(values):
    """Build a Networking v1 NetworkPolicy dict from form values."""
    v = values if isinstance(values, dict) else {}
    name = str(v.get("name") or "deny-all").strip() or "deny-all"
    namespace = str(v.get("namespace") or "default").strip() or "default"
    types = [t.strip() for t in str(v.get("policy_types") or "Ingress").split(",")
             if t.strip() in ("Ingress", "Egress")] or ["Ingress"]
    policy = {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": name, "namespace": namespace},
        "spec": {
            "podSelector": _selector(_pairs(v.get("pod_selector"))),
            "policyTypes": types,
        },
    }
    if "Ingress" in types:
        raw = [x.strip() for x in str(v.get("allow_ingress") or "").split(";") if x.strip()]
        policy["spec"]["ingress"] = [{"from": [_peer(x)]} for x in raw] if raw else []
    if "Egress" in types:
        raw = [x.strip() for x in str(v.get("allow_egress") or "").split(";") if x.strip()]
        policy["spec"]["egress"] = [{"to": [_peer(x)]} for x in raw] if raw else []
    return policy


def policy_yaml(values):
    return yaml.safe_dump(build_policy(values), sort_keys=False)

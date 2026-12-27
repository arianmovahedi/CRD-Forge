"""Simple policy checks for Kubernetes manifests."""
from __future__ import annotations

import json
import os

import yaml

from . import config as config_mod

DEFAULT_RULES = {
    "require_labels": ["app.kubernetes.io/name"],
    "allowed_registries": [],
    "require_resource_limits": False,
    "deny_latest_tag": False,
    "require_non_root": False,
    "deny_privileged": True,
    "require_namespace": False,
    "allowed_namespaces": [],
}

_WORKLOADS = {"Pod", "Deployment", "StatefulSet", "DaemonSet", "ReplicaSet",
              "Job", "CronJob", "ReplicationController"}


def load_policy(policy_file=None, config=None):
    rules = dict(DEFAULT_RULES)
    cfg = config if isinstance(config, dict) else config_mod.load_safe()
    path = policy_file or str(cfg.get("policy_file") or "").strip()
    if path:
        with open(os.path.expanduser(path), encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            rules.update(data)
    # optional simple config keys
    labels = str(cfg.get("policy_required_labels") or "").strip()
    if labels:
        rules["require_labels"] = [x.strip() for x in labels.split(",") if x.strip()]
    registries = str(cfg.get("policy_allowed_registries") or "").strip()
    if registries:
        rules["allowed_registries"] = [x.strip() for x in registries.split(",") if x.strip()]
    if cfg.get("policy_require_limits"):
        rules["require_resource_limits"] = True
    if cfg.get("policy_deny_latest"):
        rules["deny_latest_tag"] = True
    if cfg.get("policy_require_non_root"):
        rules["require_non_root"] = True
    return rules


def _pod_spec(doc):
    kind = doc.get("kind")
    spec = doc.get("spec") or {}
    if kind == "Pod":
        return spec
    if kind == "CronJob":
        return (((spec.get("jobTemplate") or {}).get("spec") or {}).get("template") or {}).get("spec") or {}
    return (spec.get("template") or {}).get("spec") or {}


def _containers(doc):
    pod = _pod_spec(doc)
    return list(pod.get("containers") or []) + list(pod.get("initContainers") or [])


def check_doc(doc, rules=None):
    rules = rules or load_policy()
    findings = []
    if not isinstance(doc, dict):
        return findings
    kind = str(doc.get("kind") or "")
    meta = doc.get("metadata") or {}
    name = str(meta.get("name") or meta.get("generateName") or "<unnamed>")
    where = f"{kind}/{name}"
    labels = meta.get("labels") or {}
    for key in rules.get("require_labels") or []:
        if key not in labels:
            findings.append({"rule": "require_labels", "target": where,
                             "message": f"missing required label: {key}", "severity": "error"})
    namespace = str(meta.get("namespace") or "")
    if rules.get("require_namespace") and not namespace and kind not in ("Namespace", "ClusterRole", "ClusterRoleBinding", "CustomResourceDefinition"):
        findings.append({"rule": "require_namespace", "target": where,
                         "message": "metadata.namespace is required", "severity": "error"})
    allowed_ns = rules.get("allowed_namespaces") or []
    if allowed_ns and namespace and namespace not in allowed_ns:
        findings.append({"rule": "allowed_namespaces", "target": where,
                         "message": f"namespace not allowed: {namespace}", "severity": "error"})
    if kind in _WORKLOADS or kind not in ("ConfigMap", "Secret", "Service", "ServiceAccount",
                                           "Ingress", "Namespace", "CustomResourceDefinition"):
        containers = _containers(doc)
        if kind in _WORKLOADS:
            pod = _pod_spec(doc)
            policy = pod.get("securityContext") or {}
            if rules.get("require_non_root") and not policy.get("runAsNonRoot"):
                findings.append({"rule": "require_non_root", "target": where,
                                 "message": "pod must set runAsNonRoot: true", "severity": "error"})
            if rules.get("deny_privileged") and policy.get("privileged"):
                findings.append({"rule": "deny_privileged", "target": where,
                                 "message": "privileged pod is not allowed", "severity": "error"})
        for c in containers:
            cname = c.get("name", "container")
            image = str(c.get("image") or "")
            if not image:
                findings.append({"rule": "image", "target": f"{where}:{cname}",
                                 "message": "container image is empty", "severity": "error"})
            else:
                allowed = rules.get("allowed_registries") or []
                if allowed and not any(image.startswith(reg.rstrip("/") + "/") for reg in allowed):
                    findings.append({"rule": "allowed_registries", "target": f"{where}:{cname}",
                                     "message": f"image registry not allowed: {image}", "severity": "error"})
                if rules.get("deny_latest_tag") and (image.endswith(":latest") or ":" not in image.split("/")[-1]):
                    findings.append({"rule": "deny_latest_tag", "target": f"{where}:{cname}",
                                     "message": f"image uses latest or no tag: {image}", "severity": "error"})
            limits = (c.get("resources") or {}).get("limits") or {}
            if rules.get("require_resource_limits") and not (limits.get("cpu") and limits.get("memory")):
                findings.append({"rule": "require_resource_limits",
                                 "target": f"{where}:{cname}",
                                 "message": "cpu and memory limits are required",
                                 "severity": "error"})
            sec = c.get("securityContext") or {}
            if rules.get("require_non_root") and sec.get("runAsNonRoot") is False:
                findings.append({"rule": "require_non_root", "target": f"{where}:{cname}",
                                 "message": "runAsNonRoot is false", "severity": "error"})
            if rules.get("deny_privileged") and sec.get("privileged"):
                findings.append({"rule": "deny_privileged", "target": f"{where}:{cname}",
                                 "message": "privileged container is not allowed",
                                 "severity": "error"})
    return findings


def check_path(path, rules=None, strict=False):
    """Check one YAML/JSON manifest file or directory. Returns list of findings."""
    rules = rules or load_policy()
    files = []
    if os.path.isdir(path):
        for root, _dirs, names in os.walk(path):
            for n in sorted(names):
                if n.endswith((".yaml", ".yml", ".json")):
                    files.append(os.path.join(root, n))
    else:
        files = [path]
    findings = []
    for file in files:
        try:
            with open(file, encoding="utf-8") as fh:
                docs = list(yaml.safe_load_all(fh))
        except Exception as exc:
            findings.append({"rule": "parse", "target": file,
                             "message": str(exc), "severity": "error"})
            continue
        for doc in docs:
            if doc:
                for f in check_doc(doc, rules):
                    f["file"] = file
                    findings.append(f)
    return findings


def check_text(text, rules=None):
    rules = rules or load_policy()
    findings = []
    for doc in yaml.safe_load_all(text):
        if doc:
            findings.extend(check_doc(doc, rules))
    return findings

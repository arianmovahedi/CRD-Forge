"""Build copyable manifest text in formats other than plain YAML."""
from __future__ import annotations

import os

import yaml

from . import redact

FORMATS = [
    ("yaml", "YAML (clean manifest)"),
    ("redacted", "YAML with Secret values masked"),
    ("kubectl", "kubectl commands (apply from stdin)"),
    ("kustomize", "Kustomize kustomization.yaml"),
    ("argocd", "Argo CD Application"),
]


def _meta(doc):
    meta = doc.get("metadata") if isinstance(doc, dict) else None
    return meta if isinstance(meta, dict) else {}


def _dump(docs):
    return yaml.safe_dump_all([d for d in docs if d is not None],
                              sort_keys=False, default_flow_style=False)


def kubectl_commands(docs, context=None):
    body = _dump(docs).rstrip() + "\n"
    prefix = "kubectl"
    if context:
        prefix += f" --context {context}"
    return f"{prefix} apply -f - <<'EOF'\n{body}EOF\n"


def kustomization(docs, path=None):
    """Return a small kustomization.yaml for the manifest file."""
    basename = os.path.basename(path) if path else "manifest.yaml"
    data = {
        "apiVersion": "kustomize.config.k8s.io/v1beta1",
        "kind": "Kustomization",
        "resources": [basename],
    }
    namespaces = set()
    for doc in docs or []:
        ns = str(_meta(doc).get("namespace") or "").strip()
        if ns:
            namespaces.add(ns)
    if len(namespaces) == 1:
        data["namespace"] = next(iter(namespaces))
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)


def argocd_application(docs, path=None, name=None, namespace=None,
                       repo_url=None, project=None, target_path=None):
    """Return an Argo CD Application that points at the manifest folder."""
    docs = [d for d in (docs or []) if isinstance(d, dict)]
    first = _meta(docs[0]) if docs else {}
    app_name = name or (str(first.get("name") or "") + "-app"
                        if first.get("name") else "my-app")
    dest_ns = namespace or str(first.get("namespace") or "") or "default"
    if target_path:
        source_path = target_path
    elif path:
        source_path = os.path.dirname(path) or "."
    else:
        source_path = "."
    data = {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Application",
        "metadata": {"name": app_name, "namespace": "argocd"},
        "spec": {
            "project": project or "default",
            "source": {
                "repoURL": repo_url or "https://git.example.com/REPLACE_ME.git",
                "targetRevision": "HEAD",
                "path": source_path,
            },
            "destination": {
                "server": "https://kubernetes.default.svc",
                "namespace": dest_ns,
            },
            "syncPolicy": {"automated": {"prune": False, "selfHeal": False}},
        },
    }
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)


def build(fmt, docs, path=None, context=None, name=None, namespace=None,
          repo_url=None, project=None, target_path=None):
    """Return copy text for ``fmt`` or raise ``ValueError``."""
    docs = [d for d in (docs or []) if d is not None]
    if fmt == "yaml":
        return _dump(docs)
    if fmt == "redacted":
        return redact.dump_documents(redact.redact_documents(docs))
    if fmt == "kubectl":
        return kubectl_commands(docs, context=context)
    if fmt == "kustomize":
        return kustomization(docs, path=path)
    if fmt == "argocd":
        return argocd_application(docs, path=path, name=name, namespace=namespace,
                                  repo_url=repo_url, project=project,
                                  target_path=target_path)
    raise ValueError(f"unknown copy format: {fmt}")

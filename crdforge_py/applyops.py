"""Apply helpers: resource refs, failure explanations, and Ready checks.

Pure helpers live here.  The kubectl calls are in ``cluster.py`` so tests can
patch one runner.
"""
from __future__ import annotations

import re

import yaml

# kind (lowercase) -> kubectl resource name / plural when simple rules fail.
_PLURALS = {
    "endpoints": "endpoints",
    "ingress": "ingresses",
    "networkpolicy": "networkpolicies",
    "podsecuritypolicy": "podsecuritypolicies",
    "storageclass": "storageclasses",
    "priorityclass": "priorityclasses",
    "runtimeclass": "runtimeclasses",
    "ingressclass": "ingressclasses",
    "volumeattachment": "volumeattachments",
    "resourcequota": "resourcequotas",
    "limitrange": "limitranges",
    "poddisruptionbudget": "poddisruptionbudgets",
    "horizontalpodautoscaler": "horizontalpodautoscalers",
    "serviceaccount": "serviceaccounts",
    "persistentvolume": "persistentvolumes",
    "persistentvolumeclaim": "persistentvolumeclaims",
    "customresourcedefinition": "customresourcedefinitions",
    "namespace": "namespaces",
    "service": "services",
    "secret": "secrets",
    "configmap": "configmaps",
    "deployment": "deployments",
    "statefulset": "statefulsets",
    "daemonset": "daemonsets",
    "replicaset": "replicasets",
    "cronjob": "cronjobs",
    "job": "jobs",
    "pod": "pods",
    "node": "nodes",
    "pvc": "persistentvolumeclaims",
    "pv": "persistentvolumes",
}


def pluralize(kind):
    k = (kind or "").strip().lower()
    if not k:
        return ""
    if k in _PLURALS:
        return _PLURALS[k]
    if k.endswith("y") and not k.endswith(("ay", "ey", "iy", "oy", "uy")):
        return k[:-1] + "ies"
    if k.endswith(("s", "x", "z", "ch", "sh")):
        return k + "es"
    return k + "s"


def resource_name(kind, api_version=""):
    """Return a kubectl resource name such as ``volumes.longhorn.io``."""
    plural = pluralize(kind)
    group = ""
    if isinstance(api_version, str) and "/" in api_version:
        group = api_version.split("/", 1)[0]
    if group:
        return f"{plural}.{group}"
    return plural


def resource_from_doc(doc):
    """Return {'kind', 'name', 'namespace', 'api_version', 'resource'}."""
    if not isinstance(doc, dict):
        return None
    kind = str(doc.get("kind") or "").strip()
    meta = doc.get("metadata")
    name = ""
    namespace = ""
    if isinstance(meta, dict):
        name = str(meta.get("name") or "").strip()
        namespace = str(meta.get("namespace") or "").strip()
    if not kind or not name:
        return None
    api_version = str(doc.get("apiVersion") or "").strip()
    return {
        "kind": kind, "name": name, "namespace": namespace,
        "api_version": api_version,
        "resource": resource_name(kind, api_version),
    }


def parse_resources_text(text):
    """Parse manifest text into resource refs (unnamed/invalid docs skipped)."""
    out = []
    try:
        docs = list(yaml.safe_load_all(text or ""))
    except yaml.YAMLError:
        return out
    for doc in docs:
        ref = resource_from_doc(doc)
        if ref is not None:
            out.append(ref)
    return out


def parse_resources_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return []
    return parse_resources_text(text)


def ref_label(ref):
    ns = f" -n {ref['namespace']}" if ref.get("namespace") else ""
    return f"{ref['kind']}/{ref['name']}{ns}"


# ---- failure explanation --------------------------------------------------

_RULES = [
    {
        "id": "webhook",
        "pattern": re.compile(
            r'admission webhook ["\']?([\w.\-/]+)["\']? denied the request:?\s*(.*)',
            re.I),
        "title": "Admission webhook rejected the change",
        "hint": "Read the webhook message. Check the webhook policy and the "
                "webhook pod logs in the cluster. Fix the field or ask the "
                "policy owner to allow it.",
    },
    {
        "id": "quota",
        "pattern": re.compile(
            r'(?:exceeded quota:?\s*([\w.\-/]+)|exceeded quota.*?resource\s+([\w.\-/]+))',
            re.I),
        "title": "Namespace quota exceeded",
        "hint": "Free unused objects in the namespace or ask the cluster admin "
                "to raise the ResourceQuota.",
    },
    {
        "id": "limitrange",
        "pattern": re.compile(
            r'(minimum|maximum|LimitRange|must be (?:greater|less) than or equal|'
            r'is forbidden:.*?(?:cpu|memory|storage))', re.I),
        "title": "LimitRange blocked the resource size",
        "hint": "Change the requested or limit values to fit the LimitRange "
                "in this namespace.",
    },
    {
        "id": "forbidden",
        "pattern": re.compile(
            r'(forbidden|cannot (get|list|watch|create|update|patch|delete)\b|'
            r'is forbidden: user .* cannot)', re.I),
        "title": "Access denied by RBAC",
        "hint": "The current user lacks permission. Open the RBAC screen and "
                "press i to run a kubectl auth can-i check for this verb and "
                "resource.",
    },
    {
        "id": "no-kind",
        "pattern": re.compile(
            r'no matches for kind ["\']?([\w.]+)["\']? in version ["\']?([^"\']+)',
            re.I),
        "title": "The CRD for this kind is not installed",
        "hint": "Install the CRD first, or check the apiVersion against the "
                "CRD installed in this cluster.",
    },
    {
        "id": "immutable",
        "pattern": re.compile(r'(field is immutable|.*immutable.*)', re.I),
        "title": "An immutable field cannot change",
        "hint": "Remove the changed field, or delete and recreate the object "
                "with a new name.",
    },
    {
        "id": "unknown-field",
        "pattern": re.compile(
            r'(unknown field|field not declared|strict decoding error)', re.I),
        "title": "The cluster does not accept this field",
        "hint": "The installed CRD version may be older than the bundled "
                "schema. Refresh the schema or remove the field.",
    },
    {
        "id": "namespace",
        "pattern": re.compile(r'namespaces? ["\']?([\w.\-]+)["\']? not found', re.I),
        "title": "The namespace does not exist",
        "hint": "Create the namespace first or set metadata.namespace to an "
                "existing namespace.",
    },
    {
        "id": "validation",
        "pattern": re.compile(
            r'(is invalid:|validation failed|ValidationError|'
            r'required value|Invalid value:|missing required field)', re.I),
        "title": "The API server rejected a field value",
        "hint": "Read the invalid field path and fix the value, or update the "
                "schema with crdforge refresh.",
    },
    {
        "id": "helmlock",
        "pattern": re.compile(
            r'another operation \(install/upgrade/rollback\) is in progress', re.I),
        "title": "Helm has a pending operation",
        "hint": "Wait for the other Helm job to finish, or press r on the Helm "
                "screen to inspect history and roll back to a good revision.",
    },
    {
        "id": "helmowned",
        "pattern": re.compile(
            r'rendered manifests contain a resource that already exists|'
            r'invalid ownership metadata', re.I),
        "title": "A resource already exists outside this Helm release",
        "hint": "Adopt the resource with Helm labels and annotations, or "
                "delete it before the install, or change the release name.",
    },
    {
        "id": "conflict",
        "pattern": re.compile(
            r'(AlreadyExists|the object has been modified|Operation cannot be fulfilled)', re.I),
        "title": "The object changed at the same time",
        "hint": "Import the live object or press r and run the apply again.",
    },
    {
        "id": "connection",
        "pattern": re.compile(
            r'(Unable to connect to the server|connection refused|no such host|'
            r'i/o timeout|dial tcp|the server doesn.t have a resource type|'
            r'You must be logged in|Unauthorized|forbidden:.*system:anonymous|'
            r'certificate signed by unknown authority)', re.I),
        "title": "The cluster is not reachable or the login expired",
        "hint": "Check the kubeconfig context and your credentials, then run "
                "the apply again.",
    },
]


def explain_failure(text):
    """Return a list of findings for a kubectl or helm error text.

    Each finding has ``id``, ``title``, ``detail`` and ``hint``.
    """
    raw = (text or "").strip()
    if not raw:
        return []
    findings = []
    seen = set()
    for rule in _RULES:
        m = rule["pattern"].search(raw)
        if not m or rule["id"] in seen:
            continue
        seen.add(rule["id"])
        detail = ""
        if rule["id"] == "webhook":
            name = m.group(1)
            msg = (m.group(2) or "").strip()
            detail = f"Webhook {name}" + (f": {msg}" if msg else "")
        elif rule["id"] == "quota":
            detail = (m.group(0) or "").strip()
        elif rule["id"] == "no-kind":
            detail = f"{m.group(1)} is not served in version {m.group(2)}"
        elif rule["id"] == "namespace":
            detail = f"Namespace {m.group(1)} was not found"
        else:
            line = (m.group(0) or "").strip()
            detail = line if len(line) <= 160 else line[:157] + "..."
        findings.append({
            "id": rule["id"],
            "title": rule["title"],
            "detail": detail,
            "hint": rule["hint"],
        })
    if not findings:
        first = next((ln.strip() for ln in raw.splitlines() if ln.strip()), "")
        findings.append({
            "id": "unknown",
            "title": "The command failed",
            "detail": first[:160],
            "hint": "Read the output above. Check the object and the cluster "
                    "events for this resource, then try again.",
        })
    return findings


def explain_text(text, prefix="Why it failed"):
    """Format ``explain_failure`` findings as plain text lines."""
    findings = explain_failure(text)
    if not findings:
        return ""
    lines = ["", f"{prefix}:"]
    for f in findings:
        lines.append(f"- {f['title']}")
        if f.get("detail"):
            lines.append(f"  {f['detail']}")
        if f.get("hint"):
            lines.append(f"  Next step: {f['hint']}")
    return "\n".join(lines)


def with_explanation(output, prefix="Why it failed"):
    """Append the explanation block to command output."""
    block = explain_text(output, prefix=prefix)
    if not block:
        return output or ""
    return ((output or "").rstrip() + block).strip()


# ---- Ready / condition checks --------------------------------------------

def parse_conditions(obj):
    """Return status.conditions as a list of small dicts."""
    status = obj.get("status") if isinstance(obj, dict) else None
    raw = status.get("conditions") if isinstance(status, dict) else None
    out = []
    if isinstance(raw, list):
        for c in raw:
            if not isinstance(c, dict):
                continue
            out.append({
                "type": str(c.get("type") or ""),
                "status": str(c.get("status") or ""),
                "reason": str(c.get("reason") or ""),
                "message": str(c.get("message") or ""),
            })
    return out


def ready_state(obj):
    """Classify a live object as ready, pending, or deleting.

    Returns {'state': 'ready'|'pending'|'deleting', 'reason', 'message',
    'conditions': [...]}.
    """
    if not isinstance(obj, dict):
        return {"state": "pending", "reason": "no object data", "message": "",
                "conditions": []}
    meta = obj.get("metadata") if isinstance(obj.get("metadata"), dict) else {}
    conditions = parse_conditions(obj)
    if meta.get("deletionTimestamp"):
        return {"state": "deleting", "reason": "deletionTimestamp is set",
                "message": "The object is terminating.", "conditions": conditions}
    status = obj.get("status") if isinstance(obj.get("status"), dict) else {}
    for cond_type in ("Ready", "Available"):
        for c in conditions:
            if c["type"] != cond_type:
                continue
            if c["status"] == "True":
                return {"state": "ready", "reason": c["reason"] or f"{cond_type}=True",
                        "message": c["message"], "conditions": conditions}
            if c["status"] == "False":
                return {"state": "pending", "reason": c["reason"] or f"{cond_type}=False",
                        "message": c["message"], "conditions": conditions}
    phase = str(status.get("phase") or "").strip()
    if phase in ("Running", "Succeeded", "Active", "Bound"):
        return {"state": "ready", "reason": f"phase={phase}", "message": "",
                "conditions": conditions}
    if phase in ("Pending", "ContainerCreating", "Terminating", "Failed"):
        return {"state": "pending", "reason": f"phase={phase}", "message": "",
                "conditions": conditions}
    if conditions:
        # No Ready condition: use the first condition as the signal.
        c = conditions[0]
        state = "ready" if c["status"] == "True" else "pending"
        return {"state": state, "reason": f"{c['type']}={c['status']}",
                "message": c["message"], "conditions": conditions}
    if status:
        return {"state": "ready", "reason": "has status", "message": "",
                "conditions": conditions}
    # Objects without conditions/status are treated as ready once they exist.
    return {"state": "ready", "reason": "object exists", "message": "",
            "conditions": conditions}

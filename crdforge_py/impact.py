"""Delete impact checks: find objects that depend on one resource."""
from __future__ import annotations


def dependent(kind, name, namespace, reason):
    return {"kind": str(kind), "name": str(name),
            "namespace": str(namespace or ""), "reason": str(reason)}


def _owner_matches(item, kind, name):
    meta = item.get("metadata") if isinstance(item, dict) else {}
    refs = meta.get("ownerReferences") if isinstance(meta, dict) else None
    want = str(name or "").lower() + ":" + str(kind or "").lower()
    for ref in refs or []:
        if not isinstance(ref, dict):
            continue
        rk = str(ref.get("kind") or "").lower()
        rn = str(ref.get("name") or "").lower()
        if f"{rn}:{rk}" == want:
            return True
    return False


def _labels_match(selector, labels):
    if not isinstance(selector, dict) or not selector:
        return False
    if not isinstance(labels, dict):
        return False
    return all(str(labels.get(k)) == str(v) for k, v in selector.items())


def pod_uses_secret(pod, name, namespace, kind="Secret"):
    """Return True when a Pod mounts or reads the named Secret/ConfigMap."""
    if not isinstance(pod, dict):
        return False
    meta = pod.get("metadata") or {}
    if namespace and str(meta.get("namespace") or "") != namespace:
        return False
    spec = pod.get("spec") or {}
    if not isinstance(spec, dict):
        return False
    if kind == "Secret" and name:
        for ref in spec.get("imagePullSecrets") or []:
            if isinstance(ref, dict) and ref.get("name") == name:
                return True
    for vol in spec.get("volumes") or []:
        if not isinstance(vol, dict):
            continue
        if kind == "Secret" and isinstance(vol.get("secret"), dict) \
                and vol["secret"].get("secretName") == name:
            return True
        if kind == "ConfigMap" and isinstance(vol.get("configMap"), dict) \
                and vol["configMap"].get("name") == name:
            return True
        if kind == "PersistentVolumeClaim" \
                and isinstance(vol.get("persistentVolumeClaim"), dict) \
                and vol["persistentVolumeClaim"].get("claimName") == name:
            return True
        if kind == "ServiceAccount" and vol.get("name") == name:
            return True
    for field in ("containers", "initContainers", "ephemeralContainers"):
        for c in spec.get(field) or []:
            if not isinstance(c, dict):
                continue
            for env in c.get("env") or []:
                if not isinstance(env, dict):
                    continue
                vf = env.get("valueFrom") or {}
                if not isinstance(vf, dict):
                    continue
                if kind == "Secret" and isinstance(vf.get("secretKeyRef"), dict) \
                        and vf["secretKeyRef"].get("name") == name:
                    return True
                if kind == "ConfigMap" and isinstance(vf.get("configMapKeyRef"), dict) \
                        and vf["configMapKeyRef"].get("name") == name:
                    return True
            for env in c.get("envFrom") or []:
                if not isinstance(env, dict):
                    continue
                if kind == "Secret" and isinstance(env.get("secretRef"), dict) \
                        and env["secretRef"].get("name") == name:
                    return True
                if kind == "ConfigMap" and isinstance(env.get("configMapRef"), dict) \
                        and env["configMapRef"].get("name") == name:
                    return True
    return False


def pod_uses_pvc(pod, name, namespace):
    return pod_uses_secret(pod, name, namespace, kind="PersistentVolumeClaim")


def pod_on_node(pod, node):
    if not isinstance(pod, dict):
        return False
    return str((pod.get("spec") or {}).get("nodeName") or "") == str(node or "")


def ingress_uses_service(ing, name, namespace):
    if not isinstance(ing, dict):
        return False
    meta = ing.get("metadata") or {}
    if namespace and str(meta.get("namespace") or "") != namespace:
        return False
    spec = ing.get("spec") or {}
    if not isinstance(spec, dict):
        return False
    default = (((spec.get("defaultBackend") or {}).get("service") or {}).get("name"))
    if default == name:
        return True
    for rule in spec.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        for path in ((rule.get("http") or {}).get("paths") or []):
            if not isinstance(path, dict):
                continue
            sn = (((path.get("backend") or {}).get("service") or {}).get("name"))
            if sn == name:
                return True
    return False


def pod_references_service_account(pod, name, namespace):
    if not isinstance(pod, dict):
        return False
    meta = pod.get("metadata") or {}
    if namespace and str(meta.get("namespace") or "") != namespace:
        return False
    return str((pod.get("spec") or {}).get("serviceAccountName") or "") == name


def summarize(target, dependents, errors=None, notes=None, limit=100):
    deps = list(dependents or [])
    shown = deps[:limit]
    return {
        "target": target,
        "dependents": shown,
        "count": len(deps),
        "truncated": len(deps) > len(shown),
        "errors": [str(e) for e in (errors or []) if e],
        "notes": [str(n) for n in (notes or []) if n],
    }

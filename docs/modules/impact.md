# `impact.py`

Pure helpers for the delete impact check.

## Functions

- `dependent(kind, name, namespace, reason)` — one dependent row.
- `pod_uses_secret(pod, name, namespace, kind="Secret")` — check volumes, env,
  envFrom, and imagePullSecrets for a Secret or ConfigMap reference.
- `pod_uses_pvc(pod, name, namespace)` — check PVC volume mounts.
- `pod_on_node(pod, node)` — check `spec.nodeName`.
- `ingress_uses_service(ing, name, namespace)` — check default and path
  backends.
- `pod_references_service_account(pod, name, namespace)` — check
  `spec.serviceAccountName`.
- `summarize(target, dependents, errors=None, notes=None, limit=100)` — cap
  the list and return counts, errors, and notes.

## Related

`cluster.delete_impact` gathers dependents with kubectl reads. The resources
screen opens the result with `I`, and the first `d` shows a short summary in
the footer.

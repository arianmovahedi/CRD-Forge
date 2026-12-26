# `cluster.py`

All live kubectl and helm calls go through this module. Tests patch a single
runner (`run` or `_run`). Helpers return plain data and never raise for a
missing binary.

## Functions

- `run(args, timeout=25)` / `_run(binary, args, timeout=25)` — run a command
  and return `RunResult(ok, out, err, code, missing)`.
- `list_contexts()`, `current_context()` — kubeconfig contexts.
- `cluster_overview(context=None)` — version, namespaces, nodes, pod counts,
  and optional `kubectl top nodes` usage.
- `list_pods(context=None)`, `pod_logs(context, namespace, name, tail=200,
  container=None, previous=False)` — log reader data.
- `get_object(context, kind, name, namespace=None)` — live object YAML for
  import and the resource view.
- `apply_manifest(context, path)`, `dry_run_manifest(context, path)`,
  `diff_manifest(context, path)` — apply, server dry-run, and diff.
- `parse_cani_request(text)`, `can_i(context, request)`,
  `can_i_allowed(result)` — `kubectl auth can-i` check for the RBAC screen.
- `list_finalizers(context, kind, namespace=None)`,
  `remove_finalizers(context, kind, name, namespace, remaining)` — list
  objects with finalizers and patch the list (empty removes it).
- `object_ready(context, ref)`, `check_ready(context, refs)`,
  `wait_ready(context, refs, timeout=60, interval=1.5, ...)` — readiness
  snapshot and polling for the Wait for ready screen. Readiness rules live in
  `applyops.ready_state`.
- `helm_apply(context, release, chart_dir, namespace=None, dry_run=False)` —
  `helm upgrade --install`.
- `list_namespaces(context=None)`, `list_resources(context, kind,
  namespace=None)` — resource list data.
- `delete_resource`, `scale_resource`, `restart_resource` — resource actions.
- `get_events(context, namespace=None)` — recent events, newest first.
- `port_forward_command`, `port_forward_text`, `start_port_forward` — build and
  start a background `kubectl port-forward`.


## Node, certificate, storage, RBAC, and Helm helpers

- `certificate_expiry(context=None)` and `_parse_cert_metrics` — read APIServer
  and kubelet certificate metrics and compute days left.
- `parse_pem_expiry(pem)` — days left for a PEM certificate.
- `ingress_certificates(context=None)` — Ingress hosts/backends, cert-manager
  Certificates, and TLS Secret expiry.
- `storage_overview(context=None)` — PVCs, StorageClasses, Longhorn volumes.
- `rbac_overview(context=None)` — bindings, wildcard roles, and broad-permission findings.
- `node_health(context=None)`, `cordon_node`, `drain_node`.
- `helm_history`, `helm_values`, `helm_rollback`.

# `security.py`

Security checks for manifests and live clusters.

## Functions

- `scan_pod_spec(spec, target, kind="Pod")` — checks host networking, host
  paths, privileged containers, privilege escalation, root user, writable root
  filesystem, added capabilities, image `latest` tags, resource limits and
  requests, Secret env vars, and default service accounts.
- `scan_manifest(docs)` — runs pod checks on workloads, flags public Services
  and Secret `stringData`, and returns findings, severity counts, and a
  0–100 score.
- `scan_cluster(context=None)` — scans live pods, Services, nodes, certificate
  expiry, and RBAC. Returns findings plus context and errors.
- `summarize(findings)` — sorts findings and computes counts and score.

## TUI

Root menu `k` or **Cluster → Security** runs the cluster scan. Press `m` to
switch to the current manifest scan. `S` in the browser or Generate screen
opens the manifest scan and returns there on `Esc`.

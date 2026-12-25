# `clitools.py`

Tool specifications for the non-kubectl CLI command builders. Each spec is a
`crdforge_py.kubectl.ToolSpec` plugged into the same wizard state, renderer,
copy, and run pipeline as the kubectl builder.

## Data

- `SPECS` — dict of `ToolSpec` for `cilium`, `vault`, `cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, and `helm`.
- `TOOL_KEYS` — ordered CLI Tools menu entries:
  `["kubectl", "cilium", "vault", "cnpg", "argo", "longhorn", "velero", "ctr", "crictl", "etcdctl", "helm"]`.
- `TOOL_META` — per-tool menu metadata: display label, command string, blurb,
  and search keywords. `kubectl` metadata is defined here too, while its spec
  lives in `kubectl.py`.

## Builders

- `_text`, `_pos`, `_toggle`, `_choice` — create `FlagDef` objects with required,
  equals, token, or multi-line options.
- `_action` — creates an `ActionDef` with an optional per-action binary.
- `_collect` — converts `(ActionDef, [FlagDef, ...])` pairs into a
  `ToolSpec`. For `cnpg`, it rewrites action words to `cnpg <cmd>` with binary
  `kubectl`. Actions listed in `custom_ids` use the
  `action → custom → review` pipeline; the others use
  `action → flags → extra → review`.
- `_warnings` — required-flag warnings formatted as
  `"<label> is required — <help>"`.

## Tool scopes

- **cilium** (26 actions, binary `cilium`) — status, version, config view,
  endpoint list/get/health/events, service list/get, policy get/trace, identity
  list/get, ip list, node list, BGP peers/routes, encrypt status, clustermesh
  status, Hubble status/observe/enable/disable, monitor, debuginfo, custom.
- **vault** (34 actions, binary `vault`) — status, login, KV get/put/patch/
  delete/list/metadata get/rollback/enable-versioning, secrets list/enable/
  disable/tune, auth list/enable/disable, policy list/read/write/delete,
  token create/lookup/revoke, operator init/unseal/seal/step-down, server,
  generic read/write/delete/list, custom.
- **cnpg** (19 actions, binary `kubectl`, word `cnpg <cmd>`) — status,
  install, uninstall, backup, restore, restart, reload, hibernate/unhibernate,
  promote, destroy, logs, psql, pgbench, report, maintenance set/unset,
  certificate, custom.
- **argo** (36 actions) — Argo CD actions use binary `argocd`: version, login,
  logout, context, app list/get/diff/sync/wait/delete/rollback/history/logs/
  terminate-op/create, cluster list/add/rm, repo list/add/rm, proj
  list/create, plus `custom_argocd`. Argo Rollouts actions use binary
  `kubectl` with words `argo rollouts …`: list, get, status, promote, abort,
  retry, undo, restart, set image, dashboard, version, plus
  `custom_rollouts`.
- **longhorn** (11 actions, binary `longhornctl`) — check preflight, install
  preflight (and stop), get replica, checksum volume, diagnose, export replica
  (and stop), trim volume, version, custom.
- **velero** (25 actions, binary `velero`) — version, install, uninstall, get,
  describe, delete, backup/restore/schedule create/get/delete/describe,
  backup-location get, snapshot-location get, plugin add/remove/get, repo get,
  custom.
- **ctr** (27 actions, binary `ctr`) — version, namespaces list/create/remove,
  containers list/info/remove/task exec, images list/pull/push/inspect/remove/
  tag/export/import, run, tasks list/kill/pause/resume/remove, snapshots list,
  plugins list, content list, custom.
- **crictl** (23 actions, binary `crictl`) — version, info, pods, ps, inspect,
  inspectp, inspecti, logs, images, pull, rmi, stats, statsps, runp, stopp, rmp,
  create, start, stop, rm, exec, imagefsinfo, custom.
- **etcdctl** (26 actions, binary `etcdctl`) — version, endpoint health/status,
  member list/add/remove/update, put, get, del, watch, lease grant/list/revoke/
  timetolive, snapshot save/status/restore, compact, defrag, alarm list/disarm,
  check perf, custom.
- **helm** (24 actions, binary `helm`) — version, repo add/update/list/remove,
  search repo, install, upgrade, uninstall, list, status, history, rollback,
  get values/manifest/all, template, lint, package, pull, dependency update,
  create, test, custom.

## Public functions

- `make_state(key)` — returns a blank `KubectlState` for the tool. `kubectl`
  returns the default blank state; unknown keys raise
  `ValueError("unknown CLI tool: ...")`.
- `tool_title(key)` — `kubectl command builder`, or the spec title such as
  `vault command builder` / `argo command builder`.

## Related

- `kubectl.py` — wizard engine, `ToolSpec`, command assembly, and kubectl
  actions.
- `app.py` — `open_cli_tool`, CLI Tools menu, and builder key handling.
- `tests/test_clitools.py` — specs, commands, warnings, and custom flows.

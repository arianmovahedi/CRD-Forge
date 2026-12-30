# Features

## Bundled schema browser

`registry.json` lists 381 kinds. Each entry has a key, display label, API
version, short description, and CRD file name. The CRD YAML files are packed
in `bundled.tar.gz` inside the package.

Kinds are grouped into 34 sections: CloudNativePG, HashiCorp Vault, Native
Kubernetes, Gateway API, Capsule, KEDA, cert-manager, ArgoCD, Argo Rollouts,
Kyverno, Prometheus Operator, Jaeger, Velero, Rook Ceph, Elastic (ECK), Grafana
Operator, Loki Operator, OpenTelemetry, Cilium, Traefik, Istio, Strimzi Kafka,
KubeVirt, MetalLB, External Secrets Operator, Longhorn, Kubeadm, Node
Configurations, Keycloak Operator, Sealed Secrets, Percona Operators, Redis
Operator, and ClickHouse Operator. Sections are found
by API version patterns plus a small key override table for Argo Rollouts
kinds.

The Kubeadm section holds configuration schemas in the same CRD-like YAML
format as the bundled CRDs: `InitConfiguration`, `JoinConfiguration`,
`ClusterConfiguration`, `ResetConfiguration`, `UpgradeConfiguration`,
`Cluster` (kind), `KubeProxyConfiguration`,
`KubeSchedulerConfiguration`, and `KubeControllerManagerConfiguration`.

The Node Configurations section holds the node-level builders:
`KubeletConfiguration`, `ContainerdConfiguration`, `CrioConfiguration`,
`CNIConfiguration`, `KernelModules`, `SysctlParameters`, `SystemdUnit`,
`ChronyConfiguration`, `EtcdConfiguration`, `HaproxyConfiguration`, and
`Bind9Configuration`. All of them open in the same tree editor with expanded
options and enum choices; node configuration kinds export native TOML, JSON,
INI, sysctl, module-load, YAML, `haproxy.cfg`, or BIND `named.conf` text.
Saving a BIND9 config also writes one `db.<zone>` zone file per configured
zone with its A/AAAA/CNAME/MX/TXT/NS/PTR/SRV records.

The root menu groups entries into **Manifests** (CRDs, Helm, saved manifest
library, import), **Cluster** (dashboard, resources, events, logs), **Tools**
(CLI Tools, contexts, history, image puller), and **System** (backups,
deployment diagram). Old shortcuts such as `x l i h b e d p` still work.
The CRDs area lists the 34 ecosystems; entering one lists its kinds.
Menu search matches kinds, ecosystems, tools, screens, and the Helm builder.
Press `F1` anywhere (or `?` when not typing) for the scrollable key-binding
helper. Pick a binding and press `Enter` to run it. The browser supports path search, for example `.spec.instances` or
`instance`. If no row is visible, the search falls back to walking the schema.

## Typed field editing

The schema parser converts OpenAPI v3 schema nodes into directives:

| Type | Editor |
| --- | --- |
| `string` | Text input, with pattern shown and checked. |
| `integer` | Text input with integer check. |
| `number` | Text input with number check. |
| `boolean` | Enum picker with `true` / `false`. |
| `int-or-string` (`x-kubernetes-int-or-string`) | Quantity text input. |
| `enum` | Picker over string values. |
| `map` | Key/value list editor. |
| `array` | List editor; arrays of objects expand as indexed branches. |
| `object` with properties | Expandable branch. |
| `object` without properties | Free-form YAML text. |

Each row shows a value preview. Missing required fields are marked. The right
pane shows the field description and metadata (type, default, pattern,
required/optional), wrapped to the pane width.

Metadata (`metadata.name`, `namespace`, `labels`, `annotations`) is built in
and added at the root of every schema. `metadata.name` is required and checked
against a Kubernetes name pattern.

## Live YAML output

The emitter writes YAML directly so it can:

- Keep the CRD child order.
- Place documentation comments above fields.
- Quote values only when needed.
- Keep unknown extra fields with a note comment.
- Emit multi-line strings as `|` or `|-` blocks.
- Use the configured indentation and comment wrap width.

A live render can be shown in the browser (`v`), scrolled with `Tab`, and
checked on the Generate screen. Validation warns about a missing
`metadata.name` and missing required fields in active objects.

## Multi-document editing

Press `o` to queue the current document and return to the CRDs area. Press `s`
to pick any queued document. The Generate screen writes all documents
separated by `---`. Importing a multi-document YAML file queues the earlier
documents and opens the last one.

## Import and edit

`crdforge edit FILE` uses `import.py`. It parses every YAML document, matches
`apiVersion` and `kind` against the bundled registry, removes `apiVersion`,
`kind`, and `status`, and loads the remaining fields as values. Unsupported
kinds and malformed files produce a clear error listing supported kinds.

## Cluster context and dashboard

The root menu has **Cluster contexts** (`x`), **Cluster dashboard**, and
**Import live object** (`i`). The context selector lists the kubeconfig
contexts and sets the active context used by apply, diff, the dashboard, the
log reader, import, and command runs. The dashboard shows the Kubernetes version, namespace count and names, node
readiness, pod phase counts, workload counts, problem pods, and `kubectl top`
usage with ASCII gauges and per-node detail lines when metrics are available.
Press `l` to open the log reader, pick a pod, and read its logs with a
scrollable viewer. Logs and events support `/` search, match jumping (`n`/`N`),
and a metrics strip (line/byte counts and severity, or event totals,
warnings, repeats, and top reasons).

## Apply, diff, save, and live import

On the Generate screen, `Enter` saves the manifest, `A` saves and runs
`kubectl apply --context <ctx> -f <file>`, and `D` saves and runs `kubectl
diff`. The Apply/Done screen shows the command output and the saved path, so
you can edit the file again later. The Helm screen applies the chart with
`helm upgrade --install --kube-context <ctx>` and keeps the generated chart
files. Live objects can be imported with kind, name, and optional namespace;
the import strips read-only metadata and `status`, then opens the object in
the schema tree.

## Secrets helper and Secret types

The Secret kind stays in the schema browser. The browser header shows the
current Secret type and the data keys it needs. Press `Enter` on `type` to
open a type picker (`Opaque`, `kubernetes.io/tls`, `kubernetes.io/basic-auth`,
`kubernetes.io/ssh-auth`, `kubernetes.io/dockerconfigjson`,
`kubernetes.io/dockercfg`, `kubernetes.io/service-account-token`,
`bootstrap.kubernetes.io/token`, or a custom type with `t`). Each option
shows its description and required keys.

When the type changes, crdforge adds the new required keys to `.data` and
`.stringData`, removes empty keys of the old type, and keeps non-empty values.
The `.data` and `.stringData` map editors describe the current type and its
keys; adding a key suggests the type keys (with their value help) and always
allows custom keys. Fields on other CRDs that reference a Secret (for example
Ingress `spec.tls[].secretName` or `imagePullSecrets`) show the Secret type to
create.

Press `k` on the Secret kind to open the secret helper. Enter `key=value`
lines or `key=@/path/to/file` lines. The helper base64-encodes the values into
`.data` and keeps existing keys. Press `V` to open the Secret view.

## Helper screens, safety checks, backups, and diagrams

- **Saved manifest library** — lists files in `save_dir`; `Enter` opens a file,
  `D` diffs it, `A` applies it (server dry-run first), and `d` deletes it after
  a second press.
- **Cluster resources** — `R` on the dashboard or the root menu entry lists
  pods, workloads, services, and more. Use `Enter` for logs or the object view,
  `d` delete, `R` restart, `s` scale, and `p` port-forward. `k`/`←→` cycles the
  kind and `n` cycles the namespace.
- **Events** — `e` shows recent Kubernetes events, newest first, with a
  namespace filter.
- **Port-forward helper** — from the resource list, `p` asks for `local:remote`
  and starts `kubectl port-forward` in the background.
- **Server dry-run** — with `server_dry_run = true` (default), `A` on Generate,
  the manifest library, and Helm runs a dry-run first. Press `A` on the Done
  screen to apply.
- **Offline schema check** — `V` on Generate checks the manifest against the
  bundled CRD schemas without a cluster. Errors block apply; unknown kinds and
  unknown fields are warnings.
- **Secret decode view and type keys** — choosing a Secret type adds its
  required keys to `.data` and `.stringData` (for example `.dockerconfigjson`
  for `kubernetes.io/dockerconfigjson`), removes empty old keys, and keeps
  non-empty values. Press `V` in the Secret browser to open the decode view:
  values are masked, `v` reveals, and `c` copies the decoded value.
- **Explain apply failures** — after a failed server dry-run or apply, the
  Done screen adds a **Why it failed** block. It names the likely cause and a
  next step (admission webhook, RBAC, quota, LimitRange, immutable or unknown
  field, missing CRD, missing namespace, connection, or Helm lock/ownership).
- **Wait for ready after apply** — press `w` on the Done screen after a
  successful apply. The Wait screen shows the Ready condition of each applied
  object; `r` checks once, `w` polls until ready or `wait_timeout` seconds
  (default 60) pass.
- **Local change log** — `c` on the root menu (or **Tools → Change log**)
  lists each real apply and Helm apply with time, context, resources, result,
  and output. Entries are stored in `.changelog.json` next to `config.toml`;
  `Enter` expands, `d` twice deletes one entry, and `x` twice clears the log.
  Server dry-runs are not recorded.
- **RBAC can-i check** — on the RBAC screen press `i` and enter
  `verb resource [name] [-n namespace] [--subresource=name] [--as user]
  [--as-group group]`. crdforge runs `kubectl auth can-i` and shows Allowed
  or Not allowed with the raw output.
- **Stuck finalizer manager** — `j` on the root menu (or **Cluster →
  Finalizers**) asks for a resource kind such as `volumes.longhorn.io` or
  `pvc`, lists objects with finalizers (terminating objects first), and `d`
  twice removes all finalizers from the selected object. Use it only when the
  controller is gone; it skips cleanup.
- **Saved stacks and bundles** — in the manifest library press `s` to add the
  selected manifest to a stack, or open **Tools → Stacks** (shortcut `a`).
  Stacks keep an ordered list of manifest paths in `.stacks.json` next to
  `config.toml`. Press `a` on a stack to dry-run and apply every manifest in
  order. Each real apply goes to the local change log. `s` adds a path, `x`
  twice removes the last path, and `d` twice deletes the stack.
- **Copy in other formats and redact secrets** — press `Y` in the browser or
  on Generate. Pick clean YAML, YAML with Secret `data` and `stringData`
  values masked as `******`, `kubectl apply -f -` commands, a
  `kustomization.yaml`, or an Argo CD Application. crdforge copies the text to
  the clipboard. The CLI has `crdforge redact FILE [--out FILE]`.
- **Delete impact check** — on the Cluster resources list press `I` to see
  what depends on the selected object: pods on a node, PVCs using a
  StorageClass, pods mounting a PVC, pods reading a Secret or ConfigMap,
  Ingresses routing to a Service, custom resources of a CRD, and more. The
  first `d` also shows a short impact summary before the second `d` deletes.
- **Namespace quota view** — `Q` on the root menu (or **Cluster → Quotas**)
  reads ResourceQuota objects and shows used values against hard limits with a
  percent and bar. Levels are ok, warn (80%+), full (100%+), and unknown. `n`
  filters by namespace and `r` refreshes.
- **Folder drift view** — `g` on the root menu (or **Tools → Folder drift**)
  runs `kubectl diff` for every saved manifest in `save_dir` and lists each as
  in sync, changed, missing, or error. `Enter` shows the diff. The scan is
  read-only.
- **Doctor command** — `crdforge doctor [--context NAME]` checks the Python
  version, config file and folder, `kubectl` and `helm` on PATH, the selected
  context, cluster reachability, `list pods` permission, and `save_dir`. It
  prints `[OK]`, `[WARN]`, or `[FAIL]` with a fix hint and exits 1 on a fail.

- **Auto-refresh watch mode** — press `W` on the Cluster dashboard,
  Cluster resources, Cluster events, or Namespace quotas screen. crdforge
  refreshes that screen every 2 seconds and shows `WATCH ON` in the title and
  footer. Press `W` again to stop. Watch mode turns off when you leave the
  screen.
- **Port-forward manager** — press `P` on the root menu or on the resources
  screen (or open **Tools → Port forwards**). It lists every background
  port-forward saved in `.portforwards.json` next to `config.toml`, with
  running/stopped state, PID, target, ports, command, and log path. `d` or `x`
  stops the selected process, `c` copies its command, and `C` removes stopped
  entries.
- **Open in external editor** — library `e`, browser `E` or `e`, and Generate `E`. crdforge
  saves the current manifest when needed, pauses the TUI, runs the command in
  `editor` (or `VISUAL`/`EDITOR`), then reloads the YAML when the editor exits.
- **Services** — press `S` (or open **System → Services**) to see ready tools
  for Git hosting, object storage, secret managers, and container registries.
  `g` writes a GitOps bundle (saved manifests, `kustomization.yaml`, and an
  Argo CD `application.yaml`) using `argocd_repo_url`, `argocd_project`, and
  `argocd_path`. `u` uploads a file with `aws`/`mc`/`rclone`/`gsutil`/`azcopy`.
  `i` imports a Secret from Vault, AWS Secrets Manager, Azure Key Vault, or
  1Password and saves a Secret manifest. `c` checks an image with
  `skopeo`/`crane`/`docker`. The same actions exist as `crdforge services ...`.
- **New CRDs** — Keycloak Operator (`Keycloak`, `KeycloakRealmImport`), Sealed
  Secrets (`SealedSecret`), Percona Operators (`PerconaXtraDBCluster`,
  `PerconaServerMongoDB`, `PerconaPGCluster`), Redis Operator
  (`RedisFailover`), and ClickHouse Operator (`ClickHouseInstallation`).
- **New CLI builders** — `kind`, `jq`, `yq`, and `kubeadm` join the CLI Tools
  list. The count is now 15 builders.
- **New config keys** — `default_namespace`, `editor`, `auto_wait_ready`,
  `drift_dir`, `command_timeout`, `notify_webhook`, `backup_keep`,
  `redact_on_export`, `kubeconfig`, `argocd_repo_url`, `argocd_project`, and
  `argocd_path`. See [configuration.md](configuration.md).

- **Role picker** — when crdforge starts, choose **All**, **Cluster Admin**,
  **SRE**, **DevOps**, or **Developer**. Each role limits visible screens,
  CRD sections, CLI tools, and search results. Press `R` to change role. Set
  a preset with `role` in config, `crdforge role ROLE`, or `--role ROLE`.
- **Opstree Redis and full ClickHouse operator CRDs** — added `Redis`,
  `RedisCluster`, `RedisReplication`, and `RedisSentinel` from the Opstree
  Redis operator. Expanded the ClickHouse Operator section with the full
  Altinity CRDs (`ClickHouseInstallation`, `ClickHouseInstallationTemplate`,
  `ClickHouseOperatorConfiguration`, `ClickHouseKeeperInstallation`,
  `ClickHouseBackup`, `ClickHouseBackupSchedule`, `ClickHouseRestore`) and the
  ClickHouse operator CRDs (`ClickHouseCluster`, `KeeperCluster`). The
  registry now has 381 kinds in 34 sections.
- **Object storage and Git for charts and manifests** — in the Helm chart
  builder, `U` uploads the chart folder and `T` uploads it as tar.gz. On
  manifests, `T` uploads and `G` commits/pushes with Git. Services screen adds
  `o`/`t`/`v` for folders and Git. Configure `storage_*` and `git_*` keys.
- **Web login, SQLite users, and per-user config** — `/login`, `/config`, and
  `/admin` pages. Users, roles, addresses, private homes, sessions, and each
  user's TOML config persist in SQLite. Passwords use SHA-512. Every user gets
  a private `0700` home under `users_home` on the PVC. Manage users from the
  shell with `crdforge user add|list|show|delete|passwd|set-role|set-address|config|home`.
- **Deployment Helm chart** — `charts/crdforge` includes Deployment, Service,
  PVC, ConfigMap, Secret, Ingress, Gateway API Gateway/HTTPRoutes, probes,
  security contexts, and detailed `values.yaml` for container deployment.
- **Backups** — `b` opens the Backups screen. It archives saved manifests,
  node config files, the Helm chart, diagrams, and the current open manifest.
  Restore with `x` into a new timestamped folder.
- **Command history** — CLI builder copy/run actions and port-forward commands
  are saved to `history.json`. `h` lists them; `Enter` copies and `R` runs.
- **Deployment diagram** — `M` in the browser, Generate, or Helm, or `d` on the
  root menu, shows boxes for namespaces, services, workloads, pods, and their
  links. Press `m` to toggle the Mermaid text and `p` to save a PNG and `.mmd`
  file to `diagram_dir`. The Mermaid output uses colored classes, rounded
  node shapes, nested Network/Workloads/Config sections, styled links, and
  animated dashed arrows.
- **Annotations and labels** — metadata annotation and label maps suggest
  known keys and values (Argo CD sync-wave and hooks, Helm hooks, cert-manager,
  external-secrets, KEDA, Longhorn, Strimzi, Kyverno, Kubernetes labels such
  as `app.kubernetes.io/*` and `pod-security.kubernetes.io/*`). Use `↑`/`↓`
  and `Tab` while adding an item. Node configuration files also carry a
  `# crdforge-meta:` comment (or `_crdforge` key for JSON) so `crdforge edit`
  can reopen them.
- **Apply plan preview** — `P` on Generate compares each document with the
  live object and lists added, changed, and removed fields before apply.
- **Manifest versions** — overwriting a saved manifest stores the old copy in
  `versions/` next to `config.toml`. Press `v` in the library to view or
  restore a version. Press `C` in the library for a cluster diff and choose
  `a` to apply the saved manifest or `i` to import the live object into it.
- **Multi-select resources** — in Cluster resources, `Space` marks rows, `X`
  twice deletes marked rows, `T` restarts marked workloads, and `L` labels
  them with `key=value`.
- **NetworkPolicy builder** — `y` opens a small rule form (pod selector,
  policy types, ingress/egress peers) with a live YAML preview; `c` copies
  and `w` saves.
- **Plugins and profiles** — `u` lists local plugin actions from `plugin_dir`
  (YAML/JSON actions or trusted Python files with `actions()`). `m` saves and
  loads config profiles from `profile_dir`.
- **Cluster report** — `e`/`H` in Security or `crdforge report` writes a
  Markdown or HTML report to `report_dir`.
- **Backup restore test** — `t` in Backups restores into a temporary folder,
  verifies the archive, and removes the folder.
- **Cluster security check** — `k` or Cluster → Security scans live pods,
  Services, nodes, certificate expiry, and RBAC. Press `m` to scan the current
  manifest instead. `S` in the browser or Generate opens the manifest scan.
- **Node health and drain** — `n` shows node conditions, pressure, usage, and
  certificate days left. `c` cordons or uncordons. `D` twice drains a node.
- **Ingress, certificates, storage, RBAC** — `t` lists Ingress hosts, TLS
  secrets, cert-manager Certificates, and expiry warnings. `v` lists PVCs,
  StorageClasses, and Longhorn volumes. `r` shows RBAC bindings and subjects
  and flags `cluster-admin` and wildcard roles.
- **Helm annotation suggestions** — in `values.yaml` and raw templates, an
  `annotations:` or `labels:` block suggests keys and values. Press
  `Ctrl+Space` in a Helm editor to trigger suggestions manually. Custom keys
  and values still work. In the CRD browser, select `metadata.labels`, press
  `Enter`, then `a` to add another label with the key and value inputs.
- **Line numbers and block end placement** — press `F2` in a TUI editor modal
  to toggle line numbers (also `line_numbers` in `config.toml` and the **Lines**
  button in the web editor). When a Helm block opener completes, a prompt lets
  you choose the `{{ end }}` line by number or with `↑`/`↓`; the text below
  moves down.
- **Helm values diff and rollback** — press `V` in the Helm screen to see the
  local `values.yaml` diff against live release values and the revision
  history. Pick a revision and press `B` twice to roll back. Press `L` to
  render the chart with `helm template` and show the rendered manifest list
  (`crdforge helm render` does the same on the command line).
- **YAML lint** — `crdforge lint FILE...` checks schema, tabs, trailing
  spaces, long lines, and deprecated APIs. Use `--strict` to fail on warnings.
- **Image puller** — `p` on the root menu (or Tools → Image puller) pulls
  images from `image_mirrors` and re-tags them as their original references.
  Press `a` to add an image, `d` twice to delete, `m` to edit mirrors, `c` to
  copy the full script, `y` to copy commands for the selected image, and `p`/`P`
  to run the selected image or all images on the current node.

## Undo, redo, copy, and paste

In the browser, `u` undoes and `U` redoes value changes with up to 100 steps.
`y` copies the selected array or array item subtree, and `p` pastes it into an
array or after the selected item. Nested objects are deep-copied.

## Node configuration exports

The **Node Configurations** section has Kubelet, containerd, CRI-O, CNI,
kernel modules, sysctl, systemd, chrony, etcd, HAProxy, and BIND9 builders.
When you press `g`, each builder exports its native format: containerd and
CRI-O TOML, CNI JSON, a sysctl drop-in, a modules-load file, a systemd unit,
`chrony.conf`, hyphenated etcd YAML, `haproxy.cfg`, or BIND `named.conf` plus
`db.<zone>` files. The Generate screen saves that native text with the
matching extension; it does not run `kubectl apply` for node configs.

## CLI command builders

The **CLI Tools** area of the root menu contains command builders for
`kubectl`, `cilium`, `vault`, `cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, and `helm`. All of them share the same
wizard engine: pick an action, set flags, add extra arguments, review the
command, then copy or run it. Each tool's `custom` action accepts a free-form
command tail. The **etcdctl** builder covers endpoint health, members, keys,
leases, snapshots, compaction, and defrag. The **helm** builder covers repos,
install, upgrade, rollback, status, template, lint, package, pull, and tests.

- **kubectl** — `get`, `describe`, `logs`, `exec`, `apply`, `delete`, `edit`,
  `top`, `port-forward`, `scale`, `rollout status`, `rollout restart`,
  `rollout history`, `patch`, and `custom`. Flags cover namespace, all
  namespaces, output formats, selectors, watch, sort-by, container, follow,
  tail, since, previous, exec TTY, file, dry-run, delete-all, grace period,
  containers, ports, replicas, timeout, revision, patch body, and patch type.
- **cilium** — status, version, config view, endpoints, services, policy get
  and trace, identities, IPs, nodes, BGP peers/routes, encryption status,
  ClusterMesh, Hubble status/observe/enable/disable, monitor, debuginfo, and
  custom.
- **vault** — status, login, KV get/put/patch/delete/list/metadata/rollback
  and versioning, secrets engines, auth methods, policies, tokens, operator
  init/unseal/seal/step-down, server, generic read/write/delete/list, and
  custom.
- **cnpg** — CloudNativePG `kubectl cnpg` plugin commands: status, install,
  uninstall, backup, restore, restart, reload, hibernate/unhibernate, promote,
  destroy, logs, psql, pgbench, report, maintenance set/unset, certificate,
  and custom.
- **argo** — Argo CD (`argocd`) version/login/logout/context, app
  list/get/diff/sync/wait/delete/rollback/history/logs/terminate-op/create,
  clusters, repositories, projects, plus Argo Rollouts
  (`kubectl argo rollouts`) list/get/status/promote/abort/retry/undo/restart/set
  image/dashboard/version and custom tails for both CLIs.

A state machine assembles commands without running the binary unless you ask.

Notable behavior:

- `-A` removes `-n` from the command.
- Output format offers a JSONPath helper with templates and a cheatsheet.
- Quoting is applied only when needed, using shell-safe rules.
- Warnings flag missing names, empty apply file, etc.
- The review screen copies the command to the clipboard or runs it in a shell.
  Clipboard tools tried include platform-specific command-line tools; if none
  exists, copy reports an error and you can select the command text instead.
- The editor's manifest path prefills the `apply -f` value.
- The current `kubectl` context is shown when `kubectl` is available.

## Helm chart builder

The Helm screen manages a chart directory (default `helm-chart`, from config).
It creates `Chart.yaml`, `values.yaml`, and `templates/` through
`helm.init_chart` when first opened. Press `a` to open the CRD browser in Helm
mode; press `o` in the browser to add the current document as a chart template
and return to the chart (`Esc`/`b` also stages it and returns).

Opening an existing chart (`crdforge edit chart DIR`, `edit helm DIR`, or
`helm edit DIR`) loads every file under `templates/` recursively. Files with
any extension count (`statefulset.yaml`, `statefulset.tpl`, `manifest.txt`, or
no extension), except `NOTES.txt` and partials starting with `_`. Each file is
read as YAML, then rendered with the built-in Helm renderer, then run through
the placeholder fallback, and finally kept as a generic resource from its
`kind`/`apiVersion` lines. Unknown kinds such as `StatefulSet` and files with
multiple documents are kept. No template is silently skipped; any remaining
skip is listed in the load message. The web Helm builder uses the same reader
and save path.

Files you can edit:

- `values.yaml` — default values. `.Values.*` suggestions in templates come
  from this file.
- `Chart.yaml` — chart metadata.
- `Release` — release values such as name, namespace, revision, and chart
  metadata. Defaults include `IsInstall` and `IsUpgrade`.
- `.tpl` files — helper templates with `define` and `include`.
- Per-document template — the generated manifest for a queued CRD. Press `t`
  in the browser to edit the raw template. The saved raw text overrides the
  generated YAML for preview and chart output.

The built-in template renderer supports:

- `{{ .Values.x }}`, `{{ .Release.Name }}`, `{{ .Chart.Name }}`, and nested
  paths.
- Variables: `$x := ...`, `$x = ...`, and `{{ $ }}`.
- Control flow: `if`, `else`, `else if`, `with`, `range`, `end`, and
  `define`/`include`/`template`.
- Pipelines and parentheses.
- Functions: `quote`, `upper`, `lower`, `trim`, `default`, `required`,
  `toYaml`, `indent`, `nindent`, `printf`, `len`, `not`, `eq`, `ne`, `and`,
  `or`, `tpl`.
- Comments `{{/* ... */}}` and whitespace trim markers `{{-` / `-}}`.

Autocomplete in template modals suggests variables in scope, context keys,
`.Values` keys, `.Release.*`, `.Chart.*`, Helm functions, and `if`/`with`/`range`
suggestions. Inside an open block, `end` and `else` are offered early. The
context stack changes inside `with`, `range`, and `$var := ...` blocks,
including trim markers such as `{{- with ... -}}`. In the CRD field inputs,
autocomplete starts from the `with`/`range`/`$var` block that encloses the field
in the raw template, then adds `.Values` and the other root suggestions.

Auto-close adds `{{ end }}` when you complete a block opener. In a multi-line
editor the end is placed on the next line and an end-line prompt opens. Type a
line number or use `↑`/`↓` to move the end; it pushes the rest of the text down
as it moves. Press `Enter` to place it there, or `Esc` to keep the current
line. Deleting an opener removes the matching auto-added end. `F2` toggles line
numbers in the TUI editors; set the starting value with `line_numbers` in
`config.toml`.

When CRD values change after you edit a raw template with `t`, new fields and
values for any path are detected in the template and merged into the same
block. This covers labels, annotations, `data`, spec maps, and list items, not
only labels. A key added from `metadata.labels` (select the row, `a`, enter
the key and value), or any other field, stays inside its template block instead
of moving after a block `{{ end }}`. A changed value updates the existing line;
a raw value written with `{{ }}` is kept.

The Helm preview pane renders the selected file or template with the current
values. Pressing `g` asks for a chart directory. A relative name is joined
with `helm_dir`; a full path is used as-is. The target is scaffolded like
`helm init` (`.helmignore`, `charts/`, `templates/NOTES.txt`,
`templates/_helpers.tpl`, `templates/tests/test-connection.yaml`, `Chart.yaml`,
`values.yaml`). Then the tool writes `templates/<kind>-<index>.yaml` for each
queued document and all `.tpl` files.

## Documentation

`crdforge doc` reads the page data in `docdata.py` and `docpages.py` and shows
a two-pane terminal browser. The left pane lists categories and pages; the
right pane renders Markdown, code blocks, tables, and an example session.
Keys: `↑`/`↓` pick, `Enter`/`Tab` focus text, `PgUp`/`PgDn` scroll, `/` search,
`w` open the web version, `q` quit. With non-terminal output it prints the
selected page as plain text.

## Interactive docs website

`crdforge doc --web` starts a FastAPI server on `127.0.0.1:<web_port>` (default
`8999`) and opens it in the browser. The page has:

- A TUI-style dark layout with a category/page sidebar and page search.
- An animated terminal demo for every page (play, pause, step, replay, speed).
- Interactive examples that use the real package through JSON endpoints:
  - **Mini TUI** — real bundled schema tree, field help, live YAML render via
    the emitter, value editors, `x` clear, `d` delete, `c` comments, `v` view,
    `g` generate, and a write confirmation.
  - **Config editor** — edit every config key and see the TOML, save path, and
    real emitted YAML change live.
  - **kubectl builder** — pick actions and flags and get the quoted command.
  - **Helm playground** — edit a template and `values.yaml` and see the result
    from the built-in template renderer.
  - **Kind search** — live search over `registry.json`.

API endpoints: `GET /api/pages`, `GET /api/config`, `GET /api/kinds`,
`GET /api/schema/{key}`, `POST /api/emit`, `POST /api/render-template`, and
`POST /api/path`. Bind to another address with `--host`; containers use
`--host 0.0.0.0`.

When users exist or `auth_required` is true, `/` and the other pages redirect
to `/login`. This is the main crdforge login page. The admin panel has a
separate login at port `8090`. After login, `/config` edits the logged-in
user's own TOML config and `/editor` edits that user's files. In Docker, the
main web page is port `8999`; port `7681` is the terminal (ttyd), not the web
editor.

## Docker

`Dockerfile` builds an image with `ttyd` and the package. The entrypoint starts
the docs server (`crdforge doc --web --host 0.0.0.0 --port 8999`) in the
background and `ttyd -W -p 7681 crdforge` in the foreground. Publish both
ports to use the TUI in a browser terminal and the docs website. The image does
not bundle `kubectl`, `cilium`, `vault`, `argocd`, or the cnpg plugin; the
command builders still work and copy commands, and you can copy commands out
or install a CLI in a derived image to run them in the container. See
[docker.md](docker.md).

## Configuration

`config.py` reads `~/.config/crdforge/config.toml`. See
[configuration.md](configuration.md) for keys and defaults. Values are applied
at startup to the emitter, editors, save path, Helm directory, comments, and
refresh directory. `web_port` sets the port for `crdforge doc --web`.

## Schema refresh

`crdforge refresh` downloads the CRD files listed in `refresh.py`, splits the
Rook, Traefik, and Istio bundles into one file per CRD, and expands native
Kubernetes OpenAPI definitions from the Kubernetes swagger spec into small
CRDs. It writes files into an output directory (default `src/bundled` from
config). KubeVirt/CDI schemas are generated separately and Kubeadm schemas are
authored manually, so `refresh` does not download them. It does not rebuild
`bundled.tar.gz` or `registry.json`; that is a separate packaging step.

## Team workspaces and groups

Teams live in groups stored in the database. Each group has a workspace folder
under `workspaces_home`, a member list, optional allowed CRD sections, and
optional CLI tools. `crdforge group add NAME --sections ... --tools ...`
creates a workspace. `crdforge group add-user GROUP USER` adds members.
Group sections add access on top of the user role. The admin panel shows
groups, members, templates, approvals, and file counts.

How groups and workspaces work together:

- Each user has a private home folder under `users_home/<username>`. This is
  the default manifest folder for that user in `/editor` and the web API.
- A group has a shared workspace folder. Members use the **group** scope in
  `/editor` to read and save files in that folder. The editor lists the groups
  of the logged-in user in its scope list. The API blocks access when the user
  is not a member, unless the user is an admin.
- Group members also share group templates, group approval requests, group
  quotas, and namespace requests. The group dashboard shows quota use, pending
  approvals, and drift for each group workspace.
- Group sections and tools add access to the user role. They do not remove
  role access. Team group quotas count files and resources in the group
  workspace.
- Create groups in the main web `/admin` page or the admin panel at port
  `8090` (or with `crdforge group add`). Add users to a group from the same
  page, the admin panel, or `crdforge group add-user`.

## Template library

Save reusable manifest templates in the database, optionally for one group.
`crdforge template save NAME --file FILE --group GROUP` stores a template.
`crdforge template render NAME --var KEY=VALUE` renders `{{ key }}`,
`{{ .Values.key }}`, and `${key}` variables. `list`, `show`, and `delete`
manage templates. The web API exposes `/api/templates`.

## Policy checks

`crdforge policy FILE... --policy policy.json` checks labels, namespaces,
allowed image registries, latest tags, resource limits, non-root security,
and privileged containers. Set `policy_file` or the `policy_*` config keys.
Use `--json` for machine output and `--strict` to fail on any finding.

## Approval workflow

`crdforge approval submit FILE --message TEXT --group GROUP` creates a
pending change request. `list`, `show`, `approve`, `reject`, `cancel`, and
`note` manage requests. Set `require_approval = true` to block TUI apply
until a matching request is approved. The web API is `/api/approvals`.

## Audit log

User, group, template, approval, note, role preset, and apply actions are
written to the `audit_log` table. Read them with `crdforge audit list`,
with filters `--actor`, `--action`, `--limit`, and `--json`.

## Manifest comments and notes

`crdforge note add FILE TEXT --author NAME` attaches a comment to a saved
manifest path. `note list`, `note update`, and `note delete` manage notes.
Notes are stored in the database and exposed at `/api/notes`.

## Helm chart registry

`crdforge helm push CHART_DIR --registry oci://registry.example.com/charts`
packages and pushes a chart. `crdforge helm pull REF --out DIR --untar`
pulls a chart. Set `helm_registry`, `helm_registry_username`, and
`helm_registry_password` in config or chart secrets.

## Multi-cluster dashboard

`crdforge clusters` prints a summary for all kubeconfig contexts: status,
version, node readiness, namespaces, pods, restarts, and CPU/memory use.
Use `--context` to select contexts and `--json` for machine output.

## Jira and Confluence export

`crdforge services jira FILE --project KEY` creates a Jira issue.
`crdforge services confluence FILE --space KEY --title TITLE` creates a
Confluence page. Configure `jira_url`, `jira_email`, `jira_token`,
`jira_project`, `confluence_url`, `confluence_email`, `confluence_token`,
`confluence_space`, and `confluence_parent_id`.

## Team role presets

`crdforge preset save NAME --label LABEL --sections ... --tools ...`
creates a custom role. `preset list`, `preset show`, and `preset delete`
manage presets. Custom roles work with `crdforge user add --role NAME`,
`user set-role`, and the role access checks.

## Database options: SQLite and PostgreSQL

SQLite is the default for local use and single-container tests. Set
`database_url` or `CRDFORGE_DATABASE_URL` to a PostgreSQL URL for a shared
database. `docker-compose.yml` includes a PostgreSQL service. The Helm chart
has `database.type = postgres` with an included PostgreSQL Deployment, or an
external `database.url` for a managed database. All tables use SQLAlchemy
ORM models in `models.py`. Modules use ORM sessions from `db.py`; the codebase
has no raw SQL queries.

## Web manifest editor, OpenAPI, and Python client

Open `/editor` in the web app to list, validate, edit, and save YAML manifests
in your home folder or a team group workspace. Save can also submit the
manifest for approval. The editor mirrors the TUI inside a cleaner VS Code-like
layout:

- The top toolbar changes with the section, and the hamburger menu shows the
  role-based sections, CRD ecosystems, actions, and tools allowed for the
  logged-in role.
- **CRD Browser** lists kinds by ecosystem, shows the schema tree, edits
  fields, and produces live YAML that can be sent to a manifest or a chart
  template.
- **Helm Builder** opens existing charts from the workspace, edits
  `Chart.yaml`, `values.yaml`, templates, and `.tpl` helpers, adds templates
  from a CRD kind, sets the release name/namespace, and shows a live render
  preview.
- The YAML/template editor offers VS Code-style autocomplete panels under the
  cursor and a shadow (ghost) outline of CRD fields. The shadow follows the
  current YAML path, shows defaults/enum samples, suggests `- ` for arrays and
  then the item fields, and moves down as fields are added.
- Annotations and labels autocomplete keys and values from the known catalog;
  Helm templates autocomplete `.Values` paths, `.Release`/`.Chart`, variables,
  context keys, and functions. Completing a Helm block opener adds `{{ end }}`
  automatically.
- The help panel shows the field path, type, required flag, description,
  allowed values, default, pattern, and child fields for the current shadow.
  Toggle it with **Help**; toggle the popup with **Auto**.
- The hamburger menu now includes every TUI section by role: **Library**
  (manifest list, versions, restore, delete, cluster diff) and **Import** (live
  object to manifest editor) in Manifests; **Cluster**, **Resources**, **Events**,
  **Logs**, **Security**, **Nodes**, **Ingress**, **Storage**, **RBAC**,
  **Network Policy**, **Finalizers**, and **Quota** in Cluster; **CLI Tools**
  (command builder for kubectl and the platform tools, copy and run),
  **Contexts**, **Port Forwards**, **History**, **Changelog**, **Image Puller**,
  **Stacks**, and **Drift** in Tools; and **Backups**, **Diagram**, **Plugins**,
  **Profiles**, and **Services** in System. The active editor context is kept in
  the browser and sent with cluster actions.

`POST /api/helm/autocomplete`, `GET /api/annotations`, `GET /api/nav`, and
`GET /api/schema/resolve` back the editor; see [modules/web.md](modules/web.md). `/openapi` shows an offline page with every web API
endpoint; the admin panel has its own `/openapi` page. The Python client is
`crdforge_py.client.CrdforgeClient(base_url, token=api_token)`. It covers
notes, templates, approvals, versions, manifests, namespaces, permissions,
quotas, dashboard, and admin endpoints.

## Namespace requests and quotas

`crdforge namespace request GROUP NAMESPACE` creates a namespace request.
`crdforge namespace approve ID` approves it, and `crdforge namespace
provision ID` writes a `Namespace` and a linked Kubernetes `ResourceQuota`
manifest into the team workspace. Add `--apply` to run `kubectl apply`.
The `ResourceQuota` uses the team quota values (CPU, memory, storage) and has
the label `crdforge.io/team: <group>`. `crdforge quota manifest GROUP
NAMESPACE` prints the same ResourceQuota YAML, and `crdforge quota cluster
GROUP` reads live ResourceQuota rows with that team label.

## Team dashboard

`crdforge dashboard` and the web `/dashboard` page show quota use, pending
approvals, and drift per team. Use `--scan` (or the dashboard scan button) to
run a fresh drift scan for every team workspace. The admin panel also has a
team dashboard section and `/api/dashboard`.

## Database migrations and backups

Alembic migrations live in `crdforge_py/migrations/`. Use `crdforge db
upgrade` to create or upgrade tables and `crdforge db current` to show the
current revision. `crdforge db backup` creates a SQLite `.db` copy or a
PostgreSQL `.dump` with `pg_dump`. `crdforge db restore-test FILE` restores a
SQLite backup into a temp folder and checks it with ORM queries.
`crdforge db restore FILE` restores the database and keeps a safety copy
first. Scheduled backups use `backup_schedule_hours` (0 = off),
`backup_include_db`, and `backup_include_files`. The web server and admin
panel start the scheduler thread. `crdforge backup run` runs a backup now and
`crdforge backup status` shows the schedule and last result.

## MFA for local accounts

Local users can add TOTP MFA (`crdforge user mfa-setup NAME`, then
`crdforge user mfa-confirm NAME CODE`). Login asks for a TOTP code or one
recovery code when MFA is enabled. `crdforge user mfa-disable` or reset
removes MFA. The panel can reset MFA for a user. The web API also has
`/api/me/mfa/setup`, `/api/me/mfa/confirm`, and `/api/me/mfa/disable`.

## Permissions per cluster and namespace

`crdforge permission set --user alice --cluster prod --namespace app --access
write` adds a cluster and namespace rule. `--group` adds a rule for a group.
Access levels are `read`, `write`, `apply`, `approve`, and `admin`. When a
user has no rules, the role decides access. When rules exist, one rule must
match the cluster, namespace, and access level. Manifest saves and namespace
requests check these rules.

## SSO group rules

`sso_group_map` in config accepts `claim=group` pairs, separated by commas.
The admin panel and `crdforge sso group-map add CLAIM GROUP` manage stored
rules. A claim can end with `*`, for example `team-*` mapped to `team_*`.
Set `sso_group_auto_create = true` or use `--auto-create` on a rule to create
missing local groups on SSO login.

## Monitoring admin panel

A separate admin panel runs in the same container on port `8090`. It has its
own Service, Ingress hostname, and Gateway API HTTPRoute. It shows users and
item counts, groups, templates, approvals, notes, and the audit log. Access
uses a root token printed on container or pod startup. Show it again with
`crdforge admin token`. Rotate it with `crdforge admin token --rotate`.
Admins can create and delete users, set passwords, and assign roles and
groups from the panel. The single-container test path uses SQLite and binds
the admin panel with `./docker-run.sh` or a plain `docker run` command.

## OIDC and SAML single sign-on

Users can sign in with the company identity provider on `/login`. Set
`oidc_enabled = true` with `oidc_issuer`, `oidc_client_id`,
`oidc_client_secret`, and `sso_public_url` for OIDC. The callback URL is
`/auth/oidc/callback` and `crdforge sso` prints it. For SAML, set
`saml_enabled = true` with `saml_sso_url`, `saml_sp_entity_id`, and
`saml_cert_file`; the response posts to `/auth/saml/acs`. SSO login finds or
creates a local user, maps SSO groups to existing local groups, and logs
`sso.<provider>.login` in the audit log. Use `sso_allowed_domains`,
`sso_default_role`, and `oidc_auto_create` or `saml_auto_create` to control
access. OIDC signature checks use `cryptography`. SAML signature checks use
the optional `signxml` package.

## Separation of duties

The separation of duties rule blocks a requester from approving or rejecting
their own change. The check runs in the CLI, the web API, and the admin panel. Set
`separation_of_duties = false` to turn it off.

## Applied manifest versions

The TUI records applied versions with manifest text after every successful
apply, including the actor, path, and target context. `crdforge version list`
shows applied versions.
`crdforge version diff OLD NEW` shows who changed what as a unified diff.
`crdforge version show ID` prints the saved manifest. The admin panel has
`/api/versions` and `/api/versions/diff`.

## API tokens for CI jobs

`crdforge token create NAME --user USER --scopes read,apply --expires-days 90`
creates a long-lived API token and prints it once. Tokens use the scopes
`read`, `write`, `apply`, `approve`, and `admin`, and always have an expiry
date. Send a token as `Authorization: Bearer crdforge-api-...` or
`X-API-Key`. Tokens are stored as SHA-512 hashes. `token list`, `token show`,
and `token revoke` manage tokens. The admin panel can create and revoke tokens.

## Metrics and health endpoint

The web app and the admin panel both serve `/healthz` for a database check and
`/metrics` in Prometheus text format. Metrics include user, group, template,
approval, audit, token, version, and quota counts plus request counts.

## Team quotas

`crdforge quota set GROUP --cpu 8 --memory 32Gi --storage 1Ti --namespaces 10`
sets a team quota. `crdforge quota check GROUP` reads YAML manifests in the
group workspace and compares CPU, memory, storage, and namespace count with
the quota. It uses the same quantity parser as the Namespace quota view.
`quota list`, `quota show`, and `quota remove` manage quotas. The admin panel
has `/api/quotas` endpoints.

## Global search

`crdforge search QUERY` finds text in templates, manifests, notes, and audit
entries. Use `--type` to pick types, `--group` to limit team data, and `--json`
for machine output. The web app and admin panel expose `/api/search`.

## Admin Bulk actions and CLI parity

Bulk actions in the admin panel: disable or enable users, add or remove
groups, replace group membership, move users between groups, and reassign
user workspaces. Each action has a CLI command: `crdforge user disable`,
`user enable`, `group move-users`, `group set-workspace`, and
`user set-workspace`. Group create, update, delete, member changes, approval
approve and reject, API tokens, quotas, and version diffs are available in
both the CLI and the admin panel APIs.


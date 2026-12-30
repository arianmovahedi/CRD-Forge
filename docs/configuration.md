# Configuration

`crdforge` reads a TOML file per user:

```text
~/.config/crdforge/config.toml
```

Every user on a machine has their own file. The folder is created by
`crdforge config edit` if it does not exist. You can point the tool at another
file for testing with the `CRDFORGE_CONFIG` environment variable.

## Commands

```sh
crdforge config        # print the config path and effective TOML
crdforge config edit   # create and open the file in an editor, then validate
```

`crdforge config` prints defaults for keys that are missing from the file. It
does not create the file. `crdforge config edit` creates the file with comments
and defaults, opens it, then loads it again and reports TOML errors.

## Keys

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `indent` | integer, 1–16 | `2` | Spaces per indentation level. Used by the YAML emitter, multi-line editor Tab, and auto-indent. |
| `save_dir` | string | `"."` | Directory used for generated manifest paths. `"."` means write the file name in the current directory. |
| `helm_dir` | string | `"helm-chart"` | Folder and name used for the Helm chart. |
| `comments` | boolean | `true` | Include CRD documentation comments in generated YAML. |
| `line_numbers` | boolean | `true` | Show line numbers in the TUI editors and the web editor. Toggle them in a TUI modal with `F2` or in the web toolbar with **Lines**. |
| `wrap` | integer, 20–500 | `78` | Width for wrapping description and comment text. |
| `refresh_dir` | string | `"src/bundled"` | Default output folder for `crdforge refresh` when `--out` is not given. |
| `web_port` | integer, 1024–65535 | `8999` | Port for the local docs website (`crdforge doc --web`). |
| `kube_context` | string | `""` | Default kubeconfig context for the context selector, dashboard, logs, import, apply, diff, and command runners. `""` follows the current kubeconfig context. |
| `helm_namespace` | string | `"default"` | Namespace used by Helm apply when the release has none. |
| `log_tail` | integer, 10–5000 | `200` | Number of log lines fetched per pod by the log reader. |
| `server_dry_run` | boolean | `true` | Run a server-side dry-run before `kubectl apply` and Helm apply. Press `A` a second time to apply. |
| `backup_dir` | string | `"backups"` | Folder for backup archives (`.tar.gz`) of manifests, Helm charts, node configs, and diagrams. |
| `diagram_dir` | string | `"diagrams"` | Folder for saved deployment diagrams (`.png` and `.mmd`). |
| `history_size` | integer, 10–5000 | `200` | Maximum number of CLI commands kept in the command history. |
| `image_mirrors` | list | `["registry.aliyuncs.com/google_containers"]` | Mirror registries/repositories tried in order by the image puller. Full-path and flat-name candidates are tried for nested paths. Supports `{path}`, `{name}`, `{registry}`, `{tag}` placeholders. |
| `image_pull_images` | list | kubeadm v1.32.13 images plus `registry.k8s.io/metrics-server/metrics-server:v0.7.2` | Images the image puller pulls from mirrors and re-tags with their original names. |
| `image_namespace` | string | `"k8s.io"` | containerd namespace for image pulls and tags (`ctr -n`). |
| `image_source_registry` | string | `"registry.k8s.io"` | Registry added to short image names that have no registry part. |
| `image_registry_credentials` | list | `[]` | Mirror logins as `registry=user:password`; passed to `ctr images pull --user`. Stored in `config.toml`. |
| `image_pull_nodes` | list | `[]` | Node names or `user@host` entries for per-node pulls over SSH. |
| `image_pin_digest` | boolean | `false` | Also tag a pulled image by its digest when `ctr images ls` reports one. |
| `plugin_dir` | string | `"plugins"` | Local folder for plugin action files (YAML, JSON, trusted Python). |
| `profile_dir` | string | `"profiles"` | Local folder for shareable config profiles. |
| `report_dir` | string | `"reports"` | Folder for exported Markdown/HTML cluster reports. |
| `changelog_size` | integer, 10–5000 | `200` | Maximum number of entries kept in the local apply change log (`.changelog.json` next to `config.toml`). |
| `wait_timeout` | integer, 1–3600 | `60` | Seconds to poll for applied resources to become Ready on the Wait screen (`w` on the Done screen). |
| `default_namespace` | string | `""` | Namespace filled into `metadata.namespace` when you open a new namespaced kind (`""` means no default). |
| `editor` | string | `""` | Command for the external editor (`""` uses `VISUAL`, then `EDITOR`). |
| `auto_wait_ready` | boolean | `false` | Open the Wait for ready screen automatically after a successful apply. |
| `drift_dir` | string | `""` | Folder for the drift view (`""` uses `save_dir`). |
| `command_timeout` | integer, 1–3600 | `30` | Default timeout in seconds for kubectl and helm calls that do not set their own timeout. |
| `notify_webhook` | string | `""` | Webhook URL for failure notices (Slack, Teams, Discord, or generic JSON). |
| `backup_keep` | integer, 1–1000 | `20` | Number of backup archives to keep in `backup_dir`. Older `crdforge-backup-*` files are removed. |
| `backup_schedule_hours` | integer, 0–8760 | `0` | Hours between scheduled database and file backups. `0` disables the schedule. |
| `backup_include_db` | bool | `true` | Include a database backup in scheduled backups. |
| `backup_include_files` | bool | `true` | Include manifest and chart archives in scheduled backups. |
| `redact_on_export` | boolean | `true` | Mask Secret values in exported GitOps bundles and reports. |
| `kubeconfig` | string | `""` | Path to a kubeconfig file (`""` uses the standard `KUBECONFIG` behavior). |
| `argocd_repo_url` | string | `""` | Default Git repository URL for Argo CD export and copy format. |
| `argocd_project` | string | `"default"` | Default Argo CD project for exported Applications. |
| `argocd_path` | string | `"."` | Default path inside the Git repository for Argo CD export. |
| `role` | string | `""` | Preset role: all, cluster_admin, sre, devops, or developer ('' = ask at startup). |
| `users_db` | string | `""` | SQLite user database path ('' = users.db next to config.toml). |
| `users_home` | string | `""` | Base folder for private per-user homes ('' = users folder next to config.toml). |
| `auth_required` | bool | `false` | Require web login for the editor and config pages. |
| `storage_endpoint` | string | `""` | S3-compatible object storage endpoint URL. |
| `storage_region` | string | `""` | Object storage region (for example us-east-1). |
| `storage_bucket` | string | `""` | Default object storage bucket or container. |
| `storage_prefix` | string | `""` | Default key prefix/folder inside the bucket. |
| `storage_access_key` | string | `""` | Object storage access key ID. |
| `storage_secret_key` | string | `""` | Object storage secret access key (kept in config.toml). |
| `storage_tool` | string | `""` | Storage CLI to use: aws, mc, rclone, gsutil, or azcopy ('' = auto). |
| `git_repo_url` | string | `""` | Git repository URL used for manifest and chart versioning. |
| `git_remote_name` | string | `"origin"` | Git remote name for push (default origin). |
| `git_branch` | string | `""` | Git branch for commit/push ('' = current branch). |
| `git_username` | string | `""` | Git username or token user for HTTPS authentication. |
| `git_token` | string | `""` | Git password or access token (kept in config.toml). |
| `git_author_name` | string | `""` | Git author name for automatic commits. |
| `git_author_email` | string | `""` | Git author email for automatic commits. |
| `git_ssh_key_file` | string | `""` | Private SSH key path for Git remotes. |
| `git_auto_commit` | bool | `false` | Automatically commit and push after storage/upload saves. |

## Default file

```toml
# crdforge configuration file

# spaces per indentation level (YAML output and editor Tab)
# range: 1..16
indent = 2

# directory for generated manifests ('.' = current directory)
save_dir = "."

# directory/name of the generated Helm chart
helm_dir = "helm-chart"

# include CRD documentation comments in generated manifests
comments = true

# show line numbers in the TUI and web editors
line_numbers = true

# wrap width for comment and description text
# range: 20..500
wrap = 78

# default output directory for 'crdforge refresh'
refresh_dir = "src/bundled"

# port for 'crdforge doc --web' (the local docs web page)
# range: 1024..65535
web_port = 8999

# kubeconfig context to use by default ('' = current context)
kube_context = ""

# namespace for helm apply when the release has none
helm_namespace = "default"

# number of log lines the log reader fetches per pod
# range: 10..5000
log_tail = 200

# run kubectl/helm server-side dry-run before apply
server_dry_run = true

# directory for backup archives (manifests, charts, node configs)
backup_dir = "backups"

# directory for saved deployment diagrams (.png and .mmd)
diagram_dir = "diagrams"

# number of CLI commands kept in the command history
# range: 10..5000
history_size = 200

# mirror registries tried in order by the image puller
image_mirrors = ["registry.aliyuncs.com/google_containers"]

# images the image puller pulls and re-tags to their original names
image_pull_images = ["registry.k8s.io/kube-apiserver:v1.32.13", "registry.k8s.io/kube-controller-manager:v1.32.13", "registry.k8s.io/kube-scheduler:v1.32.13", "registry.k8s.io/kube-proxy:v1.32.13", "registry.k8s.io/pause:3.10", "registry.k8s.io/etcd:3.5.24-0", "registry.k8s.io/coredns/coredns:v1.11.3", "registry.k8s.io/metrics-server/metrics-server:v0.7.2"]

# containerd namespace for image pulls and tags
image_namespace = "k8s.io"

# registry used for short image names
image_source_registry = "registry.k8s.io"

# mirror logins as registry=user:password (kept in this file)
image_registry_credentials = []

# nodes for per-node image pulls over SSH
image_pull_nodes = []

# also tag pulled images by digest when ctr reports one
image_pin_digest = false

# local folder for plugin action files
plugin_dir = "plugins"

# local folder for shareable config profiles
profile_dir = "profiles"

# folder for exported cluster reports
report_dir = "reports"

# number of apply entries kept in the local change log
# range: 10..5000
changelog_size = 200

# seconds to wait for resources to become Ready after apply
# range: 1..3600
wait_timeout = 60

# namespace filled into new namespaced objects
default_namespace = ""

# command used for the external editor ('' = VISUAL/EDITOR)
editor = ""

# open Wait for ready after a successful apply
auto_wait_ready = false

# folder for the drift view ('' = save_dir)
drift_dir = ""

# default timeout in seconds for kubectl and helm calls
# range: 1..3600
command_timeout = 30

# webhook URL for failure notices
notify_webhook = ""

# number of backup archives to keep
# range: 1..1000
backup_keep = 20

# mask Secret values in exported bundles and reports
redact_on_export = true

# path to a kubeconfig file ('' = default KUBECONFIG)
kubeconfig = ""

# default Git repository URL for Argo CD export
argocd_repo_url = ""

# default Argo CD project for exported Applications
argocd_project = "default"

# default path inside the Git repository for Argo CD export
argocd_path = "."

# preset role ('' = ask at startup)
role = ""

# SQLite user database path ('' = users.db beside config.toml)
users_db = ""

# base folder for private per-user homes
users_home = ""

# require web login for editor and config pages
auth_required = false

# S3-compatible object storage settings
storage_endpoint = ""
storage_region = ""
storage_bucket = ""
storage_prefix = ""
storage_access_key = ""
storage_secret_key = ""
storage_tool = ""

# Git versioning settings
git_repo_url = ""
git_remote_name = "origin"
git_branch = ""
git_username = ""
git_token = ""
git_author_name = ""
git_author_email = ""
git_ssh_key_file = ""
git_auto_commit = false
```

## Behavior notes

- Values are checked on load. Wrong types and empty strings fall back to the
  default. Numbers outside the allowed range are clamped.
- Unknown keys are ignored.
- `save_dir` is joined with the file name using `os.path.normpath`. For example
  `save_dir = "."` and name `db` gives `db.yaml`; `save_dir = "out"` gives
  `out/db.yaml`.
- When a file is opened with `crdforge edit`, the same path is used and
  `save_dir` does not change it.
- `comments` sets the starting comment state in the TUI. You can still toggle
  it with `c` in the browser. The Generate screen keeps its preview as is.
- `line_numbers` sets the starting line-number state for the TUI multi-line
  editors (Helm values, raw templates, `.tpl` files, and CRD fields) and the
  web code editor. In a TUI modal press `F2` to toggle the gutter; in the web
  editor use the **Lines** button. `CRDFORGE_LINE_NUMBERS` sets the same key.
- `helm_dir` is read when the app starts. It can be a bare name or a path.
- The parser uses `tomllib` on Python 3.11 and newer. On older Python it uses a
  small built-in parser for flat scalar TOML values.
- If the file has invalid TOML, the app still starts with defaults. The
  `config` command prints the error and the defaults. `config edit` reports the
  error after the editor closes.
- `kube_context` selects the starting context. You can change it at any time
  from the menu with `x`; an empty value follows `kubectl config
  current-context`.
- `helm_namespace` is the fallback namespace for Helm apply. The release
  `Namespace` value in the Helm screen takes priority when set.
- `log_tail` controls how many lines the log reader asks for (`kubectl logs
  --tail`).
- `server_dry_run` controls the apply safety step. When on, `A` on the
  Generate screen, the manifest library, and the Helm screen runs a server-side
  dry-run first. Press `A` again on the Done screen to apply. Set it to `false`
  to apply in one step.
- `backup_dir` is where the Backups screen writes archives. A backup stores
  saved manifests, node configuration files, the Helm chart, diagrams, and the
  current open manifest. Restores go into a new timestamped folder.
- `diagram_dir` is where the deployment view saves PNG and Mermaid `.mmd`
  files. The deployment view is opened with `M` in the browser, Generate, or
  Helm screen, or with `d` on the root menu.
- `history_size` caps the command history file next to `config.toml`
  (`history.json`).
- `changelog_size` caps the local apply change log stored in `.changelog.json`
  next to `config.toml`. It records real applies and Helm applies with time,
  context, resources, result, and output. Server dry-runs are not recorded.
- `wait_timeout` is the polling limit for the Wait for ready screen. The
  screen opens with `w` on the Done screen after a successful apply.
- `image_mirrors` is the ordered mirror list for the image puller. For an
  image such as `registry.k8s.io/coredns/coredns:v1.11.3` and mirror
  `registry.aliyuncs.com/google_containers`, the puller tries
  `<mirror>/coredns/coredns:v1.11.3`, then the flat name
  `<mirror>/coredns:v1.11.3`. After a pull it runs
  `ctr -n k8s.io images tag <mirror-ref> <original-ref>`.
- `image_pull_images` lists the images shown in the Image puller screen.
  Adding or deleting images there writes this key. `image_namespace` sets the
  containerd namespace and `image_source_registry` fills in missing registries
  for short image names.
- `image_registry_credentials` maps mirror registry hosts to logins. The image
  puller adds `--user user:password` to pulls for matching mirrors. The screen
  shows only hosts and user names; passwords stay in `config.toml` and in the
  generated pull script. Keep the file private.
- `image_pull_nodes` lists nodes for `S` in the image puller. The generated
  script runs the pull script on each node with `ssh -o BatchMode=yes`.
- `web_port` is read by `crdforge doc --web`. The `--port` flag overrides it
  for one run. In Docker, `CRDFORGE_WEB_PORT` sets the docs port.
- The docs web server binds to `127.0.0.1` unless `--host` says otherwise.
  Use `--host 0.0.0.0` in a container so the published port can reach it.

## Database, team, policy, registry, and admin panel keys

New keys in `config.toml`:

- `database_url`: PostgreSQL URL (`postgresql://user:pass@host:5432/db`) or empty for SQLite. Also read from `CRDFORGE_DATABASE_URL`.
- `workspaces_home`: base folder for group workspace folders.
- `policy_file`, `policy_required_labels`, `policy_allowed_registries`, `policy_require_limits`, `policy_deny_latest`, `policy_require_non_root`: policy check settings.
- `require_approval`: block apply until an approved request matches the manifest.
- `helm_registry`, `helm_registry_username`, `helm_registry_password`: Helm OCI chart registry settings.
- `jira_url`, `jira_email`, `jira_token`, `jira_project`, `jira_issue_type`: Jira export settings.
- `confluence_url`, `confluence_email`, `confluence_token`, `confluence_space`, `confluence_parent_id`: Confluence export settings.
- `admin_host`, `admin_port`, `admin_token_file`: admin panel bind address, port (default 8090), and root token file.
- `separation_of_duties`: block a requester from approving their own change request (default `true`).
- `oidc_enabled`, `oidc_issuer`, `oidc_client_id`, `oidc_client_secret`, `oidc_scopes`, `oidc_username_claim`, `oidc_groups_claim`, `oidc_redirect_uri`, `oidc_auto_create`, `oidc_verify_signature`: OIDC login settings.
- `saml_enabled`, `saml_idp_entity_id`, `saml_sso_url`, `saml_cert_file`, `saml_sp_entity_id`, `saml_acs_url`, `saml_username_attr`, `saml_groups_attr`, `saml_auto_create`, `saml_verify_signature`: SAML login settings.
- `sso_public_url`, `sso_default_role`, `sso_allowed_domains`, `sso_sync_groups`: shared SSO callback base URL, default role, allowed email domains, and group sync.
- `sso_group_auto_create`: create missing local groups from SSO group claims (default `false`).
- `sso_group_map`: SSO group mapping rules as `claim=group` pairs separated by commas.
- `mfa_issuer`: issuer label shown in authenticator apps for local account MFA (default `crdforge`).


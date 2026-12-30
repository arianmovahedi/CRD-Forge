# crdforge

`crdforge` is a terminal UI (TUI) and command-line tool that builds Kubernetes
custom-resource manifests from bundled CRD schemas. You pick a resource kind,
fill in fields in a tree, and get a clean YAML manifest. The tool also includes
interactive CLI command builders (`kubectl`, `cilium`, `vault`, `cnpg`,
`argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, and `helm`), a Helm chart/template builder,
Kubeadm and node configuration schemas, a terminal documentation browser, and
an interactive documentation website.

This repository is the Python version of crdforge. The package lives at the
repo root: `crdforge_py/`, `pyproject.toml`, `docs/`, and the Docker files.

## Features

- Browse 381 bundled CRD, native Kubernetes, and configuration types, grouped
  into 34 sections.
- Kubeadm configuration section: `InitConfiguration`, `JoinConfiguration`,
  `ClusterConfiguration`, `ResetConfiguration`, `UpgradeConfiguration`,
  `Cluster` (kind), `KubeProxyConfiguration`, `KubeSchedulerConfiguration`,
  and `KubeControllerManagerConfiguration`.
- Node Configurations section: `KubeletConfiguration`,
  `ContainerdConfiguration`, `CrioConfiguration`, `CNIConfiguration`,
  `KernelModules`, `SysctlParameters`, `SystemdUnit`, `ChronyConfiguration`,
  `EtcdConfiguration`, `HaproxyConfiguration`, and `Bind9Configuration`
  (DNS zones and records saved as `named.conf` plus `db.<zone>` files).
- Bundled ecosystems include CloudNativePG, HashiCorp Vault, native Kubernetes,
  Gateway API, Capsule, KEDA, cert-manager, ArgoCD, Argo Rollouts, Kyverno,
  Prometheus Operator, Jaeger, Velero, Rook Ceph, Elastic (ECK), Grafana
  Operator, Loki Operator, OpenTelemetry, Cilium, Traefik, Istio, Strimzi
  Kafka, KubeVirt, MetalLB, External Secrets Operator, Longhorn, Kubeadm, and
  Node Configurations.
- Tree editor with typed fields: strings, integers, numbers, booleans, enums,
  quantities, maps, arrays, and free-form YAML objects.
- Live YAML render pane, search, required-field warnings, and comment toggle.
- Open and edit existing manifests, including multi-document files.
- Queue several documents and generate a multi-document manifest with `---`.
- Grouped root TUI menu with four sections (**Manifests**, **Cluster**,
  **Tools**, **System**) and direct shortcuts for common screens.
- Scrollable key-binding helper (`F1` everywhere; `?` when not typing) with
  searchable actions. Press `Enter` on a binding to run it.
- Live helpers: resource list with delete/restart/scale/logs/port-forward,
  dashboard gauges and node details, events view, server dry-run before apply,
  offline schema check (`V`), Secret decode view with type-specific keys,
  backups and restore, command history, log/event search with metrics,
  cluster security checks, node health with cordon/drain, ingress and
  certificate expiry views, PVC/storage and RBAC views, Helm values diff and
  rollback, and a colored deployment diagram that saves Mermaid `.mmd` and PNG
  files.
- Image puller: pulls images from configured mirror registries, re-tags them
  back to their original names, checks pull status, and can run the script on
  nodes over SSH with registry credentials.
- Offline YAML lint: `crdforge lint FILE` checks schema, style, and deprecated
  API versions without a cluster.
- Apply plan preview (`P` on Generate), manifest version history (`v` in the
  library), a cluster diff screen (`C` in the library with apply/import
  choices), multi-select resource actions, NetworkPolicy builder, local
  plugins, shareable config profiles, cluster report export (`crdforge report`
  or `e`/`H` in Security), backup restore tests (`t` in Backups), Helm
  rendered manifest list (`L` in Helm or `crdforge helm render`), and digest
  pinning for pulled images.
- Interactive command builders for `kubectl`, `cilium`, `vault`, `cnpg`,
  `argo` (Argo CD `argocd` commands plus `kubectl argo rollouts`),
  `longhornctl`, `velero`, `ctr` (containerd), `crictl`, `etcdctl`, and `helm`, with flags, validation
  warnings, copy, and run actions.
- Helm chart builder: `Chart.yaml`, `values.yaml`, release values, `.tpl`
  files, per-document templates, raw template editing, autocomplete, and a live
  rendered preview. Add templates straight from the CRD browser.
- TOML configuration with a per-user file at `~/.config/crdforge/config.toml`.
- Documentation in the terminal: `crdforge doc` shows one page per command,
  screen, key, editor, config option, and module.
- Interactive documentation website: `crdforge doc --web` starts a local
  FastAPI server on port 8999 (set `web_port` in config). It has TUI-style
  pages, short animated terminal demos, and live interactive examples backed by
  the real schemas, emitter, and Helm renderer.
- Docker image with the authenticated crdforge web page on ports 7681 and 8999
  (login, editor, dashboard, per-user config, users, docs).
- Maintainer command to re-download the bundled schemas (`crdforge refresh`).


- Role picker at startup (**All**, **Cluster Admin**, **SRE**, **DevOps**, **Developer**) with preset `role` config and `--role`.
- Object storage upload for Helm chart folders or tar.gz and single manifests, plus Git versioning with configured credentials.
- SQLite login users (SHA-512 passwords), roles, addresses, per-user homes, sessions, and per-user TOML configs with `/login`, `/config`, and `/admin` pages.
- Ready deployment Helm chart in `charts/crdforge` with Deployment, Service, PVC, ConfigMap, Secret, Ingress, Gateway API, PostgreSQL option, and separate admin panel Service/Ingress/Gateway host.
- Team workspaces and groups: add users to groups, group CRD sections, group tools, shared workspace folders, and `crdforge group` commands.
- Template library, policy checks, approval workflow, audit log, manifest notes, multi-cluster dashboard, Helm OCI chart registry push/pull, Jira and Confluence export, and custom team role presets.
- SQLite or PostgreSQL storage through SQLAlchemy ORM models (`models.py` and `db.py`). A single-container SQLite test run is available with `./docker-run.sh` or plain `docker run` with ports 7681, 8999, and 8090.
- Monitoring admin panel on port 8090 with its own hostname and root token. View users and item counts, groups, and more. Create or delete users from the panel. Show the token with `crdforge admin token` and rotate it with `crdforge admin token --rotate`.
- OIDC and SAML single sign-on on the web login page, separation of duties for approvals, and applied manifest version diffs that show who changed what.
- Scoped long-lived API tokens for CI jobs with an expiry date, Prometheus metrics and a `/healthz` health endpoint for the web app and admin panel, per-team quotas, and global search over templates, manifests, notes, and audit.
- Admin bulk actions for user disable/enable, group moves, and workspace reassignment. Every admin action has a CLI command and an admin panel endpoint.
- OpenAPI pages at `/openapi` for the web and admin APIs, and a Python client SDK (`crdforge_py.client.CrdforgeClient`) for API tokens.
- Web workspace at `/editor` with validation, save, version history, and approval submit, plus the CRD browser, Helm chart builder, role-based hamburger menu and toolbar, VS Code-style autocomplete, CRD shadow outlines, Helm template autocomplete and auto-close with an end-line prompt, line-number toggles, annotation/label suggestions, and a toggleable field help panel. Namespace requests and provisioning write a `Namespace` plus a linked `ResourceQuota` (label `crdforge.io/team`), and the `/dashboard` page shows quota use, pending approvals, and drift per team.
- Alembic database migrations (`crdforge db upgrade` / `current`), database backup, restore, and restore-test commands (`crdforge db backup|restore|restore-test`), and scheduled SQLite/PostgreSQL backups (`crdforge backup run|status`).
- MFA (TOTP and recovery codes) for local accounts, cluster and namespace permission rules for users and groups (`crdforge permission`), and SSO group mapping rules with automatic local group creation (`crdforge sso group-map`).
- Helm chart loading keeps every template, including unknown kinds, files with multiple documents, and templates with any extension (for example `statefulset.tpl`); partials and `NOTES.txt` are skipped, and no resource is silently dropped. `crdforge edit chart DIR` also works as `crdforge edit helm DIR` and `crdforge helm edit DIR`.

## Install

Requires Python 3.9+ on a Unix-like terminal (Linux or macOS). Runtime
dependencies: `click`, `PyYAML`, `fastapi`, `uvicorn`, `SQLAlchemy`, and
`alembic`.

```sh
pip3 install --break-system-packages .
```

For local development (reinstall the current tree without touching deps):

```sh
pip3 install --force-reinstall --no-deps --break-system-packages .
```

Run from source without installing:

```sh
PYTHONPATH=. python3 -m crdforge_py --help
```

## Quick start

```sh
crdforge                 # open the TUI menu
crdforge edit db.yaml    # open an existing manifest in the TUI
crdforge doc             # read the docs in the terminal
crdforge doc --web       # open the interactive docs website on port 8999
crdforge config          # print the active TOML configuration
crdforge config edit     # open config.toml in your editor
crdforge helm init .     # create an empty Helm chart directory
```

In the TUI, pick a resource kind, move with the arrow keys, press Enter to edit
a value, and press `g` to generate and save the manifest.

## Docker

Build the image from the repository root:

```sh
docker build -t crdforge .
docker run --rm -p 7681:7681 -p 8999:8999 -p 8090:8090 crdforge
# Or use the single-container SQLite test helper:
./docker-run.sh --build
```

Then open:

| URL | What you get |
| --- | --- |
| `http://localhost:7681/` | Main crdforge web page: login required, then editor, dashboard, my config, users, docs |
| `http://localhost:8999/` | Same crdforge web page with the same login required |
| `http://localhost:8090/` | The admin panel. Read the root token with `docker logs <container>` or `docker exec <container> /crdforge admin token` |

This single-container path uses SQLite and binds the admin panel on port
`8090`. Change the ports with `CRDFORGE_TUI_PORT`, `CRDFORGE_WEB_PORT`, and
`CRDFORGE_ADMIN_PORT`. Mount a host folder to `/work` to keep generated
manifests and charts. See
[`docs/docker.md`](docs/docker.md).

## Configuration

`crdforge config` prints the active settings and the file path. `crdforge
config edit` creates and opens `~/.config/crdforge/config.toml`. Keys: `indent`,
`save_dir`, `helm_dir`, `comments`, `wrap`, `refresh_dir`, `web_port`,
`kube_context`, `helm_namespace`, `log_tail`, `server_dry_run`, `backup_dir`, `diagram_dir`, `history_size`, `image_mirrors`, `image_pull_images`, `image_namespace`, `image_source_registry`, `image_registry_credentials`, `image_pull_nodes`, `image_pin_digest`, `plugin_dir`, `profile_dir`, and `report_dir`.

## Testing

Tracked unit and end-to-end tests live in `tests/` and use the standard
library `unittest`. Run them from the repository root:

```sh
python3 -m unittest discover -s tests -t . -v
```

See [`docs/testing.md`](docs/testing.md) for the test layout, e2e suites, and
how to add tests.

## Documentation

Start at [`docs/index.md`](docs/index.md). It links the architecture overview,
usage guide, feature list, configuration reference, Docker guide, development
notes, the test guide, and one page per module in
[`docs/modules/`](docs/modules/README.md).

The same content is available in the app:

- `crdforge doc` — terminal browser with search. Press `w` to open the web
  version.
- `crdforge doc --web` — interactive web page on port 8999 (`--port`, `--host`,
  `--no-open`).

## Layout

```text
.
├── pyproject.toml          package metadata and console script entry
├── README.md               this file
├── Dockerfile              container with ttyd and the docs server
├── docker-entrypoint.sh    starts the docs server and ttyd
├── docker-compose.yml      optional Compose service
├── .gitignore              Python/build ignores
├── .dockerignore           keeps build output out of the image
├── docs/                   documentation guides and module pages
├── tests/                  tracked unit and end-to-end tests
└── crdforge_py/
    ├── __init__.py         package version
    ├── __main__.py         python -m crdforge_py entry
    ├── cli.py              Click commands (TUI, edit, refresh, helm, config, doc)
    ├── config.py           config.toml handling
    ├── app.py              application state and screen logic
    ├── editors.py          modal value editors
    ├── emit.py             YAML emitter and validation
    ├── helm.py             Helm chart builder and template renderer
    ├── kubectl.py          CLI command builder engine and kubectl actions
    ├── clitools.py         cilium, vault, cnpg, argo, longhornctl, velero, ctr, crictl, etcdctl, and helm builder specs
    ├── import.py           manifest import
    ├── refresh.py          schema downloader (maintainer)
    ├── render.py           screen drawing
    ├── tui.py              terminal event loop
    ├── term.py             raw terminal screen and key reader
    ├── keys.py             shared key names
    ├── schema.py           CRD data model and parser
    ├── docdata.py          docs page model, Markdown rendering, page search
    ├── docpages.py         all documentation page content
    ├── doc.py              terminal docs browser
    ├── web.py              FastAPI docs server and JSON API
    ├── web/                HTML, CSS, and JS for the docs web page
    ├── registry.json       index of bundled types
    └── bundled.tar.gz      bundled CRD YAML files
```

## Notes and limits

- The terminal layer uses `termios`, `tty`, `fcntl`, and `select`. It works on
  Linux and macOS, not on native Windows. The Docker guide gives a browser
  terminal option.
- The Helm template engine is a small built-in renderer. It supports common
  Helm functions and control flow, not the full Go `text/template` language.
- `crdforge refresh` writes CRD YAML files from the network. It is a
  maintainer tool; you must rebuild and reinstall the package afterwards.
  KubeVirt/CDI and Kubeadm schemas are generated or authored manually rather
  than downloaded by `refresh`.
- The CLI command builders work offline and copy commands by default. The
  corresponding binaries (`kubectl`, `cilium`, `vault`, `argocd`) are optional;
  they are only needed to run commands or check the current kubectl context.
- The docs website binds to `127.0.0.1` by default. Use `--host 0.0.0.0` only
  when you want other machines or a Docker port mapping to reach it.

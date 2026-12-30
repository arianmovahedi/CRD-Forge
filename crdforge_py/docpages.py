"""Documentation page content for `crdforge doc` and `crdforge doc --web`.

Each entry is a tuple passed to `docdata.page`:
(id, category, title, summary, body, demo, widget)
"""
from .docdata import (config_widget, demo, helm_widget, kubectl_widget,
                      search_widget, tui)

RAW_PAGES = []

# ===========================================================================
# Start here
# ===========================================================================

RAW_PAGES += [
    (
        "overview", "Start here", "Overview",
        "What crdforge does and how to read these docs.",
        """
        # crdforge

        crdforge is a terminal tool that builds Kubernetes custom-resource
        manifests from CRD schemas. It ships 381 bundled kinds across 34
        ecosystems, including Kubeadm configuration schemas, and shows each
        field with its type, validation, default, and documentation comment.

        The workflow has four steps:

        1. Pick a resource kind from the CRDs area of the menu.
        2. Fill in fields in the tree browser.
        3. Check the live YAML render.
        4. Press `g` to write the manifest file.

        It also includes a Helm chart builder and interactive CLI command
        builders for `kubectl`, `cilium`, `vault`, `cnpg`, `argo`, `longhornctl`,
        `velero`, `ctr`, `crictl`, `etcdctl`, `helm`, `kind`, `jq`, `yq`, and
        `kubeadm` under the CLI Tools
        area of the root menu. It also has an image puller that pulls images
        from configured mirror registries and re-tags them to their original
        names.

        ## Navigation

        - `crdforge doc` opens this documentation inside the terminal.
        - `crdforge doc --web` opens the same pages in a browser on port 8999.
        - Each command, screen, key, editor, config key, and module has its
          own page on both sides.

        ## Documentation keys

        - `↑` / `↓` pick a page in the left list.
        - `Tab` or `→` moves focus to the page text.
        - `↑` / `↓` / `PgUp` / `PgDn` scroll the page.
        - `/` searches titles, summaries, and page text.
        - `w` opens the web version.
        - `q` quits.
        """,
        demo("Opening the docs and reading a page", [
            ("$ ", ["$ crdforge doc", ""]),
            ("↓", [
                "┌ crdforge docs ─────────────────────────────────┐",
                "│ Start here                                     │",
                "▸ Overview                                       │",
                "  Installation                                   │",
                "  The TUI tour                                   │",
                "│ CLI commands                                   │",
                "  crdforge                                       │",
            ]),
            ("Tab", [
                "▸ Overview                                       │",
                "  crdforge is a terminal tool that builds        │",
                "  Kubernetes custom-resource manifests from CRD  │",
                "  schemas.                                       │",
                "  ↑↓ scroll · Tab list · / search · w web · q quit│",
            ]),
        ]),
        tui(),
    ),
    (
        "install", "Start here", "Installation",
        "Install, upgrade, and remove the Python version.",
        """
        ## Requirements

        - Python 3.9 or newer on macOS or Linux.
        - `pip3` (or `pip`).
        - A terminal with 256 colors for the TUI.

        ## Install from the repository root

        ```sh
        pip3 install --break-system-packages .
        ```

        For a reinstall during development:

        ```sh
        pip3 install --force-reinstall --no-deps --break-system-packages .
        ```

        The `--break-system-packages` flag is needed on systems where the
        system Python is marked externally managed, such as Homebrew.

        ## Check the install

        ```sh
        crdforge --version
        crdforge --help
        crdforge doc
        ```

        ## Dependencies

        - `click` for the command line.
        - `PyYAML` for schema and values parsing.
        - `fastapi` and `uvicorn` for `crdforge doc --web`.

        ## Uninstall

        ```sh
        pip3 uninstall crdforge-py
        ```

        ## Docker

        See the `Docker` page for a container with the TUI, docs, and admin
        panel on three ports.
        """,
        demo("Installing from source", [
            ("$ ", ["$ cd crdforge-py", ""]),
            ("$ ", ["$ pip3 install --reinstall --no-deps .",
                    "Successfully installed crdforge-py-0.1.0"]),
            ("$ ", ["$ crdforge --version", "crdforge 0.1.0"]),
        ]),
        None,
    ),
    (
        "docker", "Start here", "Docker",
        "Run the TUI, docs, and admin panel in one container on three ports.",
        """
        ## Build the image

        From the repository root:

        ```sh
        docker build -t crdforge .
        ```

        ## Run the container (single container, SQLite)

        This one command runs everything in one container with SQLite and
        binds the admin panel on port 8090. No Compose file and no Kubernetes
        are needed.

        ```sh
        docker run -d --name crdforge \\
          -p 7681:7681 -p 8999:8999 -p 8090:8090 \\
          -v crdforge-test-data:/work crdforge
        ```

        Or use the helper script: `./docker-run.sh --build`.

        ## Open the three web pages

        | URL | What you get |
        | --- | --- |
        | `http://localhost:7681/` | The main crdforge web page (login required) |
        | `http://localhost:8999/` | The same crdforge web page (login required) |
        | `http://localhost:8090/` | The admin panel with its own root token |

        ## Admin panel on the single-container run

        The admin panel starts with the container on port `8090`. Read the
        root token from the startup log or run:

        ```sh
        docker logs crdforge | grep "Admin root token"
        docker exec crdforge /crdforge admin token
        docker exec crdforge /crdforge admin token --rotate
        ```

        Open `http://localhost:8090/`, enter the root token, then create and
        manage users, groups, bulk actions, API tokens, team quotas, approvals,
        and applied versions.

        ## Change the ports

        ```sh
        docker run --rm -e CRDFORGE_TUI_PORT=8080 -e CRDFORGE_WEB_PORT=9000 \\
          -e CRDFORGE_ADMIN_PORT=9090 \\
          -p 8080:8080 -p 9000:9000 -p 9090:9090 crdforge
        ```

        | Variable | Default | Meaning |
        | --- | --- | --- |
        | `CRDFORGE_TUI_PORT` | `7681` | main web page port |
        | `CRDFORGE_WEB_PORT` | `8999` | additional web page port |
        | `CRDFORGE_ADMIN_PORT` | `8090` | admin panel port |

        ## Keep generated files

        The container starts in `/work`. Mount a folder there:

        ```sh
        docker run --rm -p 7681:7681 -p 8999:8999 -p 8090:8090 \\
          -v "$PWD/out:/work" crdforge
        ```

        ## Without Docker

        Install and run the commands yourself:

        ```sh
        crdforge doc --web --host 0.0.0.0 --port 8999 --no-open &
        crdforge admin panel --host 0.0.0.0 --port 8090 &
        crdforge doc --web --host 0.0.0.0 --port 7681 --no-open
        ```
        """,
        demo("Running the container", [
            ("$ ", [
                "$ docker build -t crdforge .",
                "$ docker run -d --name crdforge -p 7681:7681 -p 8999:8999 -p 8090:8090 crdforge",
                "crdforge web:   http://localhost:7681/",
                "crdforge docs:  http://localhost:8999/",
                "Admin panel:    http://localhost:8090/",
                "Admin root token: crdforge-root-...",
            ]),
            ("", [
                "browser :7681  → terminal running crdforge",
                "  crdforge — CRDs · Helm · CLI Tools",
                "  ▸ CRDs  (381 kinds · 34 ecosystems)",
                "    Helm chart builder",
                "    CLI Tools  (15 builders · kubectl · ctr · velero…)",
                "browser :8999  → interactive docs web page",
                "browser :8090  → admin panel (root token login)",
            ]),
        ]),
        None,
    ),
    (
        "tour", "Start here", "The TUI tour",
        "How the screens connect and how to move around.",
        """
        ## The screens

        | Screen | How to reach it | Purpose |
        | --- | --- | --- |
        | Menu | start, `Esc` from a screen | pick Manifests, Cluster, Tools, or System |
        | Browser | `Enter` on a kind | edit fields of one document |
        | Generate | `g` in the browser | review YAML and save path |
        | Done | `Enter` on Generate | confirm the written file |
        | CLI builder | CLI Tools → kubectl/cilium/vault/cnpg/argo/longhorn/velero/ctr/crictl | build a command |
        | Helm | Manifests → Helm chart builder | edit templates and write a chart |

        The header shows the current screen. The footer always shows the keys
        that work on that screen.

        The root menu has four groups: **Manifests** (CRDs, Helm, saved manifest
        library, import), **Cluster** (dashboard, resources, events, logs),
        **Tools** (CLI Tools, contexts, history, image puller), and **System**
        (backups, deployment diagram). CRDs lists the 34 ecosystems (including
        Kubeadm and Node Configurations) and their kinds. **CLI Tools** lists
        the fifteen command builders. Press `F1` anywhere for the scrollable
        key-binding helper; `?` also works when you are not typing.

        ## Moving around

        - `↑` / `↓` move the selection on every screen.
        - `Enter` opens or edits the selected item.
        - `Esc` goes back one level: kind list → ecosystems → root → quit, or
          CLI Tools → root. At the top menu it quits.
        - `/` searches on the menu and in the browser.
        - `F1` opens the key-binding helper anywhere. `?` opens it when not typing.
        - Cluster shortcuts: `k` security check, `n` node health and drain,
          `t` ingress and certificates, `v` PVCs and storage, `r` RBAC,
          `Q` namespace quotas.
        - Recovery shortcuts: `c` local change log of applies, `j` finalizer
          manager for stuck objects.
        - Tools shortcuts: `a` saved stacks, `g` folder drift view.
        - Offline lint: `crdforge lint FILE...` checks YAML style and schema.
        - Image puller: `L` credentials, `N` SSH nodes, `t` pull status,
          `S` run over SSH; Helm screen `V` shows values diff and rollback.
        - `q` quits from most screens.

        ## Layout

        Press `f` to switch between the wide and centered layout. The wide
        layout uses the full terminal width for the right pane.

        > Tip: start with a small kind such as `Cluster` or `Deployment`.
        """,
        demo("Walking from the menu into a kind", [
            ("", [
                " crdforge — CRDs · Helm · CLI Tools               ",
                " ▸ CRDs  (381 kinds · 34 ecosystems)              ",
                "   Helm chart builder                             ",
                "   CLI Tools  (15 builders · kubectl · ctr · velero…)",
                " ↑↓ select area · Enter open · / search · q quit  ",
            ]),
            ("Enter", [
                " crdforge │ CRDs — choose an ecosystem            ",
                " ▸ CloudNativePG  (11 kinds)                     ",
                "   HashiCorp Vault  (9 kinds)                    ",
                "   Native Kubernetes  (42 kinds)                 ",
                "   Node Configurations  (11 kinds)                 ",
                " ↑↓ select ecosystem · Enter open · Esc back      ",
            ]),
            ("Enter", [
                " crdforge │ CloudNativePG                         ",
                " ▸ Cluster          PostgreSQL cluster            ",
                "   Backup           backup to object storage      ",
                "   Pooler           connection pooler             ",
                " esc: back · / search kinds · q quit              ",
            ]),
            ("Enter", [
                " crdforge · Cluster          v: help  c: comments ",
                " ▾ metadata metadata                              ",
                "   ▸ name       string (required)                 ",
                " ▾ spec                                           ",
                "   ▸ instances  integer                           ",
                "   ▸ imageName  string                            ",
                " ↑↓ move · Enter edit · g gen · q quit            ",
            ]),
        ]),
        tui(),
    ),
    (
        "workflow", "Start here", "Build your first manifest",
        "A short end-to-end example from the menu to a written YAML file.",
        """
        ## Steps

        1. Run `crdforge`.
        2. Open `CloudNativePG`, then pick `Cluster`.
        3. Press `Enter` on `metadata → name` and type `db`.
        4. Open `spec` and set `instances` to `3`.
        5. Press `v` until the right pane shows the live YAML.
        6. Press `g` to open the Generate screen.
        7. Press `Enter` to write `db.yaml` in the current directory.

        ## Result

        ```yaml
        apiVersion: postgresql.cnpg.io/v1
        kind: Cluster
        metadata:
          name: db
        spec:
          instances: 3
        ```

        ## Where the file goes

        The default path is `save_dir` from config plus the file name. With
        `save_dir = "."` the file is written in the current directory. You can
        edit the path on the Generate screen before you press `Enter`.

        ## Next steps

        - Open `spec.storage.size` to set a volume size.
        - Press `o` to start a second document.
        - Press `g` again to write all documents separated by `---`.
        """,
        demo("Building and writing a Cluster", [
            ("Enter", [
                " crdforge · Cluster          v: yaml            ",
                " ▾ metadata                                     ",
                "   ▸ name       db                              ",
                " ▾ spec                                         ",
                "   ▸ instances  3                               ",
                " ↑↓ move · Enter edit · v view · g gen          ",
            ]),
            ("g", [
                " crdforge · Generate                            ",
                " apiVersion: postgresql.cnpg.io/v1              ",
                " kind: Cluster                                  ",
                " metadata:                                      ",
                "   name: db                                      ",
                " spec:                                          ",
                "   instances: 3                                 ",
                " path: db.yaml   Enter: write · Esc: back       ",
            ]),
            ("Enter", [
                " crdforge · Done                                ",
                " wrote db.yaml                                  ",
                " r: back to browser · q: quit                   ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}, "spec": {"instances": 3}}),
    ),
    (
        "kubeadm-configs", "Start here", "Kubeadm configurations",
        "Create kubeadm init, join, cluster, and component configuration YAML.",
        """
        ## Available schemas

        The **Kubeadm** ecosystem in the CRDs area holds nine configuration
        types, and **Node Configurations** holds the node-level builders, all in
        the same CRD-like YAML format as the bundled CRDs:

        | Kind | API version |
        | --- | --- |
        | `InitConfiguration` | `kubeadm.k8s.io/v1beta4` |
        | `JoinConfiguration` | `kubeadm.k8s.io/v1beta4` |
        | `ClusterConfiguration` | `kubeadm.k8s.io/v1beta4` |
        | `ResetConfiguration` | `kubeadm.k8s.io/v1beta4` |
        | `UpgradeConfiguration` | `kubeadm.k8s.io/v1beta4` |
        | `Cluster` (kind) | `kind.x-k8s.io/v1alpha4` |
        | `KubeProxyConfiguration` | `kubeproxy.config.k8s.io/v1alpha1` |
        | `KubeSchedulerConfiguration` | `kubescheduler.config.k8s.io/v1` |
        | `KubeControllerManagerConfiguration` | `kubecontrollermanager.config.k8s.io/v1alpha1` |

        The **Node Configurations** ecosystem holds the node-level builders:

        | Kind | API version |
        | --- | --- |
        | `KubeletConfiguration` | `kubelet.config.k8s.io/v1beta1` |
        | `ContainerdConfiguration` | `containerd.config.k8s.io/v1` |
        | `CrioConfiguration` | `crio.config.k8s.io/v1` |
        | `CNIConfiguration` | `cni.config.k8s.io/v1` |
        | `KernelModules` | `nodeconfig.k8s.io/v1` |
        | `SysctlParameters` | `nodeconfig.k8s.io/v1` |
        | `SystemdUnit` | `nodeconfig.k8s.io/v1` |
        | `ChronyConfiguration` | `nodeconfig.k8s.io/v1` |
        | `EtcdConfiguration` | `nodeconfig.k8s.io/v1` |
        | `HaproxyConfiguration` | `nodeconfig.k8s.io/v1` |
        | `Bind9Configuration` | `bind9.config.k8s.io/v1` |

        ## Usage

        1. Press `Enter` on `CRDs`, then pick `Kubeadm`.
        2. Pick a configuration kind, for example `InitConfiguration`.
        3. Fill in fields such as `localAPIEndpoint.advertiseAddress`,
           `nodeRegistration.name`, or `kubernetesVersion`.
        4. Press `g` to review and save the YAML.

        The emitted manifest includes `apiVersion` and `kind`, so it can be
        passed to `kubeadm init --config`, `kubeadm join --config`, or
        `kubeadm config migrate`. Kubeadm kinds also work in the Helm builder
        like any other kind.

        ## Notes

        - These schemas are authored manually and kept in `bundled.tar.gz`
          alongside the downloaded CRDs; `crdforge refresh` does not download
          them.
        - Use `kubeadm config print init-defaults` on a cluster to see a full
          reference configuration for your kubeadm version.
        """,
        demo("Editing an InitConfiguration", [
            ("Enter", [
                " crdforge │ CRDs — choose an ecosystem            ",
                "   Cilium  (29 kinds)                             ",
                "   Traefik  (10 kinds)                            ",
                " ▸ Kubeadm  (9 kinds)                            ",
                " ↑↓ select ecosystem · Enter open · Esc back      ",
            ]),
            ("Enter", [
                " crdforge · InitConfiguration  v: help           ",
                " ▾ metadata                                      ",
                "   ▸ name       string (required)                ",
                " ▾ localAPIEndpoint                              ",
                "   ▸ advertiseAddress  string                    ",
                " ▾ nodeRegistration                              ",
            ]),
            ("g", [
                " crdforge · Generate                             ",
                " apiVersion: kubeadm.k8s.io/v1beta4              ",
                " kind: InitConfiguration                         ",
                " localAPIEndpoint:                               ",
                "   advertiseAddress: 192.168.1.10                ",
            ]),
        ]),
        None,
    ),
]

# ===========================================================================
# CLI commands
# ===========================================================================

RAW_PAGES += [
    (
        "cmd-crdforge", "CLI commands", "crdforge",
        "Start the interactive TUI.",
        """
        ## Usage

        ```sh
        crdforge
        ```

        With no subcommand, crdforge loads the config and starts the main menu.

        ## What it does

        - Reads `~/.config/crdforge/config.toml` if it exists.
        - Applies `indent`, `wrap`, `comments`, `save_dir`, and `helm_dir`.
        - Opens the menu on the alternate terminal screen.

        ## Notes

        - `crdforge --help` lists all commands.
        - `crdforge --version` prints the version.
        - `Ctrl+C` works as a safe quit from any screen.
        """,
        demo("Starting the app", [
            ("$ ", ["$ crdforge", ""]),
            ("", [
                " crdforge — CRDs · Helm · CLI Tools               ",
                " ▸ CRDs  (381 kinds · 34 ecosystems)              ",
                "   Helm chart builder                             ",
                "   CLI Tools  (15 builders · kubectl · ctr · velero…)",
            ]),
        ]),
        tui(),
    ),
    (
        "cmd-edit", "CLI commands", "crdforge edit",
        "Open an existing manifest in the TUI and write back to the same file.",
        """
        ## Usage

        ```sh
        crdforge edit FILE
        crdforge edit chart CHART_DIR
        crdforge edit helm CHART_DIR
        crdforge helm edit CHART_DIR
        ```

        `FILE` is a path to a YAML manifest or a multi-document YAML file.
        `CHART_DIR` is an existing Helm chart directory. All three Helm chart
        forms load the chart in the Helm screen.

        ## Behavior

        - Parses every YAML document in the file.
        - Matches `apiVersion` and `kind` against the bundled registry.
        - Drops `apiVersion`, `kind`, and `status`.
        - Loads the other fields into the browser.
        - Writes back to the same path on the Generate screen.

        For a multi-document file, earlier documents go to the queue. Press
        `s` in the browser to switch between them.

        Fields that are not in the schema are kept and emitted with a note
        comment.

        ## Example

        ```sh
        crdforge edit db.yaml
        crdforge edit multi.yaml
        crdforge edit chart ./web-chart
        crdforge helm edit ./web-chart
        ```

        ## Error cases

        A malformed file or an unknown kind stops the import. The footer shows
        the error and lists supported kinds.
        """,
        demo("Editing an existing manifest", [
            ("$ ", ["$ crdforge edit db.yaml"]),
            ("", [
                " crdforge · Cluster          v: help            ",
                " ▾ metadata                                     ",
                "   ▸ name       db                              ",
                " ▾ spec                                         ",
                "   ▸ instances  3                               ",
                " path: db.yaml        (loaded from file)        ",
                " ↑↓ move · Enter edit · g gen · q quit          ",
            ]),
            ("g", [
                " crdforge · Generate                            ",
                " metadata:                                      ",
                "   name: db                                      ",
                " spec:                                          ",
                "   instances: 3                                 ",
                " path: db.yaml   Enter: write · Esc: back       ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}, "spec": {"instances": 3}}),
    ),
    (
        "cmd-refresh", "CLI commands", "crdforge refresh",
        "Download new CRD schemas for maintainers.",
        """
        ## Usage

        ```sh
        crdforge refresh
        crdforge refresh --out DIR
        ```

        Without `--out`, the command uses `refresh_dir` from config. The
        default is `src/bundled`.

        ## What it does

        - Downloads the CRD files listed in `refresh.py`.
        - Splits the Rook bundle into one file per CRD.
        - Expands native Kubernetes OpenAPI definitions from the swagger spec.
        - Writes the YAML files into the output folder.

        ## Notes

        `refresh` does not rebuild `registry.json` or `bundled.tar.gz`. Those
        are packaged by hand. See the "Modify crdforge" pages.

        > This is a maintainer task. Normal users do not need it.
        """,
        demo("Refreshing the bundled schemas", [
            ("$ ", ["$ crdforge refresh --out src/bundled"]),
            ("", [
                "downloading CloudNativePG CRDs…",
                "downloading cert-manager CRDs…",
                "downloading Kyverno CRDs…",
                "expanding native Kubernetes kinds…",
                "wrote 381 files to src/bundled",
            ]),
        ]),
        None,
    ),
    (
        "cmd-helm-init", "CLI commands", "crdforge helm init",
        "Create an empty Helm chart folder with the standard layout.",
        """
        ## Usage

        ```sh
        crdforge helm init [OUT] [--name NAME]
        ```

        | Argument | Default | Meaning |
        | --- | --- | --- |
        | `OUT` | `.` | Parent folder for the chart |
        | `NAME` | `crdforge-chart` | Chart folder and `Chart.yaml` name |

        The command writes to `OUT/NAME`.

        ## Files created

        ```text
        <OUT>/<NAME>/
        ├── .helmignore
        ├── Chart.yaml
        ├── values.yaml
        ├── charts/
        └── templates/
            ├── NOTES.txt
            ├── _helpers.tpl
            └── tests/test-connection.yaml
        ```

        Existing files are never overwritten.

        ## Example

        ```sh
        crdforge helm init ./out --name my-chart
        ```
        """,
        demo("Creating a chart folder", [
            ("$ ", ["$ crdforge helm init ./out --name my-chart",
                    "created out/my-chart"]),
            ("$ ", ["$ find out/my-chart -type f",
                    "out/my-chart/Chart.yaml",
                    "out/my-chart/values.yaml",
                    "out/my-chart/templates/NOTES.txt",
                    "out/my-chart/templates/_helpers.tpl"]),
        ]),
        helm_widget(
            template="apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: {{ .Release.Name }}-demo\ndata:\n  replicas: {{ .Values.replicas | quote }}",
            values="replicas: 2\nimage: nginx:latest\n",
            focus="template",
        ),
    ),
    (
        "cmd-config", "CLI commands", "crdforge config",
        "Print the config file path and the effective TOML.",
        """
        ## Usage

        ```sh
        crdforge config
        ```

        The output starts with `# config file: <path>` and then prints the
        effective config as commented TOML. Missing keys show their default.

        `crdforge config` does not create the file. Use `crdforge config edit`
        to create and open it.

        ## Example output

        ```toml
        # config file: /home/me/.config/crdforge/config.toml
        indent = 2
        save_dir = "."
        helm_dir = "helm-chart"
        comments = true
        wrap = 78
        refresh_dir = "src/bundled"
        web_port = 8999
        kube_context = ""
        helm_namespace = "default"
        log_tail = 200
        server_dry_run = true
        backup_dir = "backups"
        diagram_dir = "diagrams"
        history_size = 200
        ```

        If the file has a TOML error, the command prints the error to stderr
        and shows the defaults.
        """,
        demo("Viewing the config", [
            ("$ ", ["$ crdforge config",
                    "# config file: ~/.config/crdforge/config.toml",
                    "indent = 2",
                    "save_dir = \".\"",
                    "helm_dir = \"helm-chart\"",
                    "comments = true",
                    "web_port = 8999",
                    "kube_context = \"\"",
                    "helm_namespace = \"default\"",
                    "log_tail = 200",
                    "server_dry_run = true",
                    "backup_dir = \"backups\"",
                    "diagram_dir = \"diagrams\"",
                    "history_size = 200"]),
        ]),
        config_widget(),
    ),
    (
        "cmd-config-edit", "CLI commands", "crdforge config edit",
        "Create and edit config.toml in your editor, then check it.",
        """
        ## Usage

        ```sh
        crdforge config edit
        ```

        ## What it does

        1. Creates `~/.config/crdforge/config.toml` with comments and defaults
           if it does not exist.
        2. Opens it in `$VISUAL`, then `$EDITOR`, then the first available of
           `nano`, `vi`, or `vim` (`notepad` on Windows).
        3. Loads the file again after the editor closes.
        4. Reports a TOML error if the file is invalid.

        ## Example

        ```sh
        crdforge config edit
        # change indent = 4 and save
        crdforge config
        ```

        ## Config location

        Each user has their own file:

        ```text
        ~/.config/crdforge/config.toml
        ```

        Set `CRDFORGE_CONFIG` to test with a different file.
        """,
        demo("Changing indent with the editor", [
            ("$ ", ["$ crdforge config edit"]),
            ("", [
                "# crdforge configuration file",
                "",
                "# spaces per indentation level",
                "indent = 2              ← change to 4",
                "",
                "save_dir = \".\"",
            ]),
            ("$ ", ["saved ~/.config/crdforge/config.toml",
                    "$ crdforge config | grep indent",
                    "indent = 4"]),
        ]),
        config_widget("indent"),
    ),
    (
        "cmd-doc", "CLI commands", "crdforge doc",
        "Open the interactive documentation in the terminal.",
        """
        ## Usage

        ```sh
        crdforge doc
        ```

        ## What you get

        - A left list of categories and pages.
        - A right pane with the full page text.
        - Each command, screen, key, editor, config key, and module has its
          own page.

        ## Keys

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Move in the page list (or scroll text when focused) |
        | `→` / `Tab` | Focus the page text |
        | `←` | Focus the page list |
        | `PgUp` / `PgDn`, `Home` / `End` | Scroll the page text |
        | `/` | Search all pages |
        | `Enter` | Open selected page and focus text |
        | `w` | Open the web version (`--web`) |
        | `q` | Quit |

        ## Plain output

        When stdout is not a terminal, `crdforge doc` prints the overview page
        as plain text. This is useful in scripts and pipes.

        ```sh
        crdforge doc | less
        ```
        """,
        demo("Using the terminal docs", [
            ("$ ", ["$ crdforge doc"]),
            ("/", [
                "┌ crdforge docs ───── search: helm ────────────┐",
                "│ Helm builder                                   │",
                "▸ helm raw template (t)                         │",
                "  helm values, chart, release (H C R)           │",
                "  helm write chart (g)                          │",
                "└────────────────────────────────────────────────┘",
            ]),
            ("Enter", [
                "┌ helm raw template (t) ────────────────────────┐",
                "│ Press t in the browser while Helm mode is on.  │",
                "│ Edit the raw template for this document.       │",
                "│ Enter: new line · Tab: indent · Ctrl+S: save   │",
                "│ ↑↓ scroll · Tab list · / search · q quit       │",
            ]),
        ]),
        None,
    ),
    (
        "cmd-doc-web", "CLI commands", "crdforge doc --web",
        "Start the local docs website on port 8999 and open it.",
        """
        ## Usage

        ```sh
        crdforge doc --web
        crdforge doc --web --port 9001
        crdforge doc --web --no-open
        crdforge doc --web --host 0.0.0.0
        ```

        ## What it does

        - Starts a FastAPI server on `127.0.0.1` by default.
        - Uses `web_port` from config. The default is `8999`.
        - Opens `http://127.0.0.1:<port>/` in the default browser unless
          `--no-open` is given.

        ## Options

        | Option | Meaning |
        | --- | --- |
        | `--port N` | Override `web_port` for this run |
        | `--host HOST` | Bind address (default `127.0.0.1`; use `0.0.0.0` in Docker) |
        | `--no-open` | Print the URL but do not open a browser |

        ## Set the port in config

        ```toml
        web_port = 8999
        ```

        ## Stop the server

        Press `Ctrl+C` in the terminal that runs the server.

        ## What is on the page

        - A left menu with the same categories as `crdforge doc`.
        - A TUI-style terminal window.
        - Animated short demos for each page.
        - Interactive examples: mini TUI, config editor, kubectl builder,
          Helm template playground, and kind search.
        """,
        demo("Starting the web docs", [
            ("$ ", ["$ crdforge doc --web",
                    "crdforge docs: http://127.0.0.1:8999/",
                    "press Ctrl+C to stop"]),
            ("", [
                "browser opens:                                  ",
                "┌ crdforge docs ─────────────── web ───────────┐",
                "│ Start here     │  Overview                   │",
                "│ ▸ Overview     │  crdforge is a terminal     │",
                "│ CLI commands   │  tool that builds …         │",
                "│ Config         │  ▶ animated demo            │",
                "│ Modify         │  Try it: [mini TUI]         │",
            ]),
            ("Ctrl+C", ["crdforge docs stopped"]),
        ]),
        None,
    ),
    (
        "cmd-help", "CLI commands", "Help and version flags",
        "List commands and print the version.",
        """
        ## Usage

        ```sh
        crdforge --help
        crdforge --version
        crdforge COMMAND --help
        ```

        ## Commands

        | Command | Purpose |
        | --- | --- |
        | `crdforge` | Open the TUI |
        | `crdforge edit FILE` | Edit an existing manifest |
        | `crdforge refresh [--out DIR]` | Download CRD schemas |
        | `crdforge helm init [OUT] [--name NAME]` | Create a chart folder |
        | `crdforge config [edit]` | Show or edit the config |
        | `crdforge doc [--web] [--port N]` | Read the docs |

        ## Examples

        ```sh
        crdforge helm --help
        crdforge doc --help
        crdforge config --help
        ```
        """,
        demo("Reading help", [
            ("$ ", ["$ crdforge --help",
                    "Usage: crdforge [OPTIONS] COMMAND [ARGS]...",
                    "",
                    "  Interactive TUI that builds Kubernetes custom-resource",
                    "  manifests from CRD schemas.",
                    "",
                    "Commands:",
                    "  config  Show or edit the crdforge configuration",
                    "  doc     Browse the crdforge documentation"]),
        ]),
        None,
    ),
]

# ===========================================================================
# TUI screens
# ===========================================================================

RAW_PAGES += [
    (
        "screen-menu", "TUI screens", "Menu screen",
        "The start screen: CRDs, Helm chart builder, and CLI Tools.",
        """
        ## Layout

        The root menu has these entries:

        - **CRDs** — 381 kinds in 34 ecosystems including Kubeadm and Node Configurations. `Enter`
          opens the ecosystem list; `Enter` again lists that ecosystem's kinds;
          `Enter` on a kind opens the browser.
        - **Helm chart builder** — opens the Helm screen directly.
        - **CLI Tools** — lists the `kubectl`, `cilium`, `vault`, `cnpg`,
          `argo`, `longhornctl`, `velero`, `ctr` (containerd), `crictl`,
          `etcdctl`, `helm`, `kind`, `jq`, `yq`, and `kubeadm` command builders.
        - **Port-forward manager** — list and stop background port-forwards (`P`).
        - **Services** — Git hosting, object storage, secret managers, and registry (`S`).
        - **Cluster contexts** — switch the kubeconfig context used by builders,
          apply, diff, logs, and the dashboard (`x`).
        - **Cluster dashboard** — namespaces, nodes, pod health, CPU/memory usage,
          and the log reader for the selected context.
        - **Import live object** — fetch an existing object with `kubectl get -o yaml`
          and edit it in the builder (`i`).
        - **Saved manifest library** — browse manifests in `save_dir`; edit, diff, apply, or delete them.
        - **Cluster resources** — list pods, workloads, services, and more; delete, restart, scale, view logs, or start a port-forward.
        - **Cluster events** — recent Kubernetes events for the selected context (`e`).
        - **Command history** — saved CLI commands; copy or run them (`h`).
        - **Backups** — archive manifests, Helm charts, node configs, and diagrams; restore into a new folder (`b`).
        - **Deployment diagram** — boxes view and Mermaid text; save PNG + `.mmd` (`d` or `M`).

        ## Keys

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Move selection |
        | `Enter` | Open an area, ecosystem, kind, tool, or Helm |
        | `/` | Search all kinds, ecosystems, tools, and Helm |
        | `x` | Open the context selector |
        | `l` | Open the log reader |
        | `i` | Import a live object from the selected context |
        | `h` | Open command history |
        | `b` | Open backups |
        | `e` | Open cluster events |
        | `d` | Open the deployment diagram |
        | `s` | Open the queued-document picker |
        | `f` | Toggle wide and centered layout |
        | `Esc` | Go back one level; at the root it quits |
        | `q` | Quit |

        ## Search

        Search matches labels, descriptions, API versions, ecosystem names,
        tool names, and Helm. Type to filter, `↑` / `↓` to pick, `Enter` to
        open, `Esc` to close. Inside an ecosystem, `/` searches only that
        ecosystem's kinds.

        ## Ecosystems

        CloudNativePG, HashiCorp Vault, Native Kubernetes, Gateway API, Capsule,
        KEDA, cert-manager, ArgoCD, Argo Rollouts, Kyverno, Prometheus Operator,
        Jaeger, Velero, Rook Ceph, Elastic (ECK), Grafana Operator, Loki
        Operator, OpenTelemetry, Cilium, Traefik, Istio, Strimzi Kafka,
        KubeVirt, MetalLB, External Secrets Operator, Kubeadm, Longhorn,
        Node Configurations, Keycloak Operator, Sealed Secrets, Percona
        Operators, Redis Operator, and ClickHouse Operator.
        """,
        demo("Choosing a kind from the menu", [
            ("", [
                " crdforge — CRDs · Helm · CLI Tools               ",
                " ▸ CRDs  (381 kinds · 34 ecosystems)              ",
                "   Helm chart builder                             ",
                "   CLI Tools  (15 builders · kubectl · ctr · velero…)",
                " ↑↓ select area · Enter open · / search · q quit  ",
            ]),
            ("Enter", [
                " crdforge │ CRDs — choose an ecosystem            ",
                " ▸ CloudNativePG  (11 kinds)                     ",
                "   HashiCorp Vault  (9 kinds)                    ",
                "   Node Configurations  (11 kinds)                 ",
                " ↑↓ select ecosystem · Enter open · Esc back      ",
            ]),
            ("/", [
                " search: deployment",
                " ▸ Deployment        apps/v1                      ",
                "   DeploymentConfig  …                            ",
                " Enter: open · ↑↓ pick · Esc: close               ",
            ]),
            ("Enter", [
                " crdforge · Deployment      v: help               ",
                " ▾ metadata                                     ",
                "   ▸ name       string (required)               ",
                " ▾ spec                                         ",
                "   ▸ replicas   integer                          ",
            ]),
        ]),
        search_widget(),
    ),
    (
        "screen-browser", "TUI screens", "Browser screen",
        "The field tree where you edit one document.",
        """
        ## Layout

        - The left pane is the field tree. Open objects and arrays show `▾`,
          closed ones show `▸`.
        - The right pane has four modes, cycled with `v`: field help, live YAML
          render, hover help, and hidden.
        - The header shows the kind and the current right-pane mode.
        - The footer shows the keys for this screen.

        ## Rows

        Each row shows the field name and a short preview: a type, the current
        value, or a count for arrays and maps. Required fields are marked when
        empty.

        ## Keys

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Move through rows |
        | `Enter` / `→` | Edit a value or expand an object or array |
        | `←` | Collapse the current branch |
        | `/` | Search paths and schema fields |
        | `n` | Next match |
        | `x` | Clear the value |
        | `d` | Delete the selected array item |
        | `o` | Queue this document and start another |
        | `s` | Pick a queued document |
        | `c` | Toggle documentation comments |
        | `v` | Cycle the right pane |
        | `Tab` | Focus the render pane for scrolling |
        | `f` | Toggle layout |
        | `g` | Open Generate (or write the chart in Helm mode) |
        | `q` | Quit |

        Try the interactive mini browser below. Click a row or use the keys.
        """,
        demo("Editing fields in the browser", [
            ("", [
                " crdforge · Cluster          v: help  c: comments ",
                " ▾ metadata metadata                             ",
                "   ▸ name       string (required)                ",
                " ▾ spec                                          ",
                "   ▸ instances  integer 3                        ",
                "   ▸ imageName  string                           ",
                " ↑↓ move · Enter edit · v view · g gen · q quit  ",
            ]),
            ("Enter", [
                " enter value for spec.instances",
                " 3_                                             ",
                " Enter: save · Esc: cancel                      ",
            ]),
            ("v", [
                " crdforge · Cluster          v: yaml             ",
                " apiVersion: postgresql.cnpg.io/v1              ",
                " kind: Cluster                                  ",
                " metadata:                                      ",
                "   name: db                                      ",
                " spec:                                          ",
                "   instances: 3                                 ",
                " Tab: scroll render · v: next view              ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}, "spec": {"instances": 3}}),
    ),
    (
        "screen-generate", "TUI screens", "Generate screen",
        "Review the final YAML and choose where to write it.",
        """
        ## How to open it

        Press `g` in the browser.

        ## Layout

        - The preview shows the complete YAML for all queued documents.
        - The bottom line shows the editable save path.
        - The default path is `save_dir` plus the file name:
          - `metadata.name.yaml`, for example `db.yaml`
          - `KIND.yaml` when no name is set
          - `manifest.yaml` for multi-document output
          - the original path when the document came from `crdforge edit`

        ## Keys

        | Key | Action |
        | --- | --- |
        | `Enter` | Write the file to the shown path |
        | `c` | Toggle comments in the preview |
        | `↑` / `↓`, `PgUp` / `PgDn` | Scroll the preview |
        | text keys | Edit the save path |
        | `Esc` | Back to the browser |

        ## Validation

        Warnings appear under the preview. Common warnings are a missing
        `metadata.name` and missing required fields in active objects.
        """,
        demo("Saving from the Generate screen", [
            ("g", [
                " crdforge · Generate                            ",
                " apiVersion: postgresql.cnpg.io/v1              ",
                " kind: Cluster                                  ",
                " metadata:                                      ",
                "   name: db                                      ",
                " spec:                                          ",
                "   instances: 3                                 ",
                " path: db.yaml   Enter: write · Esc: back       ",
            ]),
            ("Enter", [
                " crdforge · Done                                ",
                " wrote db.yaml                                  ",
                " r: back to browser · q: quit                   ",
            ]),
        ]),
        tui(screen="generate",
            preset={"metadata": {"name": "db"}, "spec": {"instances": 3}}),
    ),
    (
        "screen-done", "TUI screens", "Done screen",
        "Confirms the written file path.",
        """
        ## What it shows

        The `Done` screen shows `wrote <path>` after a successful write.

        ## Keys

        | Key | Action |
        | --- | --- |
        | `A` | Apply now (after a passed server dry-run) |
        | `w` | Wait for the applied resources to become Ready |
        | `r` | Back to the previous screen |
        | `q` / `Esc` | Quit |

        When an apply or dry-run fails, the Done screen adds a **Why it
        failed** block with the likely cause and a next step. Causes include an
        admission webhook rejection, RBAC denial, quota or LimitRange blocks,
        immutable fields, unknown fields, a missing CRD, or a lost cluster
        connection.

        ## Notes

        - A successful apply is recorded in the local change log (`c` on the
          root menu).
        - Files are written as UTF-8 with a trailing newline.
        - Multi-document output joins documents with `---`.
        - If the folder does not exist, the write fails and the error shows
          on the Generate screen.
        """,
        demo("Leaving the Done screen", [
            ("", [
                " crdforge · Done                                ",
                " wrote db.yaml                                  ",
                " r: back to browser · q: quit                   ",
            ]),
            ("q", ["$ "]),
        ]),
        None,
    ),
    (
        "screen-kubectl", "TUI screens", "CLI builder screen",
        "Build a kubectl, cilium, vault, cnpg, argo, longhornctl, velero, ctr, crictl, etcdctl, or helm command step by step.",
        """
        ## How to open it

        Pick **CLI Tools** on the root menu, then pick `kubectl`, `cilium`,
        `vault`, `cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, or `helm`. Quitting a builder returns to the CLI
        Tools list with that tool selected.

        ## Steps

        All builders share one wizard. For `kubectl`:

        1. **Action** — `get`, `describe`, `logs`, `exec`, `apply`, `delete`,
           `edit`, `top`, `port-forward`, `scale`, `rollout status`,
           `rollout restart`, `rollout history`, `patch`, or `custom`.
        2. **Kind** — pick the resource kind. `apply` skips this step.
        3. **Name** — type the resource name. `apply` skips this step.
        4. **Flags** — toggle or edit action-specific flags.
        5. **Extra arguments** — extra args, or the exec command.
        6. **Review** — copy or run the command.
        7. **Custom command** — only for `custom`.

        Other tools use action, flags, extra arguments, review, and a custom
        action for a free-form command tail. See the "CLI Tools" category for
        each tool's actions and examples.

        ## Details

        - The top line shows the tool title (`kubectl command builder`,
          `cilium command builder`, `vault command builder`, `cnpg command
          builder`, or `argo command builder`).
        - kubectl and kubectl-based commands show the current `kubectl` context
          when `kubectl` is available; other tools show that they run locally.
        - Apply prefills `-f` with the manifest path from the editor.
        - Warnings flag a missing name, empty apply file, or missing required
          flags.
        - See the "Kubectl builder" category for shared keys and JSONPath help.
        """,
        demo("Building a get command", [
            ("Enter", [
                " kubectl · action    context: prod                 ",
                " ▸ get      list or fetch resources               ",
                "   describe show details                          ",
                "   logs     print container logs                  ",
                "   apply    apply a manifest file                 ",
                " ↑↓ pick · Enter open · q quit                    ",
            ]),
            ("Enter", [
                " kubectl · kind                                    ",
                " ▸ Pod                                          ",
                "   Deployment                                   ",
                "   Service                                      ",
                " ↑↓ pick · Enter open · Esc back                  ",
            ]),
            ("c", [
                " kubectl · review                                  ",
                " kubectl -n prod get Pod my-pod -o wide          ",
                " c: copy · r: run · e: flags · Esc: back          ",
            ]),
        ]),
        kubectl_widget(preset={"action": "get", "kind": "Pod",
                               "name": "my-pod", "namespace": "prod",
                               "output": "wide"}),
    ),
    (
        "screen-helm", "TUI screens", "Helm screen",
        "Manage chart files, templates, and values in one place.",
        """
        ## How to open it

        Pick `Helm chart builder` on the root menu.

        ## Left list

        - `values.yaml`
        - `Chart.yaml`
        - `Release` — release values such as name, namespace, and revision
        - `.tpl` files from `templates/`
        - `+ new .tpl file`
        - One row per queued CRD document

        ## Right pane

        Shows the selected item. For a document, it shows the rendered template
        with the current values, release values, chart metadata, and `.tpl`
        definitions.

        ## Keys

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Select a chart file |
        | `Enter` | Edit or open the selected item |
        | `a` | Open the CRDs area to pick a kind and add it as a template |
        | `n` | Create and open a new `.tpl` file |
        | `d` | Delete a `.tpl` file or template |
        | `g` | Ask for the chart directory, then write the chart |
        | `q` / `Esc` | Back to the root menu |

        ## Chart folder

        The folder starts from `helm_dir` in config (`helm-chart` by default).
        `crdforge` creates the folder the first time you open the Helm screen.

        See the "Helm builder" category for the template editor details.
        """,
        demo("Opening the Helm builder", [
            ("Enter", [
                " crdforge · helm chart   helm-chart              ",
                " ▸ values.yaml                                  ",
                "   Chart.yaml                                   ",
                "   Release                                      ",
                "   + new .tpl file                              ",
                "   Cluster (0)                                  ",
                " ↑↓ select · Enter edit · a add · g write        ",
            ]),
            ("Enter", [
                " edit values.yaml                               ",
                "replicaCount: 1                                  ",
                "image:                                           ",
                "  repository: nginx                              ",
                "  tag: latest                                     ",
                " Ctrl+S: save · Esc: cancel · Tab: indent        ",
            ]),
        ]),
        helm_widget(),
    ),
]

# ===========================================================================
# Browser keys
# ===========================================================================

RAW_PAGES += [
    (
        "key-navigate", "Browser keys", "Move the cursor (↑ ↓ ← →)",
        "Move through tree rows and open or close branches.",
        """
        ## Browser tree

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Move to the row above or below |
        | `→` | Expand the selected object or array, or edit a value |
        | `←` | Collapse the current branch |
        | `Tab` | In render view, focus the render pane for scrolling |
        | `PgUp` / `PgDn` | Scroll the render pane when focused |

        When the text render pane is focused, `↑` / `↓` and `PgUp` / `PgDn`
        scroll the YAML. `Tab` or `Esc` returns to the tree.

        ## Text editors

        | Key | Action |
        | --- | --- |
        | `←` / `→` | Move the cursor |
        | `Home` / `End` | Start or end of the line |
        | `↑` / `↓` | Move between lines in multi-line editors |
        | `Backspace` / `Delete` | Remove one character |

        ## List and map editors

        `↑` / `↓` moves between items. `a`, `e`, and `d` add, edit, or delete
        items.
        """,
        demo("Expanding and collapsing spec", [
            ("↓", [
                " crdforge · Cluster          v: help            ",
                " ▾ metadata                                     ",
                "   name       db                                ",
                " ▸ spec                                         ",
                " ↑↓ move · Enter edit · g gen · q quit          ",
            ]),
            ("→", [
                " crdforge · Cluster          v: help            ",
                " ▾ metadata                                     ",
                "   name       db                                ",
                " ▾ spec                                         ",
                "   ▸ instances  integer                           ",
                "   ▸ imageName  string                            ",
            ]),
            ("←", [
                " crdforge · Cluster          v: help            ",
                " ▾ metadata                                     ",
                "   name       db                                ",
                " ▸ spec                                         ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}}),
    ),
    (
        "key-edit-enter", "Browser keys", "Edit or expand (Enter)",
        "Open the right editor for the selected row.",
        """
        ## What Enter does

        The row type decides which editor opens:

        | Row type | Editor |
        | --- | --- |
        | string, integer, number, quantity | Text input |
        | boolean | Two-item picker: `true` / `false` |
        | enum | Pick-list of allowed values |
        | map | Key/value list editor |
        | array | List editor |
        | object with fields | Expands or collapses the branch |
        | object without fields | Free-form YAML text editor |

        `→` on an object or array expands it and moves to the first child.

        ## Related keys

        - `x` clears the selected value.
        - `d` deletes the selected array item.
        - `Esc` cancels an edit without saving.
        """,
        demo("Editing metadata.name and a boolean", [
            ("Enter", [
                " enter value for metadata.name",
                " db_                                           ",
                " Enter: save · Esc: cancel                     ",
            ]),
            ("Enter", [
                " crdforge · Cluster          v: help            ",
                " ▾ metadata                                     ",
                "   ▸ name       db                              ",
                " ▾ spec                                         ",
                "   ▸ bootstrap  {initdb}                        ",
            ]),
            ("Enter", [
                " select value for spec.bootstrap.initdb.encoding",
                " ▸ UTF8                                        ",
                "   LATIN1                                      ",
                " ↑↓ pick · Enter save · Esc cancel             ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}}, start_expanded=["spec"]),
    ),
    (
        "key-search", "Browser keys", "Search fields (/) and next (n)",
        "Find fields by path or name, and jump through the matches.",
        """
        ## Search in the browser

        Press `/` to open the search line. Type a path or a field name, for
        example `.spec.instances` or `instance`.

        | Key | Action |
        | --- | --- |
        | text | Filter paths and schema fields |
        | `Enter` | Jump to the next match and close the search |
        | `Backspace` / `Delete` | Edit the query |
        | `←` / `→`, `Home` / `End` | Move in the query |
        | `Esc` | Close the search |

        ## Next match

        Press `n` in the browser to jump to the next match of the last search
        without reopening the search line. The search walks the full schema
        when no visible row matches.

        ## Menu search

        `/` on the menu searches kinds, ecosystems, tools, areas, and Helm
        instead. It matches labels, descriptions, API versions, and search
        keywords; inside an ecosystem it searches that ecosystem's kinds only.
        """,
        demo("Searching for instances", [
            ("/", [
                " search: .spec.instances                        ",
                " ↑↓ move · Enter: next match · Esc: close        ",
            ]),
            ("Enter", [
                " crdforge · Cluster          v: help            ",
                " ▾ metadata                                     ",
                "   name       db                                ",
                " ▾ spec                                         ",
                " ▸ instances  integer 3                        ",
                " n: next match · /: search · q: quit            ",
            ]),
            ("n", [
                " crdforge · Cluster          v: help            ",
                " next match: spec.instances                     ",
            ]),
        ]),
        search_widget(),
    ),
    (
        "key-unset", "Browser keys", "Clear a value (x)",
        "Remove the value of the selected field.",
        """
        ## Usage

        Select a row and press `x`. The value is removed from the document.

        ## Details

        - On a scalar row, `x` clears the value.
        - On an object or array row, `x` removes the whole value.
        - The row goes back to its type preview, for example `integer`.
        - The change shows in the live YAML render at once.

        In a text editor, clearing the input and pressing `Enter` also removes
        the value. Empty values are not written to the manifest.
        """,
        demo("Clearing spec.instances", [
            ("x", [
                " crdforge · Cluster          v: yaml            ",
                " spec:                                          ",
                "   instances: 3                                 ",
                "   imageName: ghcr.io/example/postgres:16        ",
            ]),
            ("x", [
                " crdforge · Cluster          v: yaml            ",
                " spec:                                          ",
                "   imageName: ghcr.io/example/postgres:16        ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"},
                  "spec": {"instances": 3}},
            highlight="x"),
    ),
    (
        "key-delete", "Browser keys", "Delete an item (d)",
        "Delete the selected array item or list item.",
        """
        ## Usage

        In the browser, select an expanded array item and press `d`. The item
        is removed and the remaining items keep their order.

        In a list or map editor, select an item and press `d` to remove it.
        The item is gone from the list as soon as you press `d`; `Esc` commits
        the list back to the document.

        ## Difference from x

        - `d` deletes one item inside an array.
        - `x` clears the whole value of the selected row.
        """,
        demo("Deleting an array item", [
            ("d", [
                " crdforge · Cluster          v: yaml            ",
                " spec:                                          ",
                "   bootstrap:                                   ",
                "     initdb:                                    ",
                "       database: app                           ",
                "       owner: app                              ",
            ]),
            ("", [
                " crdforge · Cluster          v: yaml            ",
                " spec:                                          ",
                "   bootstrap:                                   ",
                "     initdb:                                    ",
                "       owner: app                              ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}, "spec": {"bootstrap": {"initdb": {"database": "app", "owner": "app"}}}}),
    ),
    (
        "key-queue", "Browser keys", "Queue a document (o)",
        "Keep the current document and start another one.",
        """
        ## Usage

        Press `o` in the browser. The current document goes to the queue and
        the CRDs area opens so you can pick another ecosystem and kind.

        ## How queued documents work

        - The queue keeps the entered values of each document.
        - On the Generate screen, all documents are written together with
          `---` between them.
        - Multi-document output uses the default name `manifest.yaml`.
        - In Helm mode, `o` stages the document and returns to the Helm screen
          so you can add more templates.

        ## Related

        - `s` switches between queued documents.
        - `crdforge edit multi.yaml` loads every document into the queue.
        """,
        demo("Adding a second document", [
            ("o", [
                " crdforge · Cluster          v: help            ",
                " metadata.name: db  queued                     ",
                " pick an ecosystem and kind                    ",
                " ▸ CloudNativePG  (11 kinds)                   ",
                "   Kubeadm  (9 kinds)                          ",
            ]),
            ("Enter", [
                " crdforge · Deployment      docs: 2            ",
                " ▾ metadata   name: web                         ",
                " ▾ spec       replicas: 3                       ",
                " s: docs (2) · g: generate all · q: quit        ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}}, highlight="o"),
    ),
    (
        "key-docs", "Browser keys", "Pick a queued document (s)",
        "Switch between the documents in the queue.",
        """
        ## Usage

        Press `s` in the browser or on the menu to open the queued-document
        picker. Pick a document with `↑` / `↓` and press `Enter`. `Esc` or `q`
        closes the picker.

        ## When documents are queued

        - You pressed `o` to start another document.
        - You opened a multi-document YAML file with `crdforge edit`.

        ## Notes

        The picker shows each document by kind and name. The current document
        stays in the queue while you edit another one. Generate writes every
        queued document, not only the selected one.
        """,
        demo("Switching documents", [
            ("s", [
                " docs                                           ",
                " ▸ 1  Cluster     db                            ",
                "   2  Deployment  web                           ",
                " ↑↓ pick · Enter open · Esc close               ",
            ]),
            ("Enter", [
                " crdforge · Deployment      docs: 2            ",
                " ▾ metadata   name: web                         ",
                " ▾ spec       replicas: 3                       ",
                " s: docs (2) · g: generate all · q: quit        ",
            ]),
        ]),
        tui(kind="deployment", preset={"metadata": {"name": "web"}, "spec": {"replicas": 3}}, highlight="s"),
    ),
    (
        "key-comments", "Browser keys", "Toggle comments (c)",
        "Show or hide the CRD documentation comments in the output.",
        """
        ## Usage

        Press `c` in the browser to toggle comments. The Generate screen keeps
        `c` free so you can type it in the output file path.

        ## Details

        - The starting state comes from `comments` in config (`true` by
          default).
        - Comments are the wrapped description text from the CRD schema.
        - The wrap width comes from `wrap` in config (default 78).
        - The setting changes the preview, the saved file, and Helm
          templates.

        ## Example

        With comments on:

        ```yaml
        # Number of instances
        instances: 3
        ```

        With comments off:

        ```yaml
        instances: 3
        ```
        """,
        demo("Toggling comments", [
            ("c", [
                " crdforge · Cluster      v: yaml  c: comments ON  ",
                " # Generated by crdforge from the Cluster       ",
                " # custom resource documentation.               ",
                " # Number of instances                          ",
                " instances: 3                                   ",
            ]),
            ("c", [
                " crdforge · Cluster     v: yaml  c: comments OFF ",
                " apiVersion: postgresql.cnpg.io/v1              ",
                " kind: Cluster                                  ",
                " metadata:                                      ",
                "   name: db                                      ",
                " spec:                                          ",
                "   instances: 3                                 ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"},
                  "spec": {"instances": 3}}, highlight="c"),
    ),
    (
        "key-view", "Browser keys", "Right pane views (v and Tab)",
        "Cycle the right pane between help, live YAML, hover help, and hidden.",
        """
        ## Usage

        Press `v` in the browser to cycle the right pane:

        1. **Help** — description and metadata for the selected field.
        2. **Render** — live YAML for the whole document.
        3. **Hover** — short help for the row under the cursor.
        4. **Hidden** — tree only, full width.

        In Render view, press `Tab` to focus the pane. `↑` / `↓`, `PgUp` /
        `PgDn` scroll it. `Tab` or `Esc` returns to the tree. With the render
        focused, `g` opens Generate, `f` toggles layout, and `q` quits.

        ## Help pane contents

        - Field description, wrapped to the pane width.
        - Type, default value, pattern, and required/optional state.
        - The current search hint when a search is active.
        """,
        demo("Cycling the right pane", [
            ("v", [
                " crdforge · Cluster          v: help            ",
                " ┌ spec.instances ─────────────────────────────┐ ",
                " │ Number of instances                          │ ",
                " │ type: integer · required: no                 │ ",
            ]),
            ("v", [
                " crdforge · Cluster          v: yaml            ",
                " apiVersion: postgresql.cnpg.io/v1              ",
                " kind: Cluster                                  ",
                " metadata:                                      ",
                "   name: db                                      ",
                " spec:                                          ",
                "   instances: 3                                 ",
                " Tab: focus render · v: next view               ",
            ]),
            ("Tab", [
                " crdforge · Cluster          render focused    ",
                " apiVersion: postgresql.cnpg.io/v1              ",
                " kind: Cluster                                  ",
                " ↑↓/PgUp/PgDn scroll · Tab/Esc back · g generate ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"},
                  "spec": {"instances": 3}}, highlight="v"),
    ),
    (
        "key-layout", "Browser keys", "Toggle layout (f)",
        "Switch between the wide and centered layout.",
        """
        ## Usage

        Press `f` in the menu, browser, or render pane.

        ## What changes

        - **Wide** — the content uses the full terminal width.
        - **Centered** — the content stays in a centered column on wide
          terminals, so lines are easier to read.

        The layout applies to all screens for the current session. It is not
        saved to config.
        """,
        demo("Toggling the layout", [
            ("f", [
                " crdforge · Cluster          v: help            ",
                " centered column on a wide terminal             ",
                "   ▾ metadata                                   ",
                "     ▸ name     db                              ",
                " f: layout · q: quit                            ",
            ]),
            ("f", [
                " crdforge · Cluster              v: help        ",
                " ▾ metadata                   type: object      ",
                "   ▸ name       db                              ",
                " ▾ spec                                         ",
                " f: layout · q: quit                            ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}}, highlight="f"),
    ),
    (
        "key-generate", "Browser keys", "Generate (g)",
        "Open the Generate screen, or write the chart in Helm mode.",
        """
        ## Normal mode

        Press `g` in the browser to open the Generate screen. The screen shows
        the YAML and the save path. Press `Enter` there to write the file.

        ## Helm mode

        In the Helm browser, `g` opens a prompt for the chart directory. Type
        a name or a full path, then press `Enter` to write the chart. See the
        `helm write chart (g)` page.

        ## Render focus

        `g` also works while the render pane is focused.
        """,
        demo("Opening the Generate screen", [
            ("g", [
                " crdforge · Generate                            ",
                " kind: Cluster                                  ",
                " metadata:                                      ",
                "   name: db                                      ",
                " spec:                                          ",
                "   instances: 3                                 ",
                " path: db.yaml   Enter: write · Esc: back       ",
            ]),
            ("Enter", [
                " crdforge · Done                                ",
                " wrote db.yaml                                  ",
                " r: back to browser · q: quit                   ",
            ]),
        ]),
        tui(screen="generate",
            preset={"metadata": {"name": "db"},
                    "spec": {"instances": 3}}, highlight="g"),
    ),
    (
        "key-quit", "Browser keys", "Quit and go back (q, Esc, Ctrl+C)",
        "Leave a screen, close a popup, or exit the app.",
        """
        ## Keys

        | Key | Where | Action |
        | --- | --- | --- |
        | `q` | root menu, browser | Quit the app |
        | `q` | helm, CLI builder | Back to the menu (CLI Tools list for builders) |
        | `Esc` | any modal | Cancel without saving |
        | `Esc` | browser | Back to the menu |
        | `Esc` | ecosystem kind list | Back to the CRDs area |
        | `Esc` | CRDs area, CLI Tools list | Back to the root menu |
        | `Esc` | root menu | Quit |
        | `Ctrl+C` | anywhere | Quit at once |

        On the Done screen, `r` goes back to the browser and `q` or `Esc`
        quits.
        """,
        demo("Leaving the app", [
            ("Esc", [
                " crdforge — CRDs · Helm · CLI Tools               ",
                " ▸ CRDs  (381 kinds · 34 ecosystems)              ",
                "   Helm chart builder                             ",
                "   CLI Tools  (15 builders · kubectl · ctr · velero…)",
            ]),
            ("q", ["$ "]),
        ]),
        tui(preset={"metadata": {"name": "db"}}, highlight="q"),
    ),
]

# ===========================================================================
# Editors
# ===========================================================================

RAW_PAGES += [
    (
        "editor-text", "Editors", "Text editor",
        "Enter text values, numbers, quantities, and free-form YAML.",
        """
        # What it edits

        String, integer, number, quantity (`int-or-string`), and free-form
        object fields.

        ## Keys

        | Key | Action |
        | --- | --- |
        | `Enter` | Save the value (empty removes the field) |
        | `Esc` | Cancel |
        | `←` / `→`, `Home` / `End` | Move the cursor |
        | `Backspace` / `Delete` | Remove characters |
        | `Tab` | In multi-line mode, save |
        | `↑` / `↓` | Move between lines in multi-line mode |

        ## Multi-line input

        Press `|` in an empty single-line field (string, quantity, or
        free-form) to switch to multi-line mode. `Enter` adds a new line.
        `Tab` saves the whole block. The value is emitted as a `|` block.

        ## Validation

        - Integers must be whole numbers.
        - Numbers accept decimals.
        - Strings with a schema pattern are checked and show the pattern on
          error.
        - Free-form fields must parse as YAML.
        - A value with `{{` is kept as a template and skips validation.

        ## Templates

        Type `{{ .Values.replicas }}` or any `{{ ... }}` in a text field to
        keep a template. Helm mode expands it in previews and output.
        """,
        demo("Typing a value and a multi-line block", [
            ("Enter", [
                " enter value for metadata.name",
                " db_                                           ",
                " Enter: save · Esc: cancel                     ",
            ]),
            ("|", [
                " enter value for spec.initdb.secret",
                " |                                             ",
                " Enter: new line · Tab: save · Esc: discard     ",
            ]),
            ("Tab", [
                " crdforge · Cluster          v: yaml            ",
                "   secret: |                                    ",
                "     user: app                                 ",
                "     password: secret                          ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}}, highlight="Enter"),
    ),
    (
        "editor-enum", "Editors", "Enum and boolean picker",
        "Pick one allowed value from a list, or type a custom value.",
        """
        ## Keys

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Move the selection |
        | `Enter` | Save the selected value |
        | `t` | Type a custom value or template |
        | `Esc` | Cancel |

        ## Booleans

        Boolean fields use the same picker with `true` and `false`. `Enter`
        stores a real boolean in the YAML.
        `t` opens a text editor prefilled with the current string value. Use
        it to enter a template such as `{{ .Values.enabled }}` in a
        Helm-directed document.

        ## Examples

        - `UTF8` / `LATIN1` for an encoding enum.
        - `true` / `false` for a flag.
        - `t` then `{{ .Values.storageClass }}` for a templated enum.
        """,
        demo("Picking an enum value", [
            ("Enter", [
                " select value for spec.bootstrap.initdb.encoding",
                " ▸ UTF8                                        ",
                "   LATIN1                                      ",
                "   SQL_ASCII                                   ",
                " ↑↓ pick · Enter save · t template · Esc cancel",
            ]),
            ("↓", [
                " select value for spec.bootstrap.initdb.encoding",
                "   UTF8                                        ",
                " ▸ LATIN1                                      ",
                "   SQL_ASCII                                   ",
                " ↑↓ pick · Enter save · t template · Esc cancel",
            ]),
            ("Enter", [
                " crdforge · Cluster          v: yaml            ",
                "   encoding: LATIN1                              ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}, "spec": {"bootstrap": {"initdb": {"encoding": "UTF8"}}}}, start_expanded=["spec"]),
    ),
    (
        "editor-list", "Editors", "List and map editor",
        "Add, edit, and delete items in arrays and maps.",
        """
        ## Idle keys

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Select an item |
        | `a` | Add a new item (or key, then value, for a map) |
        | `e` | Edit the selected value |
        | `d` | Delete the selected item |
        | `Esc` | Close and commit the list |

        ## While typing an item

        | Key | Action |
        | --- | --- |
        | `Enter` | Confirm the key or item |
        | `Esc` | Cancel this item |
        | `|` in an empty field | Switch to multi-line |
        | `Tab` in multi-line mode | Save the item to the list |

        The stage line at the bottom shows what is expected next: `enter new
        key`, `enter value`, `enter new item`, or `editing value — empty
        removes`.

        ## Maps

        For maps, the editor asks for the key first, then the value. Editing a
        value to an empty string removes the entry.

        ## Arrays

        Arrays of objects show one expandable branch per item in the browser.
        Arrays of strings or numbers use this list editor.
        """,
        demo("Adding a map entry", [
            ("a", [
                " spec.parameters                           ",
                " enter new key                                ",
                " key_                                         ",
                " Enter: confirm · Esc: cancel                 ",
            ]),
            ("Enter", [
                " spec.parameters                           ",
                " enter value                                  ",
                " value_                                       ",
                " Enter: confirm · Esc: cancel                 ",
            ]),
            ("Enter", [
                " spec.parameters                           ",
                " ▸ max_connections  200                       ",
                " ▸ shared_buffers   512MB                     ",
                " a: add · e: edit · d: delete · Esc: done     ",
            ]),
        ]),
        tui(preset={"metadata": {"name": "db"}, "spec": {"parameters": {"max_connections": "200"}}}, start_expanded=["spec"]),
    ),
    (
        "editor-cel", "Editors", "CEL snippets",
        "Insert Common Expression Language snippets in policy fields.",
        """
        ## Where it appears

        For policy kinds such as `ValidatingAdmissionPolicy` and
        `MutatingAdmissionPolicy`, the `expression` and `messageExpression`
        fields show a CEL hint.

        ## Usage

        Press `Tab` in the text editor to cycle and insert CEL snippets:

        - `object.`
        - `object.metadata.name`
        - `object.metadata.namespace`
        - `object.spec.`
        - `has(object.spec.)`
        - `oldObject.`
        - `request.operation == 'CREATE'`
        - `request.userInfo.username`
        - `variables.`
        - `params.`
        - `size(object.spec.containers)`
        - `object.spec.replicas >= 1`

        Each press adds the next snippet at the cursor. `Enter` saves, `Esc`
        cancels.
        """,
        demo("Inserting a CEL snippet", [
            ("Tab", [
                " enter value for spec.validations[0].expression",
                " object.metadata.name_                        ",
                " Tab: next snippet · Enter: save · Esc: cancel ",
            ]),
            ("Tab", [
                " enter value for spec.validations[0].expression",
                " object.metadata.nameobject.metadata.namespace",
                " Tab: next snippet · Enter: save · Esc: cancel ",
            ]),
        ]),
        None,
    ),
]

# ===========================================================================
# Kubectl builder
# ===========================================================================

RAW_PAGES += [
    (
        "kubectl-wizard", "Kubectl builder", "Wizard steps",
        "From action to reviewed command.",
        """
        ## Steps in order

        1. **Action** — choose what to do.
        2. **Kind** — choose the resource kind (skipped for `apply`).
        3. **Name** — type the resource name (skipped for `apply`).
        4. **Flags** — toggle or edit flags for the action.
        5. **Extra arguments** — extra args, or the exec command.
        6. **Review** — copy or run the command.
        7. **Custom command** — only for `custom`.

        ## Actions

        `get`, `describe`, `logs`, `exec`, `apply`, `delete`, `edit`, `top`,
        `port-forward`, `scale`, `rollout status`, `rollout restart`,
        `rollout history`, `patch`, and `custom`.

        ## Context and warnings

        - The context from `kubectl config current-context` is shown at the top
          when `kubectl` is installed.
        - A warning shows if `kubectl` is not found.
        - Warnings flag a missing name or an empty apply file.

        ## From the editor

        If a manifest was open in the editor, `apply` prefills `-f` with its
        path.
        """,
        demo("Step through a logs command", [
            ("Enter", [
                " kubectl · action    context: prod                 ",
                "   get                                            ",
                "   describe                                       ",
                " ▸ logs     print container logs                  ",
                " ↑↓ pick · Enter open · q quit                    ",
            ]),
            ("Enter", [
                " kubectl · flags                                    ",
                " ▸ -n  namespace        default                   ",
                "   -c  container          (unset)                 ",
                "   -f  follow             false                   ",
                "   --tail                 (unset)                 ",
                " Enter/e toggle/edit · Tab next · Esc back        ",
            ]),
            ("Tab", [
                " kubectl · review                                  ",
                " kubectl -n prod logs Pod my-pod -f              ",
                " c: copy · r: run · e: flags · Esc: back          ",
            ]),
        ]),
        kubectl_widget(focus="flags",
                       preset={"action": "logs", "kind": "Pod",
                               "name": "my-pod", "namespace": "prod"}),
    ),
    (
        "kubectl-keys", "Kubectl builder", "Keys and review",
        "Edit flags, copy the command, or run it.",
        """
        ## Wizard keys

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Move the selection |
        | `Enter` | Pick a step or open a value |
        | `Esc` | Go back a step |
        | `q` | Return to the CLI Tools list |
        | `Tab` | Move to the next step |

        ## Flag list keys

        | Key | Action |
        | --- | --- |
        | `Enter` or `e` | Toggle a flag or edit its value |
        | `d` or `x` | Clear a flag |
        | `Tab` | Move on to extra arguments |

        ## Review screen keys

        | Key | Action |
        | --- | --- |
        | `c` or `Enter` | Copy the command to the clipboard |
        | `r` | Run the command in a shell |
        | `e` | Go back to flags |
        | `Esc` | Go back |
        | `q` | Return to the CLI Tools list |

        ## Copy and run

        - Copy uses the first clipboard tool it finds on your system.
        - If no clipboard tool exists, copy reports an error and you can select
          the command text instead.
        - Run hands the shell off to the command and waits. Press Enter to
          return to the review screen.
        - Quoting is added only when the shell needs it.
        - `-A` removes `-n` from the command.
        """,
        demo("Copying and running the command", [
            ("/", [
                " kubectl · review                                  ",
                " kubectl -n prod get Deployment web -o yaml      ",
                " c: copy · r: run · e: flags · Esc: back          ",
            ]),
            ("c", [
                " copied to clipboard                             ",
                " kubectl -n prod get Deployment web -o yaml      ",
                " c: copy · r: run · e: flags · Esc: back          ",
            ]),
        ]),
        kubectl_widget(focus="review",
                       preset={"action": "get", "kind": "Deployment",
                               "name": "web", "namespace": "prod",
                               "output": "yaml"}),
    ),
    (
        "kubectl-jsonpath", "Kubectl builder", "Output formats and JSONPath",
        "Choose an output format or insert a JSONPath expression.",
        """
        ## Output formats

        The `-o` flag offers:

        - `yaml`
        - `json`
        - `wide`
        - `name`
        - `jsonpath…` — opens the JSONPath helper
        - `custom…` — type any output format

        ## JSONPath helper

        The helper lists common templates and a cheatsheet. Use `↑` / `↓` to
        pick one, then `t` or `Enter` to insert it.

        Templates include names, namespaces, container images, node names,
        conditions, and ready status. The cheatsheet shows range syntax and
        filters.

        ## Example output

        ```sh
        kubectl -n prod get Pod my-pod -o \
          jsonpath='{.items[*].metadata.name}'
        ```

        ## Related flags

        `-A` for all namespaces removes `-n` from the command automatically.
        """,
        demo("Picking a JSONPath output", [
            ("Enter", [
                " output format                                   ",
                " ▸ yaml                                        ",
                "   json                                        ",
                "   wide                                        ",
                "   name                                        ",
                " ▸ jsonpath…                                   ",
                "   custom…                                     ",
            ]),
            ("Enter", [
                " jsonpath helper                                 ",
                " ▸ {.items[*].metadata.name}                    ",
                "   {.items[*].status.phase}                     ",
                "   {range .items[*]}{.metadata.name}…          ",
                " ↑↓ pick · t/Enter insert · Esc back             ",
            ]),
            ("t", [
                " kubectl · review                                  ",
                " kubectl get Pod my-pod -o                    ",
                "   jsonpath='{.items[*].metadata.name}'         ",
                " c: copy · r: run · e: flags · Esc: back          ",
            ]),
        ]),
        kubectl_widget(focus="output",
                       preset={"action": "get", "kind": "Pod",
                               "name": "my-pod", "output": "jsonpath"}),
    ),
]

# ===========================================================================
# CLI Tools
# ===========================================================================

RAW_PAGES += [
    (
        "cli-overview", "CLI Tools", "CLI Tools overview",
        "Build commands for kubectl, cilium, vault, cnpg, argo, longhornctl, velero, ctr, crictl, etcdctl, and helm.",
        """
        ## How to open it

        Pick **CLI Tools** on the root menu, then pick a builder:

        | Tool | Command prefix | What it builds |
        | --- | --- | --- |
        | `kubectl` | `kubectl` | get, describe, logs, exec, apply, delete, and more |
        | `cilium` | `cilium` | status, endpoints, policy, BGP, and Hubble |
        | `vault` | `vault` | status, KV, auth, policies, tokens, operator |
        | `cnpg` | `kubectl cnpg` | CloudNativePG cluster and backup operations |
        | `argo` | `argocd`, `kubectl argo rollouts` | Argo CD apps and Rollouts |
        | `longhorn` | `longhornctl` | Longhorn preflight, replicas, checksum, diagnose |
        | `velero` | `velero` | backups, restores, schedules, locations |
        | `ctr` | `ctr` | containerd namespaces, images, containers, tasks |
        | `crictl` | `crictl` | pod sandboxes, containers, logs, images, exec, stats |
        | `etcdctl` | `etcdctl` | endpoint health, members, keys, leases, snapshots |
        | `helm` | `helm` | repos, install, upgrade, rollback, template, lint |

        ## Shared wizard

        All fifteen builders share the same wizard state machine and renderer:

        1. **Action** — choose what to run.
        2. **Flags** — toggle or edit action-specific flags.
        3. **Extra arguments** — add free-form arguments. The kubectl builder
           also picks a kind and name before the flags.
        4. **Review** — copy or run the assembled command.
        5. **Custom** — the `custom` action skips flags and extra arguments and
           accepts a command tail directly.

        Each tool has a custom action for a free-form command tail. CNPG
        commands become `kubectl cnpg <tail>`, Argo CD commands become
        `argocd <tail>`, and the Argo Rollouts custom action is a tail after
        `kubectl`, for example `argo rollouts status my-roll`.

        ## Keys and warnings

        See the "Kubectl builder" category for the shared wizard keys, flag
        list keys, and review actions. A few per-tool details:

        - Quitting a builder (`q`) returns to the CLI Tools list with that tool
          selected.
        - Required flags are listed as warnings on the review screen, for
          example a missing endpoint ID, Vault path, CNPG backup, or Argo CD
          application name.
        - The review screen warns when the needed binary is missing from
          `PATH`. The builders still assemble and copy commands offline.
        - The kubectl context line is shown for `kubectl`, `cnpg`, and the Argo
          Rollouts actions. Other tools show that they run the local CLI.
        """,
        demo("Opening the CLI Tools list", [
            ("", [
                " crdforge │ CLI Tools                          ",
                " ▸ kubectl command builder  $ kubectl          ",
                "   cilium command builder   $ cilium           ",
                "   vault command builder    $ vault            ",
                "   cnpg command builder     $ kubectl          ",
                "   argo command builder     $ argocd           ",
                " ↑↓ select · Enter open · Esc back · q quit    ",
            ]),
            ("Enter", [
                " crdforge │ cilium command builder · step 1/4  ",
                " ▸ status       show agent and operator status ",
                "   endpoint get show one endpoint by ID         ",
                "   policy trace trace verdicts from src to dst ",
                " ↑↓ pick · Enter open · q CLI Tools            ",
            ]),
        ]),
        None,
    ),
    (
        "cli-cilium", "CLI Tools", "Cilium builder",
        "Build cilium commands for status, policy, BGP, and Hubble.",
        """
        ## Tool scope

        The cilium builder emits `cilium` commands and covers 26 actions:

        - Status and configuration: `status`, `version`, `config view`,
          `encrypt status`, `clustermesh status`, `debuginfo`.
        - Endpoints and services: `endpoint list`, `endpoint get`,
          `endpoint health`, `endpoint events`, `service list`, `service get`.
        - Policy and identities: `policy get`, `policy trace`, `identity list`,
          `identity get`, `ip list`, `node list`.
        - Routing and observability: `bgp peers`, `bgp routes advertised`,
          `hubble status`, `hubble observe`, `hubble enable`, `hubble disable`,
          `monitor`, and `custom`.

        ## Notable flags

        - `status` supports `--verbose`, `--all-addresses`, `--all-health`,
          `--brief`, and `-o`.
        - `endpoint` actions support `-o`; `endpoint list` adds `--labels`,
          and `endpoint events` adds `--follow`.
        - `policy trace` takes required `src` and `dst` positional arguments
          plus `--dport` and `--protocol`.
        - `hubble observe` filters by pod, namespace, protocol, verdict, flow
          type, `--last`, and `--follow`.
        - `-o` accepts `json` or `jsonpath`.

        ## Examples

        ```sh
        cilium status --verbose -o json
        cilium endpoint get 123 -o json
        cilium policy trace 10.0.0.1 10.0.0.2 --dport 80 --protocol tcp
        ```

        ## Notes

        - `cilium` is an optional binary. The builder assembles commands
          without it and warns on review if `cilium` is not on `PATH`.
        - Required flags such as endpoint `id` and policy trace `src`/`dst`
          show review warnings until they are set.
        """,
        demo("Tracing policy between two IPs", [
            ("Enter", [
                " crdforge │ cilium command builder · step 2/4  ",
                " ▸ <src>     source IP, e.g. 10.0.0.1          ",
                "   <dst>     destination IP                     ",
                "   --dport   destination port                   ",
                "   --protocol  tcp, udp, or any                 ",
                " Enter/e edit · Tab next · Esc back             ",
            ]),
            ("Tab", [
                " crdforge │ cilium command builder · step 4/4  ",
                " cilium policy trace 10.0.0.1 10.0.0.2        ",
                "   --dport 80 --protocol tcp                   ",
                " c: copy · r: run · e: flags · Esc: back       ",
            ]),
        ]),
        None,
    ),
    (
        "cli-vault", "CLI Tools", "Vault builder",
        "Build vault commands for status, KV, auth, policy, and operator.",
        """
        ## Tool scope

        The vault builder emits `vault` commands and covers 34 actions:

        - Server: `status`, `login`, `server`, `operator init`,
          `operator unseal`, `operator seal`, `operator step-down`.
        - KV secrets: `kv get`, `kv put`, `kv patch`, `kv delete`, `kv list`,
          `kv metadata get`, `kv rollback`, `kv enable-versioning`.
        - Engines and auth: `secrets list`, `secrets enable`,
          `secrets disable`, `secrets tune`, `auth list`, `auth enable`,
          `auth disable`.
        - Access: `policy list`, `policy read`, `policy write`,
          `policy delete`, `token create`, `token lookup`, `token revoke`.
        - Generic paths: `read`, `write`, `delete`, `list`, and `custom`.

        ## Common flags

        Most actions accept `-address`, `-namespace`, `-tls-skip-verify`, and
        `-format`. Those flags use `-flag=value` syntax. Required positional
        fields include KV paths, `key=value…` pairs for `kv put` and `kv patch`,
        `version` for `kv rollback`, policy names and files, and engine types.

        ## Examples

        ```sh
        vault status -tls-skip-verify
        vault kv get secret/app -field=password
        vault kv put secret/app user=alice password=secret
        vault kv rollback secret/app -version=2
        ```

        ## Notes

        - Required fields show warnings on review, such as
          `path is required — Vault secret path` or
          `key=value… is required — key=value pairs to write`.
        - `vault` is optional. The builder copies commands without it and
          warns on review if `vault` is missing from `PATH`.
        """,
        demo("Reading a KV secret", [
            ("Enter", [
                " crdforge │ vault command builder · step 2/4 ",
                " ▸ <path>   Vault secret path, e.g. secret/app",
                "   -mount   KV mount (default: secret)         ",
                "   -field   only print this field              ",
                "   -format  table, json, yaml, or raw          ",
                " Enter/e edit · Tab next · Esc back             ",
            ]),
            ("Tab", [
                " crdforge │ vault command builder · step 4/4  ",
                " vault kv get secret/app -format=json          ",
                "   -field=password                              ",
                " c: copy · r: run · e: flags · Esc: back       ",
            ]),
        ]),
        None,
    ),
    (
        "cli-cnpg", "CLI Tools", "CloudNativePG builder (cnpg)",
        "Build kubectl cnpg plugin commands for PostgreSQL clusters.",
        """
        ## Tool scope

        The cnpg builder emits `kubectl cnpg …` commands through the
        CloudNativePG plugin and covers 19 actions: `status`, `install`,
        `uninstall`, `backup`, `restore`, `restart`, `reload`, `hibernate`,
        `unhibernate`, `promote`, `destroy`, `logs`, `psql`, `pgbench`,
        `report`, `maintenance set`, `maintenance unset`, `certificate`, and
        `custom`.

        ## Notable flags

        - Cluster actions take a required `<cluster>` positional argument and
          accept `-n` for the namespace.
        - `status` adds `-v` and `-t` (tree view).
        - `backup` takes `--name` and `--method`; `restore` requires both the
          cluster and `--backup`.
        - `logs` adds `-c`, `-f`, and `--tail`; `psql` adds `-d` and `-U`.
        - `pgbench` adds `--name`, `--database`, `--client`, `--jobs`, and
          `--time`.
        - `maintenance set` adds `--phase`, `--reason`, and `--force`;
          `certificate` adds `--name` and `--output`.

        ## Examples

        ```sh
        kubectl cnpg status pg-main -n prod -t
        kubectl cnpg restore pg-main --backup nightly
        kubectl cnpg backup pg-main --name nightly --method barmanObjectStore
        ```

        The `custom` action becomes `kubectl cnpg <tail>`, for example
        `kubectl cnpg status pg-main`.

        ## Notes

        - Run commands need both `kubectl` and the CloudNativePG `cnpg`
          plugin. The review screen shows the kubectl context.
        - The builder copies commands without the plugin installed and warns
          when `kubectl` is missing from `PATH`.
        """,
        demo("Checking a cluster status", [
            ("Enter", [
                " crdforge │ cnpg command builder · step 2/4  ",
                " ▸ -n        namespace                        ",
                "   -v        verbose output                   ",
                "   <cluster> cluster name                     ",
                "   -t        tree view                         ",
                " Enter/e edit · Tab next · Esc back             ",
            ]),
            ("Tab", [
                " crdforge │ cnpg command builder · step 4/4  ",
                " kubectl cnpg status pg-main -n prod -t        ",
                " c: copy · r: run · e: flags · Esc: back       ",
            ]),
        ]),
        None,
    ),
    (
        "cli-argo", "CLI Tools", "Argo builder (Argo CD + Rollouts)",
        "Build argocd and kubectl argo rollouts commands.",
        """
        ## Tool scope

        The argo builder covers two CLIs and picks the binary per action:

        - **Argo CD** uses `argocd`: `version`, `login`, `logout`, `context`,
          `app list/get/diff/sync/wait/delete/rollback/history/logs/terminate-op/create`,
          `cluster list/add/rm`, `repo list/add/rm`, `proj list/create`, and
          `custom_argocd`.
        - **Argo Rollouts** uses `kubectl argo rollouts`: `list`, `get`,
          `status`, `promote`, `abort`, `retry`, `undo`, `restart`,
          `set image`, `dashboard`, `version`, and `custom_rollouts`.

        ## Notable flags

        - Argo CD actions accept `--grpc-web`; `app list` and cluster/repo/
          project list add `-o`, filters, `--project`, `--selector`, and
          `--repo`.
        - `app sync` adds `--revision`, `--prune`, `--dry-run`, `--force`,
          `--async`, `--timeout`, `--resource`, and `--app-namespace`.
        - Rollouts actions accept `-n` and `-A` (where supported), plus
          `--watch`, `--timeout`, `--full`, `--restart`, `--to-revision`, and
          container image pairs for `set image`.
        - Required fields include `server` for `login`, `app` and `--repo` for
          `app create`, `revision` for `app rollback`, `rollout` for Rollouts
          actions, and `container=image` for `set image`.

        ## Examples

        ```sh
        argocd app sync myapp --prune
        kubectl argo rollouts promote my-roll --full
        kubectl argo rollouts set image my-roll web=nginx:1.25
        ```

        Custom tails: `custom_argocd` emits `argocd <tail>` and
        `custom_rollouts` emits `kubectl <tail>`, for example
        `kubectl argo rollouts status my-roll`.

        ## Notes

        - Argo CD commands show the local CLI message and need `argocd` to run.
        - Rollouts commands show the kubectl context and need `kubectl` plus the
          Argo Rollouts plugin to run.
        - Required fields appear as review warnings until they are set.
        """,
        demo("Promoting a rollout", [
            ("Enter", [
                " crdforge │ argo command builder · step 2/4  ",
                " ▸ -n         namespace                        ",
                "   <rollout>  rollout name                     ",
                "   --full     promote all canary steps         ",
                " Enter/e edit · Tab next · Esc back             ",
            ]),
            ("Tab", [
                " crdforge │ argo command builder · step 4/4  ",
                " kubectl argo rollouts promote my-roll --full  ",
                " c: copy · r: run · e: flags · Esc: back       ",
            ]),
        ]),
        None,
    ),
]

# ===========================================================================
# Helm builder
# ===========================================================================

RAW_PAGES += [
    (
        "helm-overview", "Helm builder", "Helm builder overview",
        "Turn CRD documents into a Helm chart with templates and values.",
        """
        ## Flow

        1. Open **Helm chart builder** from the root menu.
        2. Edit `values.yaml` with your defaults (`Enter`, then `Ctrl+S`).
        3. Press `a` to open the CRDs area, pick an ecosystem and kind, and
           press `o` in the browser to stage the document and return to the
           chart. `Esc` or `b` in the Helm browser also stages and returns.
        4. Optionally open a document and press `t` to edit its raw template.
        5. Press `g`, type the chart directory, and press `Enter` to write.

        ## Chart folder

        The folder starts from `helm_dir` in config (`helm-chart` by default).
        The chart gets the standard Helm scaffold:

        ```text
        Chart.yaml
        values.yaml
        .helmignore
        charts/
        templates/
          NOTES.txt
          _helpers.tpl
          tests/test-connection.yaml
          <kind>-<index>.yaml   (one per document)
        ```

        ## Template engine

        The built-in preview renderer supports `.Values`, `.Release`, `.Chart`,
        variables, `if`/`else`/`with`/`range`, `define`/`include`/`template`,
        pipelines, and common Helm functions. See the render page.
        """,
        demo("The Helm builder flow", [
            ("", [
                " crdforge · helm chart   helm-chart              ",
                " ▸ values.yaml                                  ",
                "   Chart.yaml                                   ",
                "   Release                                      ",
                "   + new .tpl file                              ",
                "   Cluster (0)                                  ",
                " ↑↓ select · Enter edit · a add · g write        ",
            ]),
            ("g", [
                " Helm chart directory                            ",
                " my-chart_                                      ",
                " base helm_dir: helm-chart                       ",
                " Enter: generate the chart · Esc: cancel         ",
            ]),
            ("Enter", [
                " helm chart written to helm-chart/my-chart       ",
                " templates/cluster-0.yaml                       ",
                " Chart.yaml  values.yaml  .helmignore             ",
                " templates/NOTES.txt  templates/_helpers.tpl     ",
            ]),
        ]),
        helm_widget(),
    ),
    (
        "helm-raw", "Helm builder", "Raw template editor (t)",
        "Edit the Helm template for the current document by hand.",
        """
        ## Usage

        In the Helm browser, press `t`. The current document opens as a Go
        template. The saved text overrides the generated YAML for preview and
        chart output.

        ## Modal keys

        | Key | Action |
        | --- | --- |
        | `Ctrl+S` | Save the template |
        | `Esc` | Cancel |
        | `Tab` | Insert `indent` spaces |
        | `Enter` | New line, auto-indent after `:` |
        | `↑` / `↓` | Move between lines |
        | `Backspace` / `Delete` | Edit text |

        ## Example template

        ```yaml
        apiVersion: v1
        kind: ConfigMap
        metadata:
          name: {{ .Release.Name }}-config
        data:
          replicas: {{ .Values.replicas | quote }}
        ```

        The modal shows up to three lines of the rendered result under the
        input. Autocomplete opens inside `{{ ... }}`.
        """,
        demo("Editing a raw template", [
            ("t", [
                " edit raw template: Cluster (postgresql.cnpg.io/v1)",
                "apiVersion: postgresql.cnpg.io/v1                 ",
                "kind: Cluster                                     ",
                "metadata:                                         ",
                "  name: {{ .Release.Name }}                       ",
                "spec:                                             ",
                "  instances: {{ .Values.instances }}              ",
                " Ctrl+S: save · Esc: cancel · Tab: indent         ",
            ]),
            ("Ctrl+S", [
                " crdforge · Cluster          v: yaml            ",
                " apiVersion: postgresql.cnpg.io/v1              ",
                " metadata:                                      ",
                "   name: my-release                              ",
                " spec:                                          ",
                "   instances: 3                                 ",
            ]),
        ]),
        helm_widget(
            template="apiVersion: postgresql.cnpg.io/v1\nkind: Cluster\nmetadata:\n  name: {{ .Release.Name }}\nspec:\n  instances: {{ .Values.instances }}\n",
            values="instances: 3\n", focus="template"),
    ),
    (
        "helm-files", "Helm builder", "Values, Chart, Release (H C R)",
        "Edit chart defaults, chart metadata, and release values.",
        """
        ## Keys

        | Key | Where | Opens |
        | --- | --- | --- |
        | `H` | Helm browser | `values.yaml` |
        | `C` | Helm browser | `Chart.yaml` |
        | `R` | Helm browser | the `Release` values |
        | `Enter` | Helm screen | the selected item |

        All three open the same template modal: `Ctrl+S` saves, `Esc` cancels,
        `Tab` indents, `Enter` adds an auto-indented new line.

        ## values.yaml

        Default values for your templates. Autocomplete reads this file, so
        keys here appear as `.Values.*` suggestions in every template.

        ## Chart.yaml

        Chart metadata such as `name`, `version`, and `appVersion`.

        ## Release

        Release values shown in the preview: `Name`, `Namespace`, `Revision`,
        `IsInstall`, `IsUpgrade`, and chart fields. Example:

        ```yaml
        Name: my-release
        Namespace: default
        ```

        In templates use `{{ .Release.Name }}`, `{{ .Chart.Name }}`, and so on.
        """,
        demo("Editing values and release values", [
            ("H", [
                " edit values.yaml                                ",
                "instances: 3                                     ",
                "imageName: ghcr.io/cloudnative-pg/postgresql:16   ",
                " Ctrl+S: save · Esc: cancel · Tab: indent         ",
            ]),
            ("R", [
                " edit Release                                    ",
                "Name: my-release                                 ",
                "Namespace: default                               ",
                "IsInstall: true                                  ",
                " Ctrl+S: save · Esc: cancel · Tab: indent         ",
            ]),
        ]),
        helm_widget(
            template="metadata:\n  name: {{ .Release.Name }}-db\n  namespace: {{ .Release.Namespace }}\n",
            values="instances: 3\nimageName: ghcr.io/cloudnative-pg/postgresql:16\n",
            focus="values"),
    ),
    (
        "helm-views", "Helm builder", "Cycle chart views ([ ])",
        "Step through the values, chart, and release editors from the browser.",
        """
        ## Usage

        In the Helm browser, press `]` to move forward and `[` to move back.
        The cycle opens the matching editor:

        1. `values.yaml`
        2. `Chart.yaml`
        3. `Release`
        4. Back to the browser

        Closing the editor keeps you in the browser.

        ## Notes

        These keys work only in the browser while Helm mode is on. On the Helm
        screen, select the file and press `Enter` instead.
        """,
        demo("Cycling to values.yaml", [
            ("]", [
                " edit values.yaml                                ",
                "instances: 3                                     ",
                " Ctrl+S: save · Esc: cancel · Tab: indent         ",
            ]),
            ("]", [
                " edit Chart.yaml                                 ",
                "apiVersion: v2                                    ",
                "name: crdforge-chart                              ",
                " Ctrl+S: save · Esc: cancel · Tab: indent         ",
            ]),
        ]),
        helm_widget(focus="values"),
    ),
    (
        "helm-add", "Helm builder", "Add, create, delete (a n d)",
        "Add CRD templates, create .tpl files, and remove items.",
        """
        ## Keys on the Helm screen

        | Key | Action |
        | --- | --- |
        | `a` | Open the CRDs area to pick a kind and add it as a template |
        | `n` | Create and open a new `.tpl` file |
        | `d` | Delete the selected `.tpl` file or document template |
        | `Enter` | Edit or open the selected item |

        ## Adding a CRD template

        Press `a`, pick an ecosystem and kind, and fill in fields. Press `o`
        to stage the document and return to the chart; `Esc` or `b` in the
        Helm browser also stages and returns. Repeat for more templates.

        ## New .tpl files

        `n` creates `_helpers.tpl`, or `tpl-1.tpl` and so on when the name is
        taken. Helper templates use `define` and `include`.

        ## Deleting

        `d` removes the selected `.tpl` file or queued document template. It
        does not delete files on disk.
        """,
        demo("Adding and deleting a template", [
            ("a", [
                " pick a kind — press o in the browser to add it to the chart",
                " ▸ CloudNativePG  (11 kinds)                   ",
                "   Kubeadm  (9 kinds)                          ",
                " ↑↓ pick · Enter open · Esc back               ",
            ]),
            ("o", [
                " crdforge · helm chart   docs: 1                 ",
                " ▸ values.yaml                                  ",
                "   Chart.yaml                                   ",
                "   Release                                      ",
                "   + new .tpl file                              ",
                "   Cluster (0)                                  ",
            ]),
            ("d", [
                " crdforge · helm chart   deleted template         ",
                " ▸ values.yaml                                  ",
                "   Chart.yaml                                   ",
                "   Release                                      ",
                "   + new .tpl file                              ",
            ]),
        ]),
        helm_widget(),
    ),
    (
        "helm-write", "Helm builder", "Write the chart (g)",
        "Ask for the chart directory and write the full chart.",
        """
        ## Usage

        Press `g` on the Helm screen or in the Helm browser. A prompt asks for
        the chart directory.

        | Input | Result with `helm_dir = "."` |
        | --- | --- |
        | `my-chart` | `./my-chart/` |
        | `my-chart/` | `./my-chart/` (trailing slash ignored) |
        | `/tmp/my-chart` | `/tmp/my-chart/` |
        | empty | uses `helm_dir` from config |

        With `helm_dir = "helm-chart"` (default), `my-chart` writes to
        `helm-chart/my-chart/`. `~` is expanded.

        Press `Enter` to write, `Esc` to cancel.

        ## What is written

        - The standard Helm scaffold, without overwriting existing files.
        - `Chart.yaml` (chart name follows the target folder if it was still
          `crdforge-chart`).
        - `values.yaml`.
        - Every `.tpl` file into `templates/`.
        - One template per document: `templates/<kind>-<index>.yaml`.

        A raw template edited with `t` is written instead of the generated
        YAML for that document.
        """,
        demo("Writing the chart to a chosen folder", [
            ("g", [
                " Helm chart directory                            ",
                " demo_                                          ",
                " base helm_dir: .                                ",
                " Enter: generate the chart · Esc: cancel         ",
            ]),
            ("Enter", [
                " helm chart written to demo                      ",
                " Chart.yaml  values.yaml  .helmignore             ",
                " templates/cluster-0.yaml                       ",
                " templates/NOTES.txt  templates/_helpers.tpl     ",
                " templates/tests/test-connection.yaml            ",
            ]),
        ]),
        helm_widget(),
    ),
    (
        "helm-autocomplete", "Helm builder", "Template and annotation autocomplete (Ctrl+Space)",
        "Get suggestions inside {{ ... }}, in annotations: blocks, and with Ctrl+Space.",
        """
        ## Usage

        Type inside `{{ ... }}` in a template modal. Suggestions open after a
        token, pipe, parenthesis, or `{{-`.

        In `values.yaml` and raw templates, type an `annotations:` or `labels:`
        block. Suggestions open automatically under that key and after each
        annotation key for its values. Any custom key or value is still allowed.

        Press `Ctrl+Space` in a Helm values or template editor to show
        annotation suggestions yourself at any time. In the terminal you can
        also send Ctrl+@ (NUL) for the same key.

        | Key | Action |
        | --- | --- |
        | `↑` / `↓` | Move through suggestions |
        | `Tab` | Accept the selected suggestion |
        | `Ctrl+Space` | Show annotation suggestions / templates now |

        ## What is suggested

        - Variables in scope (`$var := ...`) first, plus their keys.
        - Context keys inside `with` and `range` blocks.
        - Keys from `values.yaml` as `.Values.*`.
        - `.Release.*` and `.Chart.*` values.
        - Functions such as `quote`, `upper`, `default`, `toYaml`, `nindent`.
        - `if`, `with`, `range`, and inside an open block, `end` and `else`.
        - Annotation keys under `annotations:`: Argo CD, Helm, cert-manager,
          ingress controllers, Kubernetes keys, and more.
        - Annotation values after a known key, such as `sync-wave` (`-5`, `-1`,
          `0`, `1`, `5`) or `pod-security.kubernetes.io/enforce` (`privileged`,
          `baseline`, `restricted`).
        - Label keys under `labels:` such as `app.kubernetes.io/component`.

        Field inputs in the CRD browser use the `with`/`range`/`$var` block that
        encloses the field in the raw template, so its items come first and
        `.Values` and other root names stay available.

        ## Examples

        ```yaml
        replicas: {{ .Val<Tab> }}
        ```

        Accepting `.Values.replicas` gives `{{ .Values.replicas }}`.

        ```yaml
        ingress:
          metadata:
            name: something
            annotations:
              argocd.argoproj.io/sync-wave: <Tab>
        ```

        The key step suggests annotations. The value step suggests `-1`, `0`,
        and other common values.
        """,
        demo("Accepting a .Values suggestion", [
            ("Tab", [
                " edit raw template: Cluster                     ",
                "  instances: {{ .Val                           ",
                " ▸ .Values.instances                           ",
                "   .Values.imageName                           ",
                " ↑↓ pick · Tab accept · Esc cancel             ",
            ]),
            ("Tab", [
                "  instances: {{ .Values.instances }}            ",
                " rendered: instances: 3                        ",
            ]),
        ]),
        helm_widget(
            template="spec:\n  instances: {{ .Values.instances }}\n",
            values="instances: 3\nimageName: ghcr.io/cloudnative-pg/postgresql:16\n",
            focus="template"),
    ),
    (
        "helm-blocks", "Helm builder", "Auto-close template blocks",
        "Automatic {{ end }} when you open if, with, range, define, or block.",
        """
        ## Behavior

        When you type a block opener such as `if .Values.enabled`, crdforge
        adds a matching `{{ end }}` for you. It does not add an extra leading
        space or a second end.

        In a multi-line editor the end starts on the next line and the footer
        asks for its line. Type a line number or use `↑`/`↓` to move the end.
        The end line pushes the rest of the text down. Press `Enter` to place
        it and `Esc` to keep the current line. This keeps an `if` inside a
        large YAML near its block instead of at the end of the file.

        If you delete the opener, the auto-added end is removed too.

        ## Line numbers

        Press `F2` in a multi-line editor to toggle line numbers. The starting
        state comes from `line_numbers` in `config.toml` (default `true`).

        ## Openers

        `if`, `with`, `range`, `define`, and `block`.

        ## Example

        ```gotemplate
        {{- if .Values.enabled }}
        replicas: {{ .Values.replicas }}
        {{- end }}
        ```

        ## Related

        - Comments use `{{/* ... */}}`.
        - Trim markers use `{{-` and `-}}`.
        - `end` and `else` appear first in autocomplete inside an open block.
        """,
        demo("Typing an if block", [
            ("Enter", [
                " edit raw template: Cluster                     ",
                "{{- if .Values.enabled }}                       ",
                "{{ end }}                                       ",
                " Ctrl+S: save · Esc: cancel · Tab: indent         ",
            ]),
            ("Enter", [
                " edit raw template: Cluster                     ",
                "1 │ {{- if .Values.enabled }}                   ",
                "2 │ {{- end }}                                  ",
                "end line [2/2] · ↑↓ move · type line · Enter   ",
            ]),
            ("Enter", [
                " edit raw template: Cluster                     ",
                "1 │ {{- if .Values.enabled }}                   ",
                "2 │ replicas: {{ .Values.replicas }}            ",
                "3 │ {{- end }}                                  ",
            ]),
        ]),
        helm_widget(
            template='{{- if .Values.enabled }}\nreplicas: {{ .Values.replicas }}\n{{ end }}',
            values="enabled: true\nreplicas: 3\n", focus="template"),
    ),
    (
        "helm-render", "Helm builder", "Live preview and template engine",
        "Watch templates render with the current values, release, and chart.",
        """
        ## Live preview

        The right pane shows the rendered selected item. For a document it
        renders with:

        - `.Values` from `values.yaml`
        - `.Release` from the Release editor
        - `.Chart` from `Chart.yaml`
        - `.tpl` definitions from `templates/`

        The template modal also shows up to three rendered lines under the
        input.

        ## Supported template features

        | Feature | Examples |
        | --- | --- |
        | Paths | `.Values.x`, `.Release.Name`, `.Chart.Name`, nested paths |
        | Variables | `$x := ...`, `$x = ...`, `$` |
        | Control flow | `if`, `else`, `else if`, `with`, `range`, `end` |
        | Definitions | `define`, `include`, `template` |
        | Syntax | pipelines, parentheses, trim markers, comments |

        ## Functions

        `quote`, `upper`, `lower`, `trim`, `default`, `required`, `toYaml`,
        `indent`, `nindent`, `printf`, `len`, `not`, `eq`, `ne`, `and`, `or`,
        `tpl`.

        > The renderer is a small subset of Go templates. Unsupported tags are
        left as-is in the preview.
        """,
        demo("Rendering a template with values", [
            ("Ctrl+S", [
                " crdforge · helm chart   preview               ",
                " apiVersion: postgresql.cnpg.io/v1              ",
                " kind: Cluster                                  ",
                " metadata:                                      ",
                "   name: my-release                              ",
                " spec:                                          ",
                "   instances: 3                                 ",
                " image pulled from .Values.imageName            ",
            ]),
            ("", [
                " values.yaml changed: instances = 5             ",
                " preview updates live:                           ",
                "   instances: 5                                 ",
                " name: my-release (from Release.Name)            ",
            ]),
        ]),
        helm_widget(
            template="apiVersion: postgresql.cnpg.io/v1\nkind: Cluster\nmetadata:\n  name: {{ .Release.Name }}-db\nspec:\n  instances: {{ .Values.instances }}\n  imageName: {{ .Values.imageName | default \"postgres:16\" }}\n",
            values="instances: 3\nimageName: ghcr.io/cloudnative-pg/postgresql:16\n",
            focus="template"),
    ),
]

# ===========================================================================
# Configuration
# ===========================================================================

RAW_PAGES += [
    (
        "config-overview", "Configuration", "Configuration overview",
        "How config.toml works and where it lives.",
        """
        # File location

        ```text
        ~/.config/crdforge/config.toml
        ```

        Every user has their own file. Set `CRDFORGE_CONFIG` to test with
        another path.

        ## Commands

        ```sh
        crdforge config        # show path and effective TOML
        crdforge config edit   # create and open the file, then validate
        ```

        ## Keys

        | Key | Default | Meaning |
        | --- | --- | --- |
        | `indent` | `2` | Spaces per indentation level |
        | `save_dir` | `"."` | Folder for generated manifests |
        | `helm_dir` | `"helm-chart"` | Folder or name for the Helm chart |
        | `comments` | `true` | Include documentation comments |
        | `line_numbers` | `true` | Show line numbers in the TUI and web editors (toggle with `F2` or the web **Lines** button) |
        | `wrap` | `78` | Wrap width for comment text |
        | `refresh_dir` | `"src/bundled"` | Output folder for `crdforge refresh` |
        | `web_port` | `8999` | Port for `crdforge doc --web` |
        | `kube_context` | `""` | Default kubeconfig context (`""` = current context) |
        | `helm_namespace` | `"default"` | Namespace for helm apply when the release has none |
        | `log_tail` | `200` | Log lines fetched per pod by the log reader |
        | `server_dry_run` | `true` | Run a server-side dry-run before apply; press `A` again to apply |
        | `backup_dir` | `"backups"` | Folder for backup archives (manifests, charts, node configs, diagrams) |
        | `diagram_dir` | `"diagrams"` | Folder for saved deployment diagrams (`.png` and `.mmd`) |
        | `history_size` | `200` | Number of CLI commands kept in the command history |
        | `image_mirrors` | `["registry.aliyuncs.com/google_containers"]` | Ordered mirror list for the image puller |
        | `image_pull_images` | kubeadm images + metrics-server | Images to pull and re-tag |
        | `image_namespace` | `"k8s.io"` | containerd namespace for image pulls and tags |
        | `image_source_registry` | `"registry.k8s.io"` | Registry used for short image names |
        | `image_registry_credentials` | `[]` | Mirror logins as `registry=user:password` |
        | `image_pull_nodes` | `[]` | Nodes for per-node pulls over SSH |
        | `image_pin_digest` | `false` | Also tag pulled images by digest when ctr reports one |
        | `plugin_dir` | `"plugins"` | Local folder for plugin action files |
        | `profile_dir` | `"profiles"` | Local folder for config profiles |
        | `report_dir` | `"reports"` | Folder for exported cluster reports |
        | `changelog_size` | `200` | Number of entries kept in the local apply change log |
        | `wait_timeout` | `60` | Seconds to wait for resources to become Ready |
        | `default_namespace` | `""` | Namespace filled into new namespaced objects |
        | `editor` | `""` | Command for the external editor (`""` = VISUAL/EDITOR) |
        | `auto_wait_ready` | `false` | Open Wait for ready after a successful apply |
        | `drift_dir` | `""` | Folder for drift view (`""` = save_dir) |
        | `command_timeout` | `30` | Default timeout in seconds for kubectl and helm |
        | `notify_webhook` | `""` | Webhook URL for failure notices |
        | `backup_keep` | `20` | Number of backup archives to keep |
        | `redact_on_export` | `true` | Mask Secret values in exports and reports |
        | `kubeconfig` | `""` | Path to a non-default kubeconfig file |
        | `argocd_repo_url` | `""` | Default Git repo URL for Argo CD export |
        | `argocd_project` | `"default"` | Default Argo CD project |
        | `argocd_path` | `"."` | Default Git path for Argo CD export |
        | `role` | `""` | Preset startup role (`all`, `cluster_admin`, `sre`, `devops`, `developer`; `""` asks) |
        | `users_db` | `""` | SQLite user database path (`""` = users.db beside config.toml) |
        | `users_home` | `""` | Base folder for private per-user homes |
        | `auth_required` | `false` | Require web login for editor and config pages |
        | `storage_endpoint` | `""` | S3-compatible object storage endpoint URL |
        | `storage_region` | `""` | Object storage region |
        | `storage_bucket` | `""` | Default bucket or container |
        | `storage_prefix` | `""` | Default key prefix inside the bucket |
        | `storage_access_key` | `""` | Object storage access key ID |
        | `storage_secret_key` | `""` | Object storage secret key |
        | `storage_tool` | `""` | Storage CLI: `aws`, `mc`, `rclone`, `gsutil`, `azcopy` (`""` = auto) |
        | `git_repo_url` | `""` | Git repository URL for versioning |
        | `git_remote_name` | `"origin"` | Git remote name |
        | `git_branch` | `""` | Git branch for commit/push |
        | `git_username` | `""` | Git HTTPS username |
        | `git_token` | `""` | Git HTTPS token or password |
        | `git_author_name` | `""` | Git commit author name |
        | `git_author_email` | `""` | Git commit author email |
        | `git_ssh_key_file` | `""` | Private SSH key path for Git |
        | `git_auto_commit` | `false` | Commit and push after upload/save |

        ## Validation rules

        - Wrong types and empty strings fall back to the default.
        - Integers outside the allowed range are clamped.
        - Unknown keys are ignored.
        - Invalid TOML never blocks the app: it starts with defaults and
          `crdforge config` shows the error.
        """,
        demo("Viewing and editing the config", [
            ("$ ", [
                "$ crdforge config",
                "# config file: ~/.config/crdforge/config.toml",
                "indent = 2",
                "save_dir = \".\"",
                "helm_dir = \"helm-chart\"",
                "comments = true",
                "line_numbers = true",
                "web_port = 8999",
                "kube_context = \"\"",
                "helm_namespace = \"default\"",
                "log_tail = 200",
                "server_dry_run = true",
                "backup_dir = \"backups\"",
                "diagram_dir = \"diagrams\"",
                "history_size = 200",
                "image_mirrors = [\"registry.aliyuncs.com/google_containers\"]",
                "image_namespace = \"k8s.io\"",
                "image_source_registry = \"registry.k8s.io\"",
            ]),
            ("$ ", [
                "$ crdforge config edit",
                "saved ~/.config/crdforge/config.toml",
            ]),
        ]),
        config_widget(),
    ),
    (
        "opt-indent", "Configuration", "indent",
        "Spaces per indentation level for YAML, Tab, and auto-indent.",
        """
        ## Format

        ```toml
        indent = 2
        ```

        - Type: integer, 1 to 16.
        - Default: `2`.
        - Out-of-range values are clamped.

        ## Where it is used

        - YAML output indentation from the emitter.
        - `Tab` in template modals, list editors, and multi-line editors.
        - Auto-indent after a line that ends with `:`.
        - CEL and text modal Tab indentation where enabled.

        ## Example

        With `indent = 4`:

        ```yaml
        metadata:
            name: db
        spec:
            instances: 3
        ```

        With the default `indent = 2`:

        ```yaml
        metadata:
          name: db
        spec:
          instances: 3
        ```
        """,
        demo("Setting indent to 4", [
            ("$ ", [
                "$ crdforge config edit",
                "# change indent = 4",
                "saved ~/.config/crdforge/config.toml",
            ]),
            ("", [
                " generated YAML now indents by 4:              ",
                " metadata:                                      ",
                "     name: db                                   ",
                " spec:                                          ",
                "     instances: 3                               ",
            ]),
        ]),
        config_widget("indent"),
    ),
    (
        "opt-save-dir", "Configuration", "save_dir",
        "Folder for generated manifest files.",
        """
        ## Format

        ```toml
        save_dir = "."
        ```

        - Type: string.
        - Default: `"."` (current directory).

        ## How paths are built

        The default file name is joined to `save_dir` with `os.path.normpath`:

        | `save_dir` | `metadata.name` | Path |
        | --- | --- | --- |
        | `.` | `db` | `db.yaml` |
        | `out` | `db` | `out/db.yaml` |
        | `out` | *(unset)* | `out/KIND.yaml` |
        | `out` | multi-document | `out/manifest.yaml` |

        You can still edit the path on the Generate screen before you press
        `Enter`.

        ## Note

        Files opened with `crdforge edit` keep their original path; `save_dir`
        does not change them. The folder is not created for you; make it first.
        """,
        demo("Saving into an out folder", [
            ("$ ", [
                "$ crdforge config edit",
                "save_dir = \"out\"",
            ]),
            ("", [
                " crdforge · Generate                            ",
                " path: out/db.yaml                              ",
                " Enter: write · Esc: back · ↑↓: scroll preview ",
            ]),
            ("Enter", [
                " wrote out/db.yaml                              ",
            ]),
        ]),
        config_widget("save_dir"),
    ),
    (
        "opt-helm-dir", "Configuration", "helm_dir",
        "Base folder and default name for Helm charts.",
        """
        ## Format

        ```toml
        helm_dir = "helm-chart"
        ```

        - Type: string.
        - Default: `"helm-chart"`.

        ## Where it is used

        - The Helm screen loads chart files from this folder when it exists.
        - The directory prompt uses it as the base for relative names.

        ## Examples

        | `helm_dir` | You type on `g` | Target |
        | --- | --- | --- |
        | `helm-chart` | `my-chart` | `helm-chart/my-chart` |
        | `.` | `my-chart/` | `./my-chart` |
        | `/tmp/charts` | `demo` | `/tmp/charts/demo` |
        | anything | `/abs/path` | `/abs/path` |

        Set `helm_dir = "."` if you want charts in the current directory without
        an extra folder.
        """,
        demo("Moving charts to the current folder", [
            ("$ ", [
                "$ crdforge config edit",
                "helm_dir = \".\"",
            ]),
            ("", [
                " Helm chart directory                            ",
                " my-chart_                                      ",
                " base helm_dir: .                                ",
                " Enter: generate the chart · Esc: cancel         ",
            ]),
            ("Enter", [
                " helm chart written to my-chart                  ",
            ]),
        ]),
        helm_widget(),
    ),
    (
        "opt-comments", "Configuration", "comments",
        "Starting state for CRD documentation comments.",
        """
        ## Format

        ```toml
        comments = true
        ```

        - Type: boolean.
        - Default: `true`.

        ## Details

        - `true` adds description comments from the CRD schema to the output.
        - `false` gives a clean manifest with no comments.
        - You can still toggle it during a session with `c` in the browser.
        - The wrap width for comments comes from `wrap`.

        ## Example

        ```yaml
        # Number of instances
        instances: 3
        ```
        """,
        demo("Starting with comments off", [
            ("$ ", [
                "$ crdforge config edit",
                "comments = false",
            ]),
            ("", [
                " crdforge · Cluster     v: yaml  c: comments OFF ",
                " metadata:                                      ",
                "   name: db                                      ",
                " spec:                                          ",
                "   instances: 3                                 ",
                " c: toggle comments                             ",
            ]),
        ]),
        config_widget("comments"),
    ),
    (
        "opt-wrap", "Configuration", "wrap",
        "Wrap width for comment and description text.",
        """
        ## Format

        ```toml
        wrap = 78
        ```

        - Type: integer, 20 to 500.
        - Default: `78`.
        - Out-of-range values are clamped.

        ## Details

        - Controls line wrapping for documentation comments in the YAML.
        - Also used for descriptions in the help pane.
        - Text never breaks inside a word.
        - The available width shrinks at deep indent levels, with a minimum
          of 20 columns for the comment text.

        ## Example

        With `wrap = 40` a long description breaks earlier:

        ```yaml
        # Number of instances that should be
        # created for the cluster
        instances: 3
        ```
        """,
        demo("Narrowing the wrap width", [
            ("$ ", [
                "$ crdforge config edit",
                "wrap = 40",
            ]),
            ("", [
                " # Number of instances that should be          ",
                " # created for the cluster                     ",
                " instances: 3                                  ",
            ]),
        ]),
        config_widget("wrap"),
    ),
    (
        "opt-refresh-dir", "Configuration", "refresh_dir",
        "Default output folder for crdforge refresh.",
        """
        ## Format

        ```toml
        refresh_dir = "src/bundled"
        ```

        - Type: string.
        - Default: `"src/bundled"`.

        ## Details

        Used when `crdforge refresh` runs without `--out`. The `--out` flag
        overrides it for one run.

        ```sh
        crdforge refresh                  # uses refresh_dir
        crdforge refresh --out ./schemas   # uses ./schemas
        ```

        This setting is for maintainers. Normal use never calls `refresh`.
        """,
        demo("Refreshing into a custom folder", [
            ("$ ", [
                "$ crdforge config edit",
                "refresh_dir = \"schemas\"",
            ]),
            ("$ ", [
                "$ crdforge refresh",
                "wrote 381 files to schemas",
            ]),
        ]),
        config_widget("refresh_dir"),
    ),
    (
        "opt-web-port", "Configuration", "web_port",
        "Port for the local docs web server.",
        """
        ## Format

        ```toml
        web_port = 8999
        ```

        - Type: integer, 1024 to 65535.
        - Default: `8999`.

        ## Details

        `crdforge doc --web` listens on `127.0.0.1:<web_port>` by default. The
        server is local only unless you pass `--host 0.0.0.0`. In the Docker
        image, set `CRDFORGE_WEB_PORT` to change this port.

        ```sh
        crdforge doc --web          # uses web_port
        crdforge doc --web --port 9001   # override for one run
        ```

        Choose another port if `8999` is already in use.

        ## Example

        ```toml
        web_port = 9001
        ```

        Then open `http://127.0.0.1:9001/`.
        """,
        demo("Changing the docs web port", [
            ("$ ", [
                "$ crdforge config edit",
                "web_port = 9001",
            ]),
            ("$ ", [
                "$ crdforge doc --web",
                "crdforge docs: http://127.0.0.1:9001/",
                "press Ctrl+C to stop",
            ]),
        ]),
        config_widget("web_port"),
    ),
]

# ===========================================================================
# Modify crdforge
# ===========================================================================

RAW_PAGES += [
    (
        "mod-architecture", "Modify crdforge", "Architecture",
        "How the modules fit together from schema to screen.",
        """
        ## Data flow

        ```text
        registry.json + bundled.tar.gz
              ↓ schema.load_crd()
        Crd / Directive tree
              ↓ App values (dict)
        emit.render_docs() → YAML
              ↓ render.draw()
        Terminal screen (term.Screen)
        ```

        ## Layers

        | Layer | Modules | Role |
        | --- | --- | --- |
        | Input | `term.py`, `tui.py`, `keys.py` | Raw keys, key names |
        | State | `app.py`, `editors.py`, `kubectl.py`, `clitools.py` | Screens, modals, CLI wizards |
        | Data | `schema.py`, `import.py`, `emit.py`, `helm.py` | Schemas, values, YAML, templates |
        | Output | `render.py`, `term.py` | Draw text and colors |
        | Docs | `docdata.py`, `docpages.py`, `doc.py`, `web.py` | This documentation |

        ## Design rules

        - `app.py` holds all state and keys; `render.py` only draws.
        - `emit.py` writes YAML directly to keep field order and comments.
        - Helm uses a small built-in template renderer with no external tools.
        - Config is read once at startup via `config.load_safe()`.
        - `term.py` uses ANSI codes and raw input; macOS and Linux only.
        """,
        demo("One key press travels through the layers", [
            ("g", [
                " tui.py:     raw key 'g' → app.on_key('g')      ",
                " app.py:     browser_key('g') → open_generate() ",
                " app.py:     render_all() → emit.render_docs()  ",
                " render.py:  draw() builds the screen buffer     ",
                " term.py:    refresh() writes ANSI to stdout     ",
            ]),
        ]),
        None,
    ),
    (
        "mod-modules", "Modify crdforge", "Module map",
        "Find the file responsible for a behavior.",
        """
        ## Files in `crdforge_py/`

        | Module | Role |
        | --- | --- |
        | `cli.py` | Click commands: TUI, edit, refresh, helm init, config, doc |
        | `config.py` | Read, validate, dump, and edit `config.toml` |
        | `app.py` | App state, screen logic, all key handling |
        | `schema.py` | Registry, sections, CRD parse to `Directive` trees |
        | `emit.py` | YAML writer, formatting, validation |
        | `editors.py` | Text, enum, and list/map modal editors |
        | `cluster.py` | Live cluster helpers: contexts, dashboard, logs, resources, actions, events, port-forward, dry-run, import, apply, diff, helm apply, auth can-i, finalizers, readiness polling, quotas, delete impact |
        | `applyops.py` | Resource refs, apply failure explanations, and Ready condition parsing |
        | `changelog.py` | Local change log of applies (`.changelog.json` next to `config.toml`) |
        | `stacks.py` | Saved stacks (`.stacks.json`): ordered manifest lists applied together |
        | `copyformats.py` | Copy manifest as YAML, masked YAML, kubectl commands, Kustomize, or Argo CD |
        | `redact.py` | Mask Secret `data` and `stringData` values for copy and export |
        | `drift.py` | Folder drift scan: compare saved manifests with the live cluster |
        | `quota.py` | ResourceQuota quantity parsing and usage rows |
        | `impact.py` | Delete impact checks and dependency matchers |
        | `doctor.py` | Setup checks for `crdforge doctor` |
        | `nodeconfig.py` | Native TOML/JSON/unit/sysctl exports with import metadata |
        | `secret.py` | Secret types and key help, field Secret hints, base64 helper, and decoded Secret view |
        | `validate.py` | Offline manifest schema check against bundled CRD schemas |
        | `manifestlib.py` | Saved manifest listing and delete for the library screen |
        | `backup.py` | Backup archives and safe restore |
        | `history.py` | Persistent CLI command history |
        | `diagram.py` | Deployment model, Mermaid text, ASCII boxes, and pure-Python PNG writer |
        | `helm.py` | Chart scaffold, `.tpl` loading, template renderer, write, render list |
        | `annotations.py` | Known annotations and labels plus suggestions per bundled CRD |
        | `plan.py` | Apply plan preview and object field diff |
        | `netpol.py` | NetworkPolicy builder and YAML preview |
        | `plugins.py` | Local YAML/JSON/Python plugin action loader |
        | `profiles.py` | Shareable config profiles |
        | `report.py` | Cluster report export (Markdown and HTML) |
        | `kubectl.py` | Shared CLI command wizard, flags, JSONPath, command text |
        | `clitools.py` | Tool specs and actions for cilium, vault, cnpg, argo, longhornctl, velero, ctr, crictl, etcdctl, and helm |
        | `import.py` | Import YAML manifests and native node files into values |
        | `refresh.py` | Download CRD schemas (maintainer task) |
        | `render.py` | Draw every screen, modal, and preview |
        | `tui.py` | Event loop and shell handoff |
        | `term.py` | Screen buffer, ANSI output, raw key reader |
        | `keys.py` | Key constants |
        | `docdata.py` | Page model, Markdown rendering, page search |
        | `docpages.py` | All documentation page content |
        | `doc.py` | Terminal docs browser |
        | `web.py` | FastAPI docs server and API endpoints |
        | `web/` | HTML, CSS, and JS for the docs web page |

        ## Full docs

        The `docs/` folder has long-form guides and one Markdown file per
        module.
        """,
        demo("Finding the code for a key", [
            ("$ ", [
                "$ grep -n \"elif key == 'g'\" crdforge_py/app.py",
                "  crdforge_py/app.py:789",
            ]),
            ("$ ", [
                "$ ls docs/modules",
                "app.md  cli.md  clitools.md  config.md  emit.md",
                "helm.md  kubectl.md  render.md  schema.md  ...",
            ]),
        ]),
        None,
    ),
    (
        "mod-schema", "Modify crdforge", "Schemas and registry",
        "Add or change bundled kinds.",
        """
        ## Files

        - `registry.json` — list of entries with `key`, `label`, `api_version`,
          `blurb`, and `file`.
        - `bundled.tar.gz` — CRD YAML files at the archive root.

        `schema.load_crd(key)` reads one file on demand and caches the parsed
        `Crd`. Sections come from API version patterns in `schema.section()`.

        ## Add a kind

        1. Add the CRD YAML to the archive with a unique file name.
        2. Add an entry to `registry.json` in the order you want.
        3. Run `crdforge refresh --out <dir>` to get fresh CRDs first if needed.
        4. Add a key override to `_SECTION_KEYS` if the API version is not
           enough to pick the section.
        5. Reinstall and open the kind.

        ## Add a section

        Add a branch to `section(api_version)` and a color in
        `render._SECTION_COLORS`.

        ## Data shape

        ```yaml
        apiVersion: apiextensions.k8s.io/v1
        kind: CustomResourceDefinition
        spec:
          group: example.io
          names: { kind: Widget, plural: widgets }
          versions:
            - name: v1
              served: true
              storage: true
              schema: { openAPIV3Schema: { … } }
        ```
        """,
        demo("Adding a kind to the registry", [
            ("$ ", [
                "$ python3 - <<'EOF'",
                "import json",
                "r = json.load(open('crdforge_py/registry.json'))",
                "r.append({'key':'widget','label':'Widget',",
                "  'api_version':'example.io/v1',",
                "  'blurb':'a demo kind','file':'widget.yaml'})",
                "EOF",
            ]),
            ("$ ", [
                "$ tar -czf crdforge_py/bundled.tar.gz *.yaml",
                "$ crdforge",
            ]),
        ]),
        None,
    ),
    (
        "mod-emit", "Modify crdforge", "YAML emitter",
        "Change how YAML output, comments, and validation work.",
        """
        ## Entry points

        | Function | Purpose |
        | --- | --- |
        | `set_format(indent, wrap)` | Set indentation and wrap width |
        | `emit_manifest_opts(crd, values, comments)` | One document |
        | `render_docs(docs, comments)` | All documents with `---`, returns warnings |
        | `validate(crd, values)` | Required fields and name checks |

        ## Design

        The emitter writes YAML directly, not through `yaml.dump`, so it can:

        - Keep the order of schema fields.
        - Put description comments above fields.
        - Quote only when needed.
        - Keep unknown extra fields with a note comment.
        - Emit multi-line strings as `|` or `|-` blocks.

        ## Common change

        Add a scalar rule in `_write_scalar_line` or a new comment rule in
        `_comment`. Keep `_pad(n)` for indentation so `indent` from config
        still works.
        """,
        demo("Where the YAML is produced", [
            ("$ ", [
                "$ grep -n 'def emit_manifest_opts' crdforge_py/emit.py",
                "  def emit_manifest_opts(crd, values, comments):",
            ]),
            ("", [
                " emit.py → _emit_entry() → _emit_obj_children()",
                " _comment() wraps descriptions at WRAP width",
                " _pad(n) indents by INDENT spaces",
            ]),
        ]),
        None,
    ),
    (
        "mod-helm-engine", "Modify crdforge", "Helm engine",
        "Extend the template renderer, functions, or chart scaffold.",
        """
        ## Renderer files

        In `helm.py`:

        1. `_tokenize` — finds `{{ ... }}` tokens, trim markers, comments.
        2. `_parse` — builds nodes for text, expression, assignment, `if`,
           `with`, `range`, `define`.
        3. `_render_nodes` — renders nodes with context, definitions, variables.

        ## Add a function

        1. Add the function name to `HELM_FUNCS` for autocomplete.
        2. Add a branch in `_call(name, args, ...)`.
        3. Test with the template playground on this page or in the TUI.

        ## Change the scaffold

        Edit `scaffold_chart`, `_helpers_tpl`, `_notes_txt`, and
        `_test_connection_yaml`. `write_chart` calls `scaffold_chart` first and
        never overwrites existing files.

        ## Limits

        - The renderer supports a subset of Go templates.
        - Recursion depth is limited to 6 for `tpl`, `include`, and `template`.
        - Missing values render as an empty string.
        """,
        demo("Adding a template function", [
            ("$ ", [
                "$ grep -n 'def _call' crdforge_py/helm.py",
                "  def _call(name, args, ctx, root, defs, vars, depth):",
                "  if name == 'upper': ...",
                "  if name == 'reverse': ...    ← new branch",
            ]),
            ("", [
                " values.yaml:  name: demo                      ",
                " template:     {{ .Values.name | reverse }}      ",
                " preview:      omed                               ",
            ]),
        ]),
        helm_widget(
            template="name: {{ .Values.name | upper }}\ncount: {{ .Values.count | default 1 }}\n",
            values="name: demo\ncount: 3\n", focus="template"),
    ),
    (
        "mod-render", "Modify crdforge", "Screens, keys, and render",
        "Add a key, modal, or screen.",
        """
        ## Add a key to a screen

        1. Add the branch in the screen handler in `app.py`, for example
           `browser_key`.
        2. Add the footer hint in `render.py` (`HINT_BROWSER` or the draw
           function for that screen).
        3. Add a documentation page in `docpages.py`.

        ## Add a modal

        - Reuse `TextModal`, `EnumModal`, or `ListModal` from `editors.py`.
        - Handle its keys in `app._handle_modal_key` or `editors.py`.
        - Draw it in `render.py` near the other modal draw functions.

        ## Add a new config key

        1. Add the default to `config.DEFAULTS`.
        2. Add the type, range, and description to `config.DOCS`.
        3. Read it with `config.get(key)` where it is used.
        4. Add an option page in `docpages.py` and a row in
           `docs/configuration.md`.

        ## Colors

        `render.init_colors()` maps names to color pairs. `A(color, bold,
        rev, dim, italic)` builds the attribute. Reuse the existing names.
        """,
        demo("Adding a new key", [
            ("", [
                " app.py:   elif key == 'X': self.say('hello')  ",
                " render.py: HINT_BROWSER += ' · X hello'         ",
                " docpages.py: ('key-x', 'Browser keys', ...)     ",
                " reinstall: pip3 install --reinstall --no-deps . ",
            ]),
        ]),
        None,
    ),
    (
        "mod-doc", "Modify crdforge", "Add a documentation page",
        "Add pages to both the terminal docs and the web page.",
        '''
        ## Where the pages live

        `docpages.py` holds `RAW_PAGES`. Each entry is a tuple:

        ```python
        (
            "key-x",               # unique id (URL slug)
            "Browser keys",       # category in the left menu
            "My new key (X)",     # title
            "One-line summary.",  # summary
            """
            # Markdown body
            ## Usage
            Press `X` to do the thing.
            """,
            demo("Title", [("X", ["screen line", "…"])]),
            tui(highlight="X"),   # optional interactive widget
        )
        ```

        Both `crdforge doc` and `crdforge doc --web` read the same list, so one
        entry updates both.

        ## Markdown support

        Headings, paragraphs, bullet lists, fenced code, tables, inline code,
        bold, links, and `>` notes.

        ## Demo frames

        A demo is `demo(title, (key_label, [lines]), ...)`. Prefix a line with
        `▸` to mark the selected row, `$ ` for shell commands, and `# ` for dim
        comments.

        ## Widgets

        `tui()`, `config_widget()`, `kubectl_widget()`, `helm_widget()`,
        `search_widget()`.

        Also update `docs/modules/docdata.md` and the web app if you add a new
        widget type.
        ''',
        demo("Adding a page", [
            ("", [
                " docpages.py:                                    ",
                "   ('key-x', 'Browser keys', 'My key (X)', ...)  ",
                " $ crdforge doc                                  ",
                "   → the page is in the left list                ",
                " $ crdforge doc --web                            ",
                "   → same page on the web with demo + widget     ",
            ]),
        ]),
        None,
    ),
    (
        "mod-testing", "Modify crdforge", "Running the tests",
        "Run the tracked unit and end-to-end tests, and add new ones.",
        """
        ## Run all tests

        The tests live in `tests/` and use the standard library `unittest`.
        There is no extra test dependency. From the repository root:

        ```sh
        python3 -m unittest discover -s tests -t . -v
        ```

        The suite covers units for each module and end-to-end tests for the
        public commands and workflows. It isolates config with a temporary
        `CRDFORGE_CONFIG` and writes only to temporary folders.

        ## Run only end-to-end tests

        ```sh
        python3 -m unittest discover -s tests -t . -p "test_e2e_*.py" -v
        ```

        End-to-end files:

        - `test_e2e_cli.py` runs the real CLI as a subprocess.
        - `test_e2e_web.py` starts the real docs server on a free local port.
        - `test_e2e_workflows.py` drives manifest and chart workflows to real
          files through `App` keys.

        ## Run one module or test

        ```sh
        python3 -m unittest tests.test_app -v
        python3 -m unittest tests.test_helm -v
        python3 -m unittest tests.test_app.AppAutocompleteTests -v
        ```

        ## Unit test files

        | File | Covers |
        | --- | --- |
        | `test_schema.py` | Registry, sections, CRD parsing |
        | `test_emit.py` | YAML emitter, quoting, validation |
        | `test_config.py` | `config.toml` load, clamp, dump |
        | `test_import.py` | Manifest import and errors |
        | `test_helm.py` | Chart scaffold/read/write, renderer, raw merge |
        | `test_editors.py` | Text, enum, and list/map modals |
        | `test_kubectl.py` | Builder state and command assembly |
        | `test_clitools.py` | cilium, vault, cnpg, argo, longhornctl, velero, ctr, crictl, etcdctl, and helm specs, commands, warnings, custom flows |
        | `test_features.py` | contexts, dashboard, logs, apply/diff, import, secrets, node config export, undo/copy/paste, config keys |
        | `test_extended.py` | library, resource actions, events, port-forward, dry-run, schema check, Secret view, backups, history, diagrams, crictl |
        | `test_schema.py` | Registry (381 kinds / 34 sections), archive, Kubeadm, Node Configurations and new ecosystem schemas |
        | `test_app.py` | Root CRDs/CLI navigation, Kubeadm, Browser, Generate, Helm, autocomplete |
        | `test_docdata.py` | Docs pages, Markdown, search |
        | `test_web.py` | Web endpoint functions |
        | `test_refresh.py` | Offline refresh helpers |
        | `test_render_term.py` | Rendering with a stub screen, key decoding |
        | `test_cli.py` | Click commands with `CliRunner` |

        ## Adding tests

        Add `tests/test_<topic>.py` and subclass `tests.base.BaseCase` when
        you need temp files, config isolation, or App helpers. Drive the app
        with key constants from `crdforge_py.keys` and use `unittest.mock` for
        clipboard, editor, or subprocess calls that must not run. Keep e2e
        files under the `test_e2e_` prefix. See `docs/testing.md` for the
        full guide.

        > The automated tests do not check visual terminal layout. Check
        > drawing changes in a real terminal.
        """,
        demo("Running the test suite", [
            ("$ ", [
                "$ python3 -m unittest discover -s tests -t . -v",
                "Ran 276 tests in 4.5s",
                "",
                "OK",
            ]),
            ("$ ", [
                "$ python3 -m unittest tests.test_app -v",
                "test_initial_state ... ok",
                "test_with_block_context_first ... ok",
                "",
                "OK",
            ]),
        ]),
        None,
    ),
    (
        "mod-develop", "Modify crdforge", "Develop, test, package",
        "Build, reinstall, test, and keep the repository self-contained.",
        """
        ## Local install loop

        ```sh
        pip3 install --force-reinstall --no-deps --break-system-packages .
        ```

        ## Syntax check

        ```sh
        python3 -m compileall -q crdforge_py
        ```

        ## Run without install

        ```sh
        PYTHONPATH=. python3 -m crdforge_py
        PYTHONPATH=. python3 -m crdforge_py.cli --help
        ```

        ## Docs check

        ```sh
        crdforge doc --web --no-open
        curl http://127.0.0.1:8999/api/pages | head
        ```

        ## Packaging

        `pyproject.toml` lists `registry.json`, `bundled.tar.gz`, and the
        `web/` files as package data. The console script is
        `crdforge_py.cli:main`.

        ## Repository layout

        This repository is self-contained with the package at the root:

        - `README.md`, `docs/`, and `docs/modules/` hold the long-form docs.
        - `crdforge_py/` is the package.
        - `pyproject.toml` is the build file.
        - `Dockerfile` and `docker-entrypoint.sh` build the container.
        - `.gitignore` and `.dockerignore` keep build output out of Git and
          the image.

        ## Automated tests

        The tracked suite lives in `tests/` and uses `unittest` from the
        standard library:

        ```sh
        python3 -m unittest discover -s tests -t . -v
        python3 -m unittest discover -s tests -t . -p "test_e2e_*.py" -v
        python3 -m unittest tests.test_app -v
        ```

        Unit tests cover schema, emitter, config, import, Helm, editors,
        kubectl, clitools, App behavior and autocomplete, docs data, web endpoints,
        refresh helpers, rendering, and CLI commands. End-to-end tests run the
        real CLI in subprocesses, start the real docs web server on a free
        local port, and drive manifest and chart workflows to real files. See
        the "Running the tests" page for details.

        ## Notes

        - The TUI needs a real terminal (POSIX). Windows is not supported for
          the TUI.
        - Check visual layout and real key input in a real terminal; the App
          tests drive `on_key()` directly without a TTY.
        """,
        demo("Reinstall and verify", [
            ("$ ", [
                "$ pip3 install --force-reinstall --no-deps --break-system-packages .",
                "Successfully installed crdforge-py-0.1.0",
                "$ crdforge doc --web --no-open",
                "crdforge docs: http://127.0.0.1:8999/",
            ]),
            ("$ ", [
                "$ curl -s http://127.0.0.1:8999/api/pages | head -c 60",
                '{"categories":["Start here","CLI commands",…]}',
            ]),
        ]),
        None,
    ),
]


RAW_PAGES += [
    (
        "tutorial-bind9-dns", "Start here", "Tutorial: BIND9 DNS in a local cluster",
        "Create DNS zones and records with the BIND9 builder and use them in a local cluster.",
        """
        ## What you need

        - A local cluster (for example kind, k3d, or kubeadm).
        - `dig` or `nslookup` on your machine.
        - A free IP for the DNS service, or a NodePort.

        ## Steps

        1. Run `crdforge` and open **CRDs → Node Configurations → Bind9Configuration**.
        2. Set `listen_on` (for example `any`), `allow_query` (for example `any`),
           and `forwarders` (for example `1.1.1.1`).
        3. Add a zone in `zones`: name `lab.local`, type `master`.
        4. Add records to the zone:
           - `www` A `10.0.0.20`
           - `api` A `10.0.0.21`
           - `db` CNAME `www`
           - `mail` MX `10 mail.lab.local` (add an A record for `mail` too)
           - `txt` TXT `"v=spf1 -all"`
        5. Press `g` to save. crdforge writes `named.conf` and `db.lab.local`
           in the save folder.
        6. Serve DNS on the node:
           ```sh
           sudo cp named.conf /etc/bind/named.conf.local   # adjust include paths
           sudo cp db.lab.local /etc/bind/db.lab.local
           sudo named-checkconf && sudo named-checkzone lab.local /etc/bind/db.lab.local
           sudo systemctl restart named
           ```
        7. Test from your machine:
           ```sh
           dig @<node-ip> www.lab.local A
           dig @<node-ip> db.lab.local CNAME
           ```
        8. For pods, create a ConfigMap from the zone file and mount it in a
           CoreDNS pod, or set the cluster DNS to forward `lab.local` to the node IP.

        ## Notes

        - Save one `db.<zone>` file per zone. Keep the trailing dot optional;
          BIND treats names in the zone file as relative to the zone.
        - Use `S` in the browser for a manifest security scan before you apply
          cluster objects.
        """,
        demo("Building a BIND9 zone", [
            ("Enter", [
                " crdforge │ Node Configurations                  ",
                " ▸ Bind9Configuration  BIND9 named.conf + zones ",
                "   HaproxyConfiguration  HAProxy config         ",
                " ↑↓ select ecosystem · Enter open · Esc back     ",
            ]),
            ("Enter", [
                " crdforge · zones[0].records[0]                  ",
                " ▸ name    www                                   ",
                " ▸ type    A                                     ",
                " ▸ value   10.0.0.20                             ",
                " ↑↓ move · Enter edit · g gen · S scan · q quit  ",
            ]),
            ("g", [
                " ✓ Manifest written                             ",
                " saved named.conf                               ",
                " Also wrote zone file(s): db.lab.local          ",
                " r: back · q: quit                              ",
            ]),
        ]),
        None,
    ),
]

RAW_PAGES += [
    (
        "annotations-suggestions", "Start here", "Annotations and labels suggestions",
        "Known controller annotations and Kubernetes labels appear while you edit metadata.",
        """
        The Browser screen suggests keys and values in the
        `metadata.annotations` and `metadata.labels` maps. The behavior
        matches the Helm template suggestions: press `a` to add an item,
        type to filter, use `↑`/`↓` to pick, and `Tab` to insert.

        ## How it works

        - `argocd.argoproj.io/sync-wave`, `argocd.argoproj.io/hook`,
          `argocd.argoproj.io/sync-options`, and `argocd.argoproj.io/compare-options`
          are available on every kind.
        - Helm hooks and policies: `helm.sh/hook`, `helm.sh/hook-weight`,
          `helm.sh/hook-delete-policy`, `helm.sh/resource-policy`.
        - Velero: `velero.io/exclude-from-backup`, `velero.io/change-cause`.
        - Ecosystem annotations come from the CRD group and kind:
          cert-manager, external-secrets, KEDA, Longhorn, Strimzi,
          CloudNativePG, Kyverno, Prometheus Operator, MetalLB, Traefik,
          Istio, Cilium, KubeVirt, and Argo CD.
        - Kubernetes annotations include `kubernetes.io/change-cause`,
          `kubernetes.io/description`, `kubectl.kubernetes.io/restartedAt`,
          `kubectl.kubernetes.io/default-container`,
          `deployment.kubernetes.io/revision`, seccomp and AppArmor keys,
          and workload annotations.
        - Labels include the `app.kubernetes.io/*` set
          (`name`, `instance`, `version`, `component`, `part-of`,
          `managed-by`, `created-by`), Pod Security Admission labels
          (`pod-security.kubernetes.io/enforce`, `audit`, `warn`, and
          `-version`), topology and node-role labels, RBAC aggregation
          labels, and `env`, `team`, and `tier`.

        > Pod Security Admission and `app.kubernetes.io/component` are labels.
        > Put them in `metadata.labels`. The annotation map can still find
        > them, but Kubernetes reads them as labels.

        ## Example: Pod Security on a Namespace

        1. Open `Namespace` in Native Kubernetes.
        2. Open `metadata.labels`.
        3. Press `a`, type `pod-security`, and press `Tab`.
        4. Press `a`, type `enforce`, press `Tab` on
           `pod-security.kubernetes.io/enforce`.
        5. Press `Tab` on `restricted`, then `Esc` to close the map.
        6. Press `g` to save.

        ## Values

        When a key has common values, the value step suggests them. For
        example, `argocd.argoproj.io/sync-wave` suggests `-5`, `-1`, `0`,
        `1`, and `5`; `pod-security.kubernetes.io/enforce` suggests
        `privileged`, `baseline`, and `restricted`.
        """,
        demo("Adding a sync-wave annotation", [
            ("a", [
                " crdforge · metadata.annotations                 ",
                "   (empty)                                       ",
                " a: add · e: edit · d: delete · Esc: done         ",
                " >                                               ",
                " ↑↓: choose · Tab: insert suggestion · Enter      ",
            ]),
            ("Tab", [
                " crdforge · metadata.annotations                 ",
                "   (empty)                                       ",
                " > argocd.argoproj.io/sync-wave                  ",
                "   argocd.argoproj.io/sync-options                ",
                " ↑↓: choose · Tab: insert suggestion · Enter      ",
            ]),
            ("Enter, Tab", [
                " crdforge · metadata.annotations                 ",
                "   argocd.argoproj.io/sync-wave: -1              ",
                " Enter: confirm · Esc: cancel                     ",
            ]),
        ]),
        None,
    ),
    (
        "node-native-import", "Start here", "Import and edit node configuration files",
        "Node configuration files carry a metadata comment so crdforge edit can load them again.",
        """
        Node configuration builders write native files such as `named.conf`,
        `haproxy.cfg`, `chrony.conf`, `etcd.yaml`, `containerd.toml`,
        `crio.conf`, systemd units, sysctl files, kernel module files, and
        CNI conflists. These files are not YAML manifests.

        ## Metadata comment

        crdforge adds one header line to the native text:

        ```text
        # crdforge-meta: eyJhcGlWZXJzaW9uIjoi...
        ```

        The base64 token holds the CRD key, API version, kind, and your
        values. For a CNI conflist (JSON has no comments), crdforge adds a
        top-level `_crdforge` key with the same token.

        ## Edit a saved node file

        ```sh
        crdforge edit named.conf
        ```

        `crdforge edit` reads the metadata, opens the matching schema, and
        fills the tree with the saved values. You can change fields, add
        zones or records, and press `g` to save the same native file.
        Saving again refreshes the metadata.

        ## Notes

        - Keep the metadata line at the top of the file. Remove it only if
          you no longer want to edit the file with crdforge.
        - Avoid removing `_crdforge` from a CNI conflist if you want to edit
          it later.
        - For BIND 9, the zone files (`db.<zone>`) are regenerated on save
          from the values stored in `named.conf`.
        - Files without crdforge metadata still open as plain YAML if they
          are valid manifests.
        """,
        demo("Round trip a BIND 9 file", [
            ("$ ", [
                "$ head -1 named.conf",
                "# crdforge-meta: eyJhcGlWZXJzaW9uIjoiYmluZDku...",
            ]),
            ("$ ", [
                "$ crdforge edit named.conf",
                "loaded Bind9Configuration from named.conf",
                "editing metadata, options, and zones",
            ]),
        ]),
        None,
    ),
    (
        "node-services", "Start here", "Node services and admin add-ons",
        "What you can configure on cluster nodes and what admins often add to a cluster.",
        """
        ## Node configurations already in crdforge

        | Kind | File written | Use on a node |
        | --- | --- | --- |
        | `Bind9Configuration` | `named.conf` + `db.<zone>` | DNS server and zones |
        | `HaproxyConfiguration` | `haproxy.cfg` | API server load balancer or TCP/HTTP proxy |
        | `ChronyConfiguration` | `chrony.conf` | NTP time sync |
        | `EtcdConfiguration` | `etcd.yaml` | etcd member settings |
        | `ContainerdConfiguration` | `containerd.toml` | containerd runtime and mirrors |
        | `CrioConfiguration` | `crio.conf` | CRI-O runtime |
        | `CNIConfiguration` | `10-crdforge.conflist` | Pod network plugin config |
        | `KernelModules` | `kubernetes.conf` | Modules and blacklists |
        | `SysctlParameters` | `99-kubernetes.conf` | Kernel network and security tuning |
        | `SystemdUnit` | `kubelet.service` | kubelet or another node service |
        | `KubeletConfiguration`, `KubeProxyConfiguration`, `KubeSchedulerConfiguration`, `KubeControllerManagerConfiguration` | YAML | Component config files |
        | `Kubeadm` kinds | YAML | Bootstrap and upgrade configs |

        ## Services admins often add to cluster nodes

        These are common helpers. They are not all built-in CRDs yet; install
        them with Helm or the vendor manifest, then manage their resources
        with crdforge when CRDs are bundled.

        - **VIP and failover**: Keepalived, kube-vip, or HAProxy + a virtual IP
          for the API endpoint.
        - **DNS**: BIND 9, dnsmasq, or CoreDNS with forwarding to BIND.
        - **Time**: chrony or systemd-timesyncd.
        - **Container runtime**: containerd or CRI-O plus a CNI plugin
          (Calico, Cilium, Flannel, Multus).
        - **Storage on nodes**: Longhorn, Rook/Ceph, OpenEBS, local-path,
          NFS client, iSCSI tools, and CSI drivers.
        - **Ingress and edge**: NGINX Ingress, Traefik, Contour, Gateway API,
          MetalLB.
        - **Certificates and secrets**: cert-manager, External Secrets,
          HashiCorp Vault Secrets Operator.
        - **Observability**: Prometheus Operator, Grafana, Loki, Jaeger,
          OpenTelemetry, node-exporter, kube-state-metrics.
        - **Policy and security**: Kyverno, Gatekeeper, Pod Security Admission
          labels on namespaces, audit log shipping.
        - **Backup**: Velero or Longhorn backups.
        - **Autoscaling and events**: KEDA, metrics-server.
        - **Logging**: Fluent Bit, Fluentd, Vector, or Promtail.
        - **Node maintenance**: systemd unit drop-ins, kernel modules,
          sysctl tuning, and `kubectl drain` handled by the node health screen.

        Use the annotation and label suggestions when you apply these
        controllers' resources. For example, add
        `pod-security.kubernetes.io/enforce=restricted` as a label on a
        `Namespace`, and use `argocd.argoproj.io/sync-wave` to order resources.
        """,
        None,
        None,
    ),
    (
        "screen-applyplan", "TUI screens", "Apply plan preview",
        "See what apply will create or change before you touch the cluster.",
        """
        Open a kind, build values, then press `g` to reach the Generate
        screen. Press `P` to open the apply plan.

        The plan compares each document with the live object:

        - `[CREATE]` — the object does not exist yet.
        - `[UPDATE]` — the object exists and fields differ; changed, added
          (`+`), and removed (`-`) fields are listed.
        - `[NO CHANGE]` — live object matches the manifest.

        Press `Esc` to return to Generate. Generate also keeps `A` (apply),
        `D` (diff), `V` (schema check), `S` (security scan), and `M`
        (diagram).

        This uses `kubectl get`, so it needs a reachable cluster context.
        """,
        demo("Previewing an apply plan", [
            ("P", [
                " Apply plan preview — 2 document(s)                ",
                " [CREATE] ConfigMap/app-config                    ",
                " [UPDATE] Deployment/web                          ",
                "     ~ spec.replicas: 1 → 2                      ",
                "     + metadata.labels.team: platform            ",
                " ↑↓ scroll · Esc back                              ",
            ]),
        ]),
        None,
    ),
    (
        "screen-versions", "TUI screens", "Saved manifest versions",
        "Restore an older copy of a saved manifest from the library.",
        """
        Each time crdforge overwrites an existing manifest, it stores the old
        copy under `versions/` next to `config.toml`.

        From the root menu open **Saved manifest library** and press `v`.
        The Versions screen lists saved copies for the selected file.

        - `↑` / `↓` pick a version.
        - `Enter` restores the version into the current manifest.
        - `d` deletes the selected version.
        - `r` reloads the list.
        - `Esc` returns to the library.

        Versions are local files. They do not need a cluster connection.
        """,
        None,
        None,
    ),
    (
        "screen-clusterdiff", "TUI screens", "Cluster diff screen",
        "Compare a saved manifest with the live object and choose a side.",
        """
        Open **Saved manifest library** and press `C`. crdforge fetches the
        live object and shows a field-level diff below the saved manifest.

        - Press `a` to apply the saved manifest (with the normal dry-run
          setting).
        - Press `i` to import the live object into the local file. Use this
          when the cluster has changes you want to keep.
        - `Esc` returns to the library without a change.

        `D` in the library still runs the normal `kubectl diff` view.
        """,
        demo("Choosing the live object", [
            ("C", [
                " Cluster diff — Deployment/web                    ",
                " Saved: replicas: 1  image: web:v1               ",
                " Live:  replicas: 2  image: web:v2               ",
                " ~ spec.replicas: 1 → 2                          ",
                " ~ spec.template...image: web:v1 → web:v2        ",
                " a: apply saved · i: import live · Esc: back     ",
            ]),
        ]),
        None,
    ),
    (
        "screen-resources-multi", "TUI screens", "Multi-select resource actions",
        "Delete, restart, or label several resources at once.",
        """
        Open **Cluster resources** and pick a resource kind.

        - `Space` marks or unmarks the selected row.
        - Marked rows show `[x]` in front of the name.
        - Press `X` once to arm delete, then `X` again to delete all marked
          rows.
        - Press `T` to restart all marked workloads (Deployments, StatefulSets,
          DaemonSets, and similar).
        - Press `L` to add a label (`key=value`) to all marked rows.
        - `Esc` clears marks or leaves the screen.

        With no marks, the per-row actions (`Enter`, `d`, `l`, `R`) still
        work as before.
        """,
        None,
        None,
    ),
    (
        "screen-netpol", "TUI screens", "NetworkPolicy builder",
        "Build an ingress or egress NetworkPolicy with a live YAML preview.",
        """
        Open **CRDs → Node Configurations → NetworkPolicy builder** or press
        `y` on the root menu. The screen has a small form and a YAML preview.

        Fields:

        - `name`, `namespace`
        - `pod_selector` — labels such as `app=web`
        - `policy_types` — `Ingress`, `Egress`, or `Ingress, Egress`
        - `allow_ingress` — peers such as `from_namespace=prod,pod=app=client`
          or `cidr=10.0.0.0/8`
        - `allow_egress` — peers such as `to_namespace=db,pod=app=postgres`
          or `cidr=0.0.0.0/0`
        - `ports` — ports such as `TCP:80,443`

        Keys: `↑`/`↓` pick a field, `Enter` edit, `c` copy YAML, `w` write
        the manifest to `save_dir`, `r` reset, `Esc` back.
        """,
        demo("Previewing a NetworkPolicy", [
            ("w", [
                " NetworkPolicy builder                            ",
                " name: web-allow                                  ",
                " namespace: app                                   ",
                " pod_selector: app=web                            ",
                " policy_types: Ingress                            ",
                " c: copy YAML · w: save YAML · r: reset · Esc     ",
            ]),
        ]),
        None,
    ),
    (
        "screen-plugins", "TUI screens", "Plugins screen",
        "Run local YAML, JSON, or Python actions from the TUI.",
        """
        Open **System → Plugins** or press `u` on the root menu. crdforge
        reads files in `plugin_dir`.

        Supported files:

        - `.yaml` / `.yml` / `.json` with an `actions` list. Each action has
          `name`, `command`, and an optional `description`.
        - `.py` files with an `actions()` function that returns the same
          list. Python files run local code. Install only trusted files.

        Keys: `↑`/`↓` pick an action, `Enter` runs or copies the command,
        `r` reloads files, `Esc` back.
        """,
        demo("Listing plugin actions", [
            ("Enter", [
                " Plugins — 2 action(s) from plugins               ",
                " ▸ node-disk   df -h /var/lib/containerd          ",
                "   kube-ps1    kubectl get pods -A                ",
                " ↑↓ pick · Enter run/copy action · r reload       ",
            ]),
        ]),
        None,
    ),
    (
        "screen-profiles", "TUI screens", "Profiles screen",
        "Save and load config profiles for different clusters or teams.",
        """
        Open **System → Profiles** or press `m` on the root menu. Profiles
        are small TOML files in `profile_dir` that list changed config keys.

        - `s` saves the current config as a named profile.
        - `Enter` loads the selected profile into `config.toml`.
        - `d` deletes the selected profile.
        - `r` reloads the folder.
        - `Esc` returns to the menu.

        Share a profile by copying its file into another user's
        `profile_dir`.
        """,
        None,
        None,
    ),
    (
        "screen-security", "TUI screens", "Security checks and reports",
        "Scan manifests, pods, and nodes, then export a Markdown or HTML report.",
        """
        Open **Cluster → Security** (shortcut `k`) or press `S` on the
        Generate screen to scan the current manifest.

        The screen shows findings with severity, target, message, and a fix
        hint. It covers privileged containers, host namespaces, root users,
        missing limits, mutable image tags, Secret env vars, risky RBAC, and
        other checks.

        Keys:

        - `↑`/`↓` move through findings.
        - `r` reloads the scan.
        - `e` writes a Markdown report to `report_dir`.
        - `H` writes an HTML report to `report_dir`.
        - `Esc` returns to the previous screen.

        Reports include cluster overview, security findings, node health,
        ingress and certificate expiry, storage, and RBAC summary.
        """,
        None,
        None,
    ),
    (
        "screen-nodes", "TUI screens", "Node health, cordon, and drain",
        "Check node readiness, pressure, taints, and drain a node safely.",
        """
        Open **Cluster → Nodes** or press `n` on the root menu. The screen
        lists nodes with readiness, roles, versions, CPU and memory use, and
        taints.

        Keys: `↑`/`↓` select, `Enter` details, `c` cordon or uncordon the
        node, `d` drain (asks for confirmation), `r` reload, `Esc` back.
        """,
        None,
        None,
    ),
    (
        "screen-ingress-storage-rbac", "TUI screens", "Ingress, certificates, storage, and RBAC",
        "Inspect cluster traffic, volumes, TLS expiry, and permissions.",
        """
        From the root menu:

        - `t` / **Cluster → Ingress & certificates** lists Ingress hosts,
          classes, TLS Secrets, and certificate expiry.
        - `v` / **Cluster → Storage** lists PVCs, PVs, StorageClasses, and
          volume state.
        - `r` / **Cluster → RBAC** shows Roles, ClusterRoles, bindings, and
          risky rules such as wildcard verbs. Press `i` for a `kubectl auth
          can-i` check. Type `verb resource [name] [-n namespace]`, for
          example `create deployments.apps web -n prod`, then press `Enter`.
          The result says Allowed or Not allowed with the raw kubectl output.
          Add `--as user` or `--as-group group` to test another identity and
          `--subresource=name` for subresources.
        - `k` / **Cluster → Security** runs the security scan and exports
          reports.

        These screens read the live cluster with `kubectl`. Use `r` to reload
        and `Esc` to go back.
        """,
        None,
        None,
    ),
    (
        "screen-image-puller", "TUI screens", "Image puller",
        "Pull, retag, mirror, copy, and SSH-push node images.",
        """
        Open **Tools → Image puller**. Configure images, mirrors, credentials,
        and SSH nodes, then preview the generated script.

        Keys:

        - `p` / `P` build or run pulls for selected/all images locally.
        - `a` add an image.
        - `m` edit mirrors.
        - `L` edit registry credentials (masked in the screen).
        - `N` edit SSH node list.
        - `t` check which images exist on this node with `ctr`.
        - `S` run pulls on every configured SSH node.
        - `C` copy the SSH script.
        - `g` toggle digest pinning. When `ctr` reports a digest, the script
          also tags `<image>@sha256:...` so the tag cannot change silently.
        - `s` / `d` save or clear the script selection.

        Scripts are text and can be copied or run in a shell. SSH runs only
        when you press `S`.
        """,
        demo("Checking images and pinning by digest", [
            ("t", [
                " Image puller — node status                       ",
                " ✓ registry.k8s.io/kube-apiserver:v1.32.13        ",
                " ✗ registry.k8s.io/coredns:v1.11.3               ",
                " present 1 of 8 · digest pinned                   ",
                " p run · g digest pin · S ssh run · Esc back      ",
            ]),
        ]),
        None,
    ),
    (
        "screen-backups", "TUI screens", "Backups and restore test",
        "Archive manifests, charts, node files, and diagrams; test a restore.",
        """
        Open **System → Backups**.

        Keys:

        - `b` create a backup archive in `backup_dir`.
        - `r` reload the list.
        - `Enter` restore into a new folder.
        - `t` test a restore: extract into a temporary folder, verify the
          archive, then remove the temporary folder.
        - `v` verify the selected archive.
        - `Esc` back.

        A restore test does not change your files. It tells you if the archive
        is readable and complete.
        """,
        None,
        None,
    ),
    (
        "screen-helm-diff-render", "TUI screens", "Helm diff, rollback, and rendered list",
        "Compare values with a release, roll back a revision, and list rendered manifests.",
        """
        In the Helm screen:

        - `V` opens the values diff and revision history. It compares your
          local `values.yaml` with live release values. Pick a revision and
          press `B` twice to roll back.
        - `L` renders the chart with `helm template` and shows the rendered
          manifest list. This needs the `helm` command on your PATH.
        - `L` works on a chart folder or on the current stage of the Helm
          builder.

        The same render is available on the command line:

        ```sh
        crdforge helm render CHART_DIR --release NAME --namespace NS
        ```
        """,
        None,
        None,
    ),
    (
        "cmd-lint", "CLI commands", "crdforge lint",
        "Lint YAML manifests offline for schema and style problems.",
        """
        ```sh
        crdforge lint FILE...
        crdforge lint --strict FILE...
        ```

        `crdforge lint` checks each document without a cluster:

        - Unknown kinds and missing `apiVersion` / `kind`.
        - Schema warnings where the schema allows checking.
        - Style warnings: missing namespace on namespaced resources,
          privileged containers, `latest` image tags, missing labels, and
          deprecated API versions.

        Exit code is 1 when an error is found, or when `--strict` is set and
        warnings are found. Otherwise it is 0.
        """,
        demo("Linting a manifest", [
            ("$ ", [
                "$ crdforge lint deployment.yaml",
                "deployment.yaml: OK — 0 error(s), 1 warning(s)",
                "  warning: image uses the latest tag",
            ]),
        ]),
        None,
    ),
    (
        "cmd-report", "CLI commands", "crdforge report",
        "Export a cluster report as Markdown or HTML.",
        """
        ```sh
        crdforge report
        crdforge report --format html
        crdforge report --format md --out report.md
        crdforge report --context prod
        ```

        The report includes cluster overview, security findings, node health,
        ingress and certificate expiry, storage, and RBAC summary. Without
        `--out`, crdforge writes the report into `report_dir`.
        """,
        demo("Exporting an HTML report", [
            ("$ ", [
                "$ crdforge report --format html --out cluster.html",
                "saved report to cluster.html",
            ]),
        ]),
        None,
    ),
    (
        "cmd-helm-render", "CLI commands", "crdforge helm render",
        "Render a downloaded Helm chart and list its manifests.",
        """
        ```sh
        crdforge helm render CHART_DIR
        crdforge helm render CHART_DIR --release web --namespace prod
        crdforge helm render CHART_DIR --values extra.yaml
        ```

        This runs `helm template` and prints a short list of rendered
        manifests, then the full YAML. It needs the `helm` command.
        """,
        demo("Rendering a chart", [
            ("$ ", [
                "$ crdforge helm render ./web --release web",
                "rendered 2 manifest(s) from ./web",
                "  ConfigMap/web-config",
                "  Deployment/web",
            ]),
        ]),
        None,
    ),
    (
        "opt-new-dirs", "Configuration", "Image pin, plugin, profile, and report folders",
        "New config keys for digest pinning, plugins, profiles, and reports.",
        """
        | Key | Default | Meaning |
        | --- | --- | --- |
        | `image_pin_digest` | `false` | Also tag pulled images by digest when `ctr` reports one |
        | `plugin_dir` | `"plugins"` | Folder for local plugin action files |
        | `profile_dir` | `"profiles"` | Folder for saved config profiles |
        | `report_dir` | `"reports"` | Folder for Markdown and HTML cluster reports |

        Change them with `crdforge config edit`, or edit
        `~/.config/crdforge/config.toml`. The configuration overview page
        lists every key.
        """,
        None,
        None,
    ),
]

# ===========================================================================
# Secret guidance and cluster operations
# ===========================================================================

RAW_PAGES += [
    (
        "secret-types", "TUI screens", "Secret types and required keys",
        "Know which Secret type a CRD field needs and which data keys it wants.",
        """
        ## Why the Secret type matters

        A Kubernetes Secret has a `type` field. The type tells Kubernetes and
        the consumer which keys `data` or `stringData` must hold. For example,
        an Ingress TLS field wants `kubernetes.io/tls` with `tls.crt` and
        `tls.key`. An image pull Secret wants `kubernetes.io/dockerconfigjson`
        with `.dockerconfigjson`.

        ## In the Secret browser

        Open the native `Secret` kind from the browser. The top bar shows the
        current type and the keys it needs, for example
        `secret type: kubernetes.io/tls (needs: tls.crt, tls.key)`.

        Press `Enter` on the `type` field to open the type picker. It lists
        the known types:

        | Type | Required data keys |
        | --- | --- |
        | `Opaque` | none (any keys) |
        | `kubernetes.io/tls` | `tls.crt`, `tls.key` (optional `ca.crt`) |
        | `kubernetes.io/basic-auth` | `username`, `password` |
        | `kubernetes.io/ssh-auth` | `ssh-privatekey` |
        | `kubernetes.io/dockerconfigjson` | `.dockerconfigjson` |
        | `kubernetes.io/dockercfg` | `.dockercfg` |
        | `kubernetes.io/service-account-token` | `token`, `ca.crt`, `namespace` |
        | `bootstrap.kubernetes.io/token` | `token-id`, `token-secret` |

        The picker shows the description and required keys of the selected
        type. Press `t` to type a custom type.

        When you change the type, crdforge updates the keys:

        - New required keys are added to `.data` and `.stringData` as empty
          values.
        - Empty keys from the old type are removed.
        - Non-empty values you entered are kept, so you can switch back and
          lose nothing.

        ## In data and stringData

        Open `.data` or `.stringData` and press `a` to add a key. The modal
        describes the current type and each key. Start typing, or press `Tab`
        while the suggestion list shows the type keys (required keys first,
        then optional keys). Existing keys are not suggested again. Custom
        keys are always allowed: type any key you need.

        To add several base64 values at once, press `k` for the Secret helper.
        Press `V` for the Secret view with masked values, reveal (`v`), and
        copy (`c`).

        ## Hints on CRD fields

        In the editor of other kinds, a field that references a Secret shows a
        hint with the Secret type to create. Examples:

        - `spec.tls[].secretName` on an Ingress: `kubernetes.io/tls`.
        - `imagePullSecrets`: `kubernetes.io/dockerconfigjson`.
        - A generic `secretName` or `credentialSecret`: `Opaque`.

        Create the Secret first with that type, then fill in the referenced
        fields. This also works when the Secret is created by another tool.
        """,
        None,
        None,
    ),
    (
        "apply-failures", "TUI screens", "Explain apply failures",
        "Turn kubectl and Helm errors into a plain cause and next step.",
        """
        When the server dry-run or the real apply fails, the Done screen keeps
        the raw output and adds a **Why it failed** block.

        The block names the likely cause and gives one next step. Known
        causes:

        - **Admission webhook rejected the change** — shows the webhook name
          and its message. Check the policy and the webhook logs.
        - **Access denied by RBAC** — the current user lacks permission. Use
          the RBAC screen and press `i` for a `kubectl auth can-i` check.
        - **Namespace quota exceeded** — a ResourceQuota blocks the request.
        - **LimitRange blocked the resource size** — CPU or memory is outside
          the namespace limits.
        - **An immutable field cannot change** — remove the field, or delete
          and recreate the object.
        - **The cluster does not accept this field** — the installed CRD may be
          older than the bundled schema.
        - **The CRD for this kind is not installed** — the apiVersion is not
          served in this cluster.
        - **The namespace does not exist** — create it or pick an existing one.
        - **The API server rejected a field value** — read the invalid field
          path and fix the value.
        - **The cluster is not reachable or the login expired** — check the
          context and credentials.
        - **Helm causes** — a pending Helm operation, or a resource that
          already exists outside the release.

        If no known pattern matches, the block says the command failed and
        suggests checking the cluster events for the resource.

        The explanation is text only. It does not change the error or the
        exit state. Failed applies are still sent to the local change log with
        `ok: false`.
        """,
        None,
        None,
    ),
    (
        "screen-changelog", "TUI screens", "Local change log",
        "See every apply with its time, context, resources, and result.",
        """
        Press `c` on the root menu, or open **Tools → Change log**. Each real
        apply from crdforge adds an entry: the time, the kubeconfig context,
        the action (`apply` or `helm-apply`), the resources, the result, and a
        short summary. Helm entries use `helm:<release> -n <namespace>`.

        Server dry-runs are not recorded. Only a real apply that ran
        `kubectl apply` or a real `helm upgrade --install` is written.

        The log is local. It is stored as `.changelog.json` next to
        `config.toml`, newest first. The number of entries is set by
        `changelog_size` (default 200). It does not read the cluster audit
        log.

        Keys:

        - `↑` / `↓` pick an entry.
        - `Enter` or `v` expand the entry to show the stored output.
        - `d` twice deletes the selected entry.
        - `x` twice clears the whole log.
        - `r` reloads the file.
        - `Esc` returns to the menu.

        Use it to answer "what did I change and when?" on this machine. For
        team-wide history, use the cluster audit log or Git.
        """,
        None,
        None,
    ),
    (
        "screen-finalizers", "TUI screens", "Stuck finalizer manager",
        "Find objects with finalizers and remove them on purpose.",
        """
        Finalizers block deletion until a controller removes them. A broken
        controller leaves objects in `Terminating` for a long time. The
        Finalizer manager helps you find and release them.

        Press `j` on the root menu, or open **Cluster → Finalizers**. Enter a
        resource kind or resource.group name. Examples:

        - `volumes.longhorn.io`
        - `pvc`
        - `secrets`
        - `deployments`

        crdforge runs `kubectl get <kind> -A -o json` and lists only objects
        with `metadata.finalizers`. Objects with a `deletionTimestamp` (stuck
        in `Terminating`) are listed first and marked `TERMINATING`.

        Keys:

        - `↑` / `↓` pick an object.
        - `d` twice removes all finalizers from the selected object with a
          merge patch that sets `metadata.finalizers` to `null`.
        - `k` changes the resource kind.
        - `r` refreshes the list.
        - `Esc` goes back.

        **Warning:** removing a finalizer skips cleanup. Do it only when you
        know the controller is gone or the object must be released. Check the
        controller logs first. Use `d` only on objects you mean to release.
        """,
        None,
        None,
    ),
    (
        "screen-waitready", "TUI screens", "Wait for ready after apply",
        "Check the Ready condition of applied objects and wait with a timeout.",
        """
        After a successful `kubectl apply`, the Done screen shows
        `w: wait for ready`. Press `w` to open the Wait for ready screen.

        crdforge reads the manifest, finds each named resource, and runs
        `kubectl get` for it. It then reads `status.conditions`:

        - `Ready=True` (or `Available=True`) means ready.
        - `Ready=False` (or `Pending`, `ContainerCreating`) means pending;
          the reason and message are shown.
        - `deletionTimestamp` set means deleting; this counts as not ready.
        - A Pod with phase `Running` or `Succeeded` counts as ready.
        - An object with no conditions and no status counts as ready once it
          exists.

        Keys:

        - `r` checks the Ready state once.
        - `w` polls until every resource is Ready or `wait_timeout` seconds
          pass (default 60). Polling uses `kubectl get`, so it needs a
          reachable context.
        - `↑` / `↓` scroll the condition list.
        - `Esc` returns to the Done screen.

        The screen shows each resource, its state, the reason, and its
        conditions. If the timeout ends first, it says how many seconds
        passed and marks the resources that are not Ready. Raise or lower
        `wait_timeout` in `config.toml` as needed.
        """,
        None,
        None,
    ),
    (
        "screen-rbac-can-i", "TUI screens", "RBAC can-i check",
        "Ask the API server whether the current user may do an action.",
        """
        Open **Cluster → RBAC** (shortcut `r`) and press `i`. A small prompt
        opens. Type a request in this form:

        ```text
        verb resource [name] [-n namespace] [--subresource=name]
                      [--as user] [--as-group group]
        ```

        Examples:

        - `get pods`
        - `create deployments.apps web -n prod`
        - `delete secrets -n default`
        - `patch pods/log app-0 -n prod --subresource=log`
        - `get configmaps --as system:serviceaccount:prod:worker`

        Press `Enter`. crdforge runs `kubectl auth can-i` with the selected
        context and shows the result on the Done screen:

        - **✓ Allowed** — the output starts with `yes`.
        - **✗ Not allowed** — the output starts with `no`. Check the
          RoleBindings and ClusterRoleBindings, or ask a cluster admin.

        Press `r` on the result to return to the RBAC screen. The check does
        not change anything in the cluster. The raw kubectl output is kept on
        the result screen.
        """,
        None,
        None,
    ),
    (
        "screen-stacks", "TUI screens", "Saved stacks and bundles",
        "Save related manifests as one stack and apply them in order.",
        """
        A stack is a saved, ordered list of manifest files. Use it for a group
        that must be applied together, such as a Namespace, a Secret, and the
        custom resource that uses them.

        ## Add manifests

        1. Open **Manifests → Manifest library**.
        2. Pick a saved manifest and press `s`.
        3. Type a stack name. Use an existing name to add to it, or a new name
           to create the stack.

        You can also open **Tools → Stacks** (shortcut `a`), press `n` to
        create an empty stack, then press `s` on a stack and type a manifest
        path.

        ## Apply, edit, remove

        - `Enter` or `v` expands the stack and shows its paths in order.
        - `a` applies the stack's manifests in saved order. When
          `server_dry_run` is true, crdforge dry-runs every file first. It
          stops on the first failure and adds the **Why it failed** block.
        - Each real apply is written to the local change log.
        - `x` twice removes the last manifest from the stack.
        - `d` twice deletes the whole stack.
        - `r` reloads the list.

        Stacks are stored as `.stacks.json` next to `config.toml`. Paths are
        absolute. Missing files are marked `[missing]` and block the apply.
        """,
        None,
        None,
    ),
    (
        "feature-copy-redact", "TUI screens", "Copy formats and Secret masking",
        "Copy a manifest as kubectl commands, Kustomize, Argo CD, or masked YAML.",
        """
        Press `Y` in the browser or on the Generate screen. A picker opens with
        these formats:

        - **YAML (clean manifest)** — the current manifest as YAML.
        - **YAML with Secret values masked** — Secret `data` and `stringData`
          values become `******`. Key names and the Secret `type` stay.
        - **kubectl commands** — a `kubectl apply -f -` heredoc with the
          manifest on standard input. It adds `--context` when you picked a
          context.
        - **Kustomize kustomization.yaml** — a small kustomization that points
          to the manifest file. It adds `namespace` when all documents share
          one namespace.
        - **Argo CD Application** — an Application that points at the manifest
          folder. Replace the `repoURL` placeholder with your Git URL.

        Pick a format with `↑` / `↓` and press `Enter`. crdforge copies the
        text to the clipboard and closes the picker.

        The masked YAML format is for sharing. It keeps key names so readers
        still see which keys the Secret needs, but it removes the values.

        For files, use `crdforge redact FILE` to print masked YAML, or add
        `--out FILE` to write it.
        """,
        None,
        None,
    ),
    (
        "screen-deleteimpact", "TUI screens", "Delete impact check",
        "See which objects depend on a resource before you delete it.",
        """
        On the Cluster resources screen, pick a row and press `I`. The Delete
        impact screen lists objects that depend on the selected resource. The
        checks include:

        - **Namespace** — common objects in that namespace.
        - **Node** — pods that run on the node.
        - **StorageClass** — PVCs that use it.
        - **PVC** — pods that mount it.
        - **PV** — PVCs bound to it.
        - **Secret / ConfigMap** — pods that read it, and ServiceAccounts that
          pull images with the Secret.
        - **ServiceAccount** — pods that run as it.
        - **Service** — Ingresses that route to it.
        - **Deployment / StatefulSet / DaemonSet** — pods selected by it.
        - **CRD** — custom resources of that kind.

        Keys: `↑` / `↓` scroll, `r` runs the check again, `Esc` returns to the
        resource list.

        The normal delete still uses `d` twice. On the first `d`, crdforge
        runs the impact check and shows a short summary in the footer. If
        objects depend on the resource, the message says how many and names
        the first few. Press `I` to read the full list before the second `d`.

        This check is a guide. It uses common reference rules. Controllers and
        custom operators can have other links.
        """,
        None,
        None,
    ),
    (
        "screen-quota", "TUI screens", "Namespace quota view",
        "Show ResourceQuota usage and hard limits per namespace.",
        """
        Press `Q` on the root menu, or open **Cluster → Quotas**. crdforge
        reads `ResourceQuota` objects with one `kubectl get resourcequotas -A`
        call and shows `status.used` against `status.hard` for each resource.

        Each quota shows a level:

        - **ok** — below 80% of the hard limit.
        - **warn** — 80% to 99%.
        - **full** — 100% or more.
        - **unknown** — the values could not be compared.

        Each resource row shows the used value, the hard limit, the percent,
        and a small bar. CPU millicores, memory and storage units (`Ki`, `Mi`,
        `Gi`, and others), and plain counts are parsed and compared.

        Keys: `↑` / `↓` pick a quota, `n` cycles the namespace filter, `r`
        refreshes the data, and `Esc` goes back.

        To fix a full quota, free unused objects in the namespace or ask a
        cluster admin to raise the ResourceQuota.
        """,
        None,
        None,
    ),
    (
        "screen-drift", "TUI screens", "Folder drift view",
        "Compare all saved manifests in a folder with the live cluster.",
        """
        Press `g` on the root menu, or open **Tools → Folder drift**. crdforge
        reads every saved manifest in `save_dir` and runs `kubectl diff` for
        each file.

        The header shows counts:

        - **in sync** — no differences.
        - **changed** — the live object differs from the file.
        - **missing** — the object does not exist in the cluster.
        - **error** — the diff command failed.

        Keys: `↑` / `↓` pick a file, `Enter` or `v` opens the diff on the Done
        screen, `r` scans the folder again, and `Esc` goes back.

        The scan is read-only. It does not apply or change anything. From the
        CLI, use `crdforge drift [DIR]` for the same status list.
        """,
        None,
        None,
    ),
    (
        "cmd-doctor", "CLI commands", "crdforge doctor",
        "Check the local setup before you use cluster features.",
        """
        ```sh
        crdforge doctor
        crdforge doctor --context prod
        ```

        `crdforge doctor` checks:

        - The Python version (3.9 or newer).
        - The config file parses, and the config folder is writable.
        - `kubectl` and `helm` are on `PATH`.
        - A kubeconfig context is selected.
        - The cluster answers `kubectl get --raw=/version`.
        - `kubectl auth can-i list pods` for the selected context.
        - `save_dir` exists and is writable (a missing folder is a warning).

        Each line starts with `[OK]`, `[WARN]`, or `[FAIL]`. Warnings do not
        fail the command. Any `[FAIL]` sets exit code 1.

        Use it first when a cluster screen reports an error. It separates a
        missing tool or bad config from a cluster or permission problem.
        """,
        None,
        None,
    ),
    (
        "cmd-redact", "CLI commands", "crdforge redact",
        "Print a manifest with Secret values masked.",
        """
        ```sh
        crdforge redact secret.yaml
        crdforge redact secret.yaml --out masked.yaml
        ```

        `crdforge redact FILE` reads one manifest file, masks `data` and
        `stringData` values in every `Secret` document, and prints the YAML.
        Key names and the Secret `type` stay visible. Other kinds are printed
        unchanged.

        With `--out FILE`, the masked YAML goes to that file instead of the
        terminal. Use it before you share a manifest, open an issue, or attach
        output to a report.

        The same masking is in the browser and Generate screen: press `Y` and
        pick **YAML with Secret values masked**.
        """,
        None,
        None,
    ),
    (
        "cmd-drift", "CLI commands", "crdforge drift",
        "Compare saved manifests in a folder with the live cluster.",
        """
        ```sh
        crdforge drift
        crdforge drift ./manifests
        crdforge drift --context prod
        ```

        `crdforge drift [DIR]` scans every `.yaml`, `.yml`, and `.json`
        manifest in `DIR` (default: `save_dir`) and runs `kubectl diff` for each
        file. It prints one line per file with `in-sync`, `changed`, `missing`,
        or `error`, then a short count summary.

        The command is read-only. It does not apply or change anything. Use
        **Tools → Folder drift** (shortcut `g`) for the interactive view.
        """,
        None,
        None,
    ),
    (
        "feature-watch", "TUI screens", "Auto-refresh watch mode",
        "Refresh Dashboard, Resources, Events, and Quotas every 2 seconds.",
        """
        Press `W` on the Cluster dashboard, Cluster resources, Cluster events,
        or Namespace quotas screen. crdforge toggles watch mode and refreshes
        the current screen every 2 seconds. The title and footer show
        `WATCH ON` while it is active.

        Watch mode is a screen toggle. It turns off when you leave the screen.
        It is off by default, so normal navigation never does background
        cluster calls.

        Keys: `W` toggles watch mode. The normal `r` key still refreshes once.
        """,
        None,
        None,
    ),
    (
        "screen-portforwards", "TUI screens", "Port-forward manager",
        "List, stop, and copy background kubectl port-forward commands.",
        """
        Press `P` on the root menu or on the Cluster resources screen, or open
        **Tools → Port forwards**.

        Every port-forward started from **Resources** with `p` is saved in
        `.portforwards.json` next to `config.toml`. The manager shows:

        - running or stopped state
        - process ID
        - kind, name, namespace, context, and local:remote ports
        - the kubectl command and log file path

        Keys:

        - `↑` / `↓` pick an entry
        - `d` or `x` stop the selected port-forward
        - `c` copy the kubectl command
        - `C` remove stopped entries
        - `r` reload the list
        - `Esc` back

        Stopping a port-forward sends SIGTERM to the background process. It
        does not change any Kubernetes object.
        """,
        None,
        None,
    ),
    (
        "screen-services", "TUI screens", "Services",
        "Git hosting, object storage, secret managers, and container registry.",
        """
        Press `S` on the root menu, or open **System → Services**. The screen
        shows which local tools and settings are ready for each service:

        - **Git hosting** — `git`, `git_repo_url` or `argocd_repo_url`, and
          Git token/SSH key settings
        - **Object storage** — `aws`, `mc`, `rclone`, `gsutil`, or `azcopy` and
          `storage_bucket`/`storage_prefix` or `CRDFORGE_STORAGE_DEST`
        - **Secret managers** — `vault`, `aws`, `az`, or `op`
        - **Container registry** — `skopeo`, `crane`, or `docker`

        Keys:

        - `g` write a GitOps bundle: copies saved manifests, writes
          `kustomization.yaml`, and writes an Argo CD `application.yaml`. It
          uses `argocd_repo_url`, `argocd_project`, and `argocd_path`. Secret
          values are masked when `redact_on_export` is true.
        - `u` upload a file to object storage with `aws s3 cp`, `mc cp`,
          `rclone copyto`, `gsutil cp`, or `azcopy copy`
        - `o` upload a folder recursively; `t` archive the folder as tar.gz
          and upload the archive
        - `v` commit and push the folder with Git
        - `i` import a Secret from Vault, AWS Secrets Manager, Azure Key Vault,
          or 1Password and save a Kubernetes Secret manifest in `save_dir`
        - `c` check an image tag with `skopeo inspect`, `crane digest`, or
          `docker manifest inspect`
        - `r` refresh the service status

        Set `notify_webhook` to send a JSON POST when an apply, stack apply,
        Helm apply, or wait-for-ready fails. Slack, Teams, and Discord webhook
        URLs accept the `text`/`content` fields.
        """,
        None,
        None,
    ),
    (
        "feature-editor", "TUI screens", "External editor",
        "Open saved or generated YAML in your own editor.",
        """
        Set `editor` in `config.toml` to the command that opens your editor,
        for example `editor = "nvim"` or `editor = "code --wait"`. When
        `editor` is empty, crdforge uses `VISUAL`, then `EDITOR`, then a small
        fallback list (`nano`, `vi`, `vim`, or `notepad` on Windows).

        Open the external editor from:

        - **Manifest library** — press `e` on a saved manifest.
        - **CRD editor** — press `E` to save the current manifest and edit it
          externally. crdforge reloads the file when the editor closes.
        - **Generate screen** — press `E` to save and edit the generated file.

        The external editor runs in the terminal while crdforge is paused. When
        the editor exits, crdforge redraws the screen.
        """,
        None,
        None,
    ),
    (
        "cmd-services", "CLI commands", "crdforge services",
        "GitOps export, uploads, secret import, and registry checks from the shell.",
        """
        ```sh
        crdforge services status
        crdforge services git-export ./manifests --out ./gitops --name my-app
        crdforge services git-push ./my-repo --message "Update manifests"
        crdforge services upload ./backups/backup.tar.gz --dest s3://bucket/crdforge/
        crdforge services import-secret vault secret/app my-secret default
        crdforge services check-image ghcr.io/example/app:1.2.3
        ```

        `status` shows which service tools and settings are ready. The other
        commands call the installed CLI (`git`, `aws`/`mc`/`rclone`/`gsutil`/
        `azcopy`, `vault`/`aws`/`az`/`op`, `skopeo`/`crane`/`docker`) and print
        the command result. Missing tools return a clear error.

        For uploads, `--dest`, `storage_bucket`, or `CRDFORGE_STORAGE_DEST` is
        required. For Git export, set `argocd_repo_url`, `argocd_project`, and
        `argocd_path` in `config.toml`.
        """,
        None,
        None,
    ),
    (
        "feature-roles", "TUI screens", "Roles and access",
        "Choose a role at startup; each role limits screens, CRD sections, and CLI tools.",
        """
        When crdforge starts without a preset role, it shows a role picker:

        | Role | Access |
        | --- | --- |
        | **All** | Every screen, CRD section, and CLI tool |
        | **Cluster Admin** | Every screen, CRD section, and CLI tool |
        | **SRE** | All screens except RBAC, plugins, and profiles; all sections and tools |
        | **DevOps** | Manifest, tools, and system screens; platform sections; platform tools |
        | **Developer** | Manifest and tools screens; app sections; kubectl, helm, kind, jq, yq |

        Press `↑`/`↓`, a number `1`-`5`, or `Enter` to choose. Press `R` on the
        root menu to change role later. Search results, CRD ecosystems, and
        CLI builders are filtered by the selected role.

        Set a preset role in `config.toml` with `role = "developer"`, or pass
        `crdforge --role developer`. Set it from the shell with
        `crdforge role developer`; use `crdforge role` to show the current
        preset. The role picker is skipped when a preset exists.
        """,
        None,
        None,
    ),
    (
        "feature-storage-git", "TUI screens", "Storage and Git saves",
        "Upload charts and manifests as folders or tar.gz, and version them with Git.",
        """
        Object storage and Git work for both Helm charts and single manifests.

        | Screen | Key | Action |
        | --- | --- | --- |
        | Helm chart builder | `U` | Write chart and upload its folder recursively |
        | Helm chart builder | `T` | Write chart and upload it as tar.gz |
        | Helm chart builder | `G` | Write chart and commit/push its folder with Git |
        | CRD editor / Generate | `T` | Save manifest and upload it to object storage |
        | CRD editor / Generate | `G` | Save manifest and commit/push it with Git |
        | Manifest library | `T` / `G` | Upload / Git commit the selected manifest |
        | Services screen | `o` / `t` / `v` | Upload folder / upload folder tar.gz / Git push |

        Configure object storage with `storage_endpoint`, `storage_region`,
        `storage_bucket`, `storage_prefix`, `storage_access_key`,
        `storage_secret_key`, and `storage_tool`. Configure Git with
        `git_repo_url`, `git_remote_name`, `git_branch`, `git_username`,
        `git_token`, `git_author_name`, `git_author_email`,
        `git_ssh_key_file`, and `git_auto_commit`.

        From the shell:

        ```sh
        crdforge services upload ./helm-chart --dest s3://bucket/charts/
        crdforge services upload ./helm-chart --tar --dest s3://bucket/charts/
        crdforge services upload ./db.yaml --dest s3://bucket/manifests/
        crdforge services git-push ./manifests --message "update"
        ```

        With `git_auto_commit = true`, a successful upload also commits and
        pushes the source folder.
        """,
        None,
        None,
    ),
    (
        "guide-web-users", "Containers and deployment", "Login, users, and per-user config",
        "SQLite users, SHA-512 passwords, private homes, web login, and container config editor.",
        """
        The web pages can require login (`auth_required = true`, or
        `CRDFORGE_AUTH_REQUIRED=1` in the container). The SQLite database has
        `users` (username, password hash, role, address, home), `user_configs`
        (each user's TOML config), and `sessions`.

        Passwords use SHA-512. Every new user gets a private `0700` home folder
        under `users_home` on the persistent volume. The user's address and
        home path are stored in the database.

        User commands work without login (CLI and `docker exec`/`kubectl exec`):

        ```sh
        /crdforge user add alice --password secret --role devops --address alice@example.com
        /crdforge user list
        /crdforge user show alice
        /crdforge user set-role alice sre
        /crdforge user set-address alice ops@example.com
        /crdforge user passwd alice --password newsecret
        /crdforge user config alice
        /crdforge user config alice --set storage_bucket=my-bucket
        /crdforge user config alice --edit
        /crdforge user home alice
        /crdforge user delete alice
        ```

        Web routes:

        - `/login` — login page; `/api/login` and `/api/logout`
        - `/config` — config editor. Logged-in users load and save their own
          TOML config in SQLite (`/api/user/config`)
        - `/admin` — user management: add, delete, change role/address,
          reset password, and view homes (`/api/users`)

        Web sections and kinds are filtered by the user's role. Set a preset
        role for `All`, `Cluster Admin`, `SRE`, `DevOps`, or `Developer` with
        `crdforge role ROLE` or `crdforge --role ROLE`.
        """,
        None,
        None,
    ),
    (
        "guide-deploy-chart", "Containers and deployment", "Deployment Helm chart",
        "Deploy crdforge with Deployment, Service, PVC, ConfigMap, Secret, Ingress, Gateway API, and detailed values.",
        """
        The repository includes a production-ready chart at `charts/crdforge`.
        It installs:

        - `Deployment` running the crdforge container (ttyd TUI + web UI)
        - `Service` with web port `8999` and TUI port `7681`
        - `PersistentVolumeClaim` at `/work` for SQLite, user homes, manifests
        - `ConfigMap` with the generated `config.toml`
        - `Secret` for storage access keys and Git credentials
        - `ServiceAccount`
        - `Ingress` for web and TUI hosts (websocket timeouts included)
        - Gateway API `Gateway` and `HTTPRoute` resources (web and TUI hosts)

        Install with sample values:

        ```sh
        helm install crdforge charts/crdforge \
          --set ingress.enabled=true \
          --set ingress.web.host=crdforge.example.com \
          --set ingress.tui.host=tty.example.com
        ```

        Or enable Gateway API:

        ```sh
        helm install crdforge charts/crdforge \
          --set gateway.enabled=true \
          --set gateway.className=nginx \
          --set gateway.web.hostname=crdforge.example.com \
          --set gateway.tui.hostname=tty.example.com
        ```

        `values.yaml` controls image, ports, auth, persistence, ConfigMap
        settings, secrets, resources, probes, security contexts, ingress, and
        gateway. The pod runs as uid/gid `1000` with `fsGroup: 1000`. Set
        `storageAccessKey`, `storageSecretKey`, `gitToken`, `gitSshKey`, and
        other secret values under `secrets`, or use `secrets.existingSecret`.

        After install, create the first login user:

        ```sh
        kubectl exec -it deploy/crdforge -- /crdforge user add admin --password 'CHANGE-ME' --role all
        ```
        """,
        None,
        None,
    ),
]

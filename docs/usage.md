# Usage

## Command line

```text
crdforge [OPTIONS] [COMMAND] [ARGS]...
```

With no command, `crdforge` opens the interactive TUI menu.

| Command | Purpose |
| --- | --- |
| `crdforge` | Open the TUI. |
| `crdforge edit FILE` | Import a manifest and open it in the TUI. Writes back to the same path by default. |
| `crdforge edit chart DIR` | Load an existing Helm chart into the Helm screen. Writes back to the same chart directory by default. Also works as `crdforge edit helm DIR` or `crdforge helm edit DIR`. |
| `crdforge refresh [--out DIR]` | Re-download bundled CRD schemas. Default folder comes from `refresh_dir` in config. Maintainer task. |
| `crdforge helm init [OUT] [--name NAME]` | Create an empty Helm chart folder. Default `OUT` is `.`, default name is `crdforge-chart`. |
| `crdforge config` | Print the effective TOML configuration and its file path. |
| `crdforge config edit` | Create (if needed) and open `~/.config/crdforge/config.toml` in an editor, then validate it. |
| `crdforge doc` | Browse the documentation in the terminal. |
| `crdforge doc --web` | Start the interactive docs website on port 8999 (`web_port`) and open it. |
| `crdforge lint FILE...` | Lint YAML manifests offline (errors, warnings, notes; `--strict` fails on warnings too). |
| `crdforge report [--format md\|html] [--out FILE]` | Export a cluster report (resources, health, security, RBAC). |
| `crdforge doctor [--context NAME]` | Check the local setup, context, cluster access, and permissions. |
| `crdforge redact FILE [--out FILE]` | Print a manifest with Secret `data` and `stringData` values masked. |
| `crdforge drift [DIR] [--context NAME]` | Compare saved manifests in a folder with the live cluster. |
| `crdforge services status` | Show ready tools and settings for the four services. |
| `crdforge services git-export [DIR] [--out DIR] [--name NAME]` | Write saved manifests, `kustomization.yaml`, and an Argo CD Application. |
| `crdforge services git-push [DIR] [--message MSG] [--remote NAME] [--branch NAME]` | Commit and push a Git repository folder. |
| `crdforge services upload FILE [--dest DEST] [--tool NAME]` | Upload a file to object storage. |
| `crdforge services import-secret PROVIDER REF [--name NAME] [--namespace NS] [--out FILE]` | Fetch a secret and write a Kubernetes Secret manifest. |
| `crdforge services check-image IMAGE [--tool NAME]` | Check an image in its registry. |
| `crdforge helm render DIR [--release NAME]` | Render a downloaded Helm chart with `helm template` and list manifests. |
| `crdforge --version` | Print the version. |
| `crdforge --help` | Show the command list. Each subcommand also has `--help`. |

The editor for `config edit` is taken from `$VISUAL`, then `$EDITOR`, then the
first available of `nano`, `vi`, and `vim` (or `notepad` on Windows).

## Documentation commands

`crdforge doc` opens a two-pane terminal browser. Each command, screen, key,
editor, config key, and module has its own page. Press `/` to search, `Tab` or
`Enter` to read the page, `w` to open the web version, and `q` to quit. When
stdout is not a terminal, it prints the selected page as plain text.

| Option | Meaning |
| --- | --- |
| `crdforge doc --page ID` | Open or print one page by id |
| `crdforge doc --list` | List all page ids, categories, and titles |
| `crdforge doc --web` | Start the FastAPI docs server |
| `--port N` | Override `web_port` from config for this run |
| `--host HOST` | Bind address for `--web` (default `127.0.0.1`) |
| `--no-open` | Print the URL without opening a browser |

The web page has TUI-style pages, short animated terminal demos, and live
interactive examples: a mini TUI backed by real schemas and the emitter, a
config editor, a kubectl command builder, a Helm template playground, and kind
search over all 381 bundled kinds. The same page is at `http://127.0.0.1:<web_port>/`.

## Docker

`Dockerfile` builds a container with two web services:

- port `7681`: the main crdforge web page (`/login`, `/editor`, `/dashboard`, `/config`, `/admin`, and docs)
- port `8999`: the same crdforge web page with the same login required

Use `http://localhost:7681/` or `http://localhost:8999/`. Both open the login
page first. Each user edits their own config at `/config`.

```sh
docker build -t crdforge .
docker run --rm -p 7681:7681 -p 8999:8999 crdforge
```

See [docker.md](docker.md) for ports, environment variables, and volumes.

## TUI screens

The app has these screens:

1. **Menu** — root section selector with four groups: **Manifests**, **Cluster**,
   **Tools**, and **System**. They hold CRDs, Helm, the saved manifest library,
   and import; the dashboard, resources, events, and logs; CLI Tools, contexts,
   history, and the image puller; backups and the deployment diagram. CRDs opens
   the ecosystem list, then resource kinds (including Kubeadm and Node
   Configurations). CLI Tools opens the builders for `kubectl`, `cilium`,
   `vault`, `cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`,
   and `helm`.
2. **Browser** — the field tree for one resource, with a documentation/render
   pane.
3. **Generate** — shows the final YAML and an editable save path.
4. **Done** — confirms the written path and shows command output. After a
   failed apply it adds a **Why it failed** explanation. After a successful
   apply, `w` opens the **Wait for ready** screen.

6. **Helm** — chart file list with a preview pane.

### Menu keys

| Key | Action |
| --- | --- |
| `↑` / `↓` | Move selection. |
| `Enter` | Open an area, ecosystem, kind, tool, or the Helm builder. |
| `/` | Search kinds, ecosystems, tools, and Helm. Inside an ecosystem, search only that ecosystem. |
| `x` | Open the kubeconfig context selector. |
| `l` | Open the log reader for the active context. |
| `i` | Import a live object from the active context. |
| `h` | Open command history. |
| `b` | Open backups. |
| `e` | Open cluster events. |
| `d` | Open the deployment diagram. |
| `p` | Open the image puller. |
| `k` | Open the cluster security check. |
| `n` | Open node health, cordon, and drain. |
| `t` | Open ingress and certificate expiry view. |
| `v` | Open PVC and storage view. |
| `r` | Open the RBAC visualizer (`i` runs a `kubectl auth can-i` check there). |
| `y` | Open the NetworkPolicy builder. |
| `u` | Open plugins. |
| `m` | Open config profiles. |
| `c` | Open the local change log of applies. |
| `j` | Open the stuck finalizer manager. |
| `Q` | Open the namespace quota view. |
| `a` | Open saved stacks and bundles. |
| `g` | Open the folder drift view. |
| `F1` | Open the scrollable key-binding helper (works everywhere; `?` works when not typing). |
| `s` | Open the queued-document picker. |
| `f` | Toggle wide and centered layout. |
| `Esc` | Go back one level: ecosystem → CRDs → root, or CLI Tools → root. At the root it quits. |
| `q` | Quit. |

While searching: type to filter, `Enter` opens the selected match, `Esc`
closes search.

### Image puller keys

| Key | Action |
| --- | --- |
| `↑` / `↓` | Move between images. |
| `a` | Add an image to pull and re-tag. |
| `d` | Delete the selected image (press twice). |
| `L` | Edit registry login credentials (`image_registry_credentials`). |
| `N` | Edit nodes for SSH pulls (`image_pull_nodes`). |
| `t` | Pull status report for local images. |
| `c` / `C` | Copy the local / SSH pull script. |
| `S` | Run pulls on every configured node over SSH. |
| `g` | Toggle digest pinning for pulled images. |
| `m` | Edit mirror registries; saved to `image_mirrors`. |
| `c` | Copy the full pull script. |
| `y` | Copy commands for the selected image. |
| `p` / `P` | Run the selected image / all images on this node. |
| `r` | Reload config and rebuild the plan. |
| `Esc` / `q` | Back. |

### Browser keys

| Key | Action |
| --- | --- |
| `↑` / `↓` | Move through tree rows. |
| `Enter` / `→` | Edit a value or expand an object/array. |
| `←` | Collapse the current branch. |
| `/` | Search paths and schema fields. |
| `n` | Jump to the next match of the last search. |
| `x` | Clear the selected value. |
| `d` | Delete the selected array item. |
| `y` / `p` | Copy the selected array item or list, then paste it. |
| `Y` | Copy the manifest in other formats (kubectl, Kustomize, Argo CD, masked YAML). |
| `u` / `U` | Undo / redo value changes. |
| `i` | Import a live object from the active context. |
| `k` | On the Secret kind: open the base64 secret helper. |
| `V` | On the Secret kind: open the decoded Secret view (reveal/copy values). |
| `M` | Open the deployment diagram view. |
| `o` | Queue the current document and start another. |
| `s` | Pick a queued document to edit. |
| `c` | Toggle documentation comments in the output. |
| `v` | Cycle the right pane: help, live YAML render, hover help, hidden. |
| `Tab` | In render view, focus the render pane for scrolling. |
| `g` | Open the Generate screen (or write the chart in Helm mode). |
| `f` | Toggle layout size. |
| `q` | Quit. |

In Helm mode, the browser adds:

| Key | Action |
| --- | --- |
| `t` | Open the raw Helm template editor for this document. |
| `H` | Edit `values.yaml`. |
| `C` | Edit `Chart.yaml`. |
| `R` | Edit release values. |
| `[` / `]` | Cycle chart views. |
| `Esc` / `b` | Stage the current document and return to the Helm chart. |

### Value editors

- **Text input** — for strings, integers, numbers, quantities, free-form YAML,
  and template values. `Enter` saves, `Esc` cancels. Press `|` in an empty
  single-line field to switch to multi-line mode. `Tab` accepts autocomplete in
  Helm modals. In multi-line modals, `Tab` inserts indentation and `Enter`
  auto-indents after lines ending in `:`.
- **Enum picker** — `↑`/`↓` pick, `Enter` saves. In enums and booleans inside a
  Helm-directed document, press `t` to type a custom value or template.
- **List/map editor** — `Enter` edits or adds an item, `d` removes an item,
  `Esc` closes. Stages are shown at the bottom (`enter new key`, `enter value`,
  `editing value — empty removes`).

For policy kinds (`ValidatingAdmissionPolicy`, `MutatingAdmissionPolicy`), the
`expression` and `messageExpression` fields show CEL snippets. Press `Tab` to
cycle CEL variable snippets.

### Generate screen

| Key | Action |
| --- | --- |
| `Enter` | Save the file to the shown path. |
| `A` | Save, then run `kubectl apply` on the active context. |
| `D` | Save, then run `kubectl diff` on the active context. |
| `Y` | Copy the manifest in other formats (or with Secret values masked). |
| `↑` / `↓`, `PgUp` / `PgDn` | Scroll the preview. |
| editing keys | Change the save path. |
| `Esc` | Back to the browser. |

The default save path is `save_dir` plus the file name: `metadata.name.yaml`,
`KIND.yaml` when no name is set, or `manifest.yaml` for multi-document output.
When a file was opened with `crdforge edit`, the same path is used.

### Done screen

`↑` / `↓`, `PgUp` / `PgDn` scroll long apply or diff output. `r` returns to
the browser (or Helm), `g` returns to the Generate screen when it exists, and
`q` or `Esc` quits.

### Stacks, quotas, drift, and delete impact

| Screen | Key | Action |
| --- | --- | --- |
| Manifest library | `s` | Add the selected manifest to a stack. |
| Tools → Stacks (`a`) | `n` / `s` | Create a stack / add a manifest path. |
| Tools → Stacks (`a`) | `a` | Dry-run and apply all stack manifests in order. |
| Tools → Stacks (`a`) | `Enter` | Expand or collapse the paths. |
| Tools → Stacks (`a`) | `x` twice / `d` twice | Remove the last path / delete the stack. |
| Cluster → Quotas (`Q`) | `n` | Cycle the namespace filter. |
| Cluster → Quotas (`Q`) | `r` | Refresh quota usage. |
| Tools → Folder drift (`g`) | `Enter` / `v` | Show the diff for the selected file. |
| Tools → Folder drift (`g`) | `r` | Run `kubectl diff` for every manifest again. |
| Cluster resources | `I` | Run the delete impact check for the selected row. |

Stacks are saved in `.stacks.json` next to `config.toml`. Folder drift scans
the files in `save_dir`, or `drift_dir` when it is set, and never changes the
cluster.

### Watch mode, port forwards, external editor, and services

| Screen | Key | Action |
| --- | --- | --- |
| Dashboard / Resources / Events / Quotas | `W` | Toggle watch mode (refresh every 2 seconds). |
| Root menu / Resources | `P` | Open the port-forward manager. |
| Port-forward manager | `d` / `x` | Stop the selected background port-forward. |
| Port-forward manager | `c` / `C` | Copy its command / clear stopped entries. |
| Manifest library | `e` | Open the selected file in the external editor. |
| Browser / Generate | `E` | Save and edit the current manifest externally; reload after edit. |
| Root menu / System → Services (`S`) | `g` | Export a GitOps bundle from `save_dir`. |
| Services (`S`) | `u` / `i` / `c` | Upload a file / import a Secret / check an image. |

Port-forwards are saved in `.portforwards.json`. Services use installed CLIs
and standard environment values: `CRDFORGE_STORAGE_DEST` or `S3_BUCKET` for
uploads, and `notify_webhook` for failure notices. Copy keys work the same
way: `E` is the external editor and `e` is the library editor shortcut.

`crdforge doctor` checks the setup from the shell. `crdforge redact FILE`
prints masked Secret YAML. `crdforge drift [DIR]` prints the folder drift
list.


### Roles, storage saves, and Git

At startup, choose **All**, **Cluster Admin**, **SRE**, **DevOps**, or
**Developer** with `↑`/`↓`, a number `1`-`5`, or `Enter`. `R` on the root menu
changes the role. Set a preset with `crdforge role developer`,
`crdforge --role developer`, or `role = "developer"` in config.

| Screen | Key | Action |
| --- | --- | --- |
| Helm chart builder | `U` | Write chart and upload its folder to object storage. |
| Helm chart builder | `T` | Write chart and upload it as tar.gz. |
| Helm chart builder | `G` | Write chart and Git commit/push its folder. |
| CRD editor / Generate | `T` / `G` | Save manifest and upload / Git commit/push. |
| Manifest library | `T` / `G` | Upload / Git commit the selected manifest. |
| Services screen | `o` / `t` / `v` | Upload folder / upload folder tar.gz / Git push. |

Container login and user commands work from the shell without access control:

```sh
docker exec -it crdforge /crdforge user add alice --password secret --role devops --address alice@example.com
docker exec -it crdforge /crdforge user list
docker exec -it crdforge /crdforge user set-role alice sre
docker exec -it crdforge /crdforge user config alice --set storage_bucket=my-bucket
docker exec -it crdforge /crdforge user config alice --edit
docker exec -it crdforge /crdforge user passwd alice --password newsecret
docker exec -it crdforge /crdforge user delete alice
```

Main web page (ports `7681` and `8999` in Docker): `/login` is the main crdforge login
page. After login, `/config` edits your own TOML config and saves it to your
account, `/editor` edits manifests and Helm charts, `/dashboard` shows teams,
and `/admin` manages users and groups. Each user's config and role persist in
SQLite.

The `/editor` workspace follows the TUI by role. Use the hamburger menu for
sections, CRD ecosystems, and actions; the toolbar on top has the actions for
the current section. Every TUI screen has a web view:

- **Manifests:** editor, CRD Browser, Helm Builder, Manifest Library, Import.
- **Cluster:** overview, Resources, Events, Logs, Security, Nodes, Ingress,
  Storage, RBAC, Network Policy, Finalizers, Resource Quotas.
- **Tools:** CLI Tools, Contexts, Port Forwards, History, Changelog, Image
  Puller, Stacks, Folder Drift.
- **System:** Backups, Deployment Diagram, Plugins, Profiles, Services.

Use **Contexts** to pick the cluster context for the editor. Cluster screens
show a `ctx:` chip for the active context. Destructive actions ask for
confirmation first. CLI Tools and Plugins can copy a command, or run it with a
confirmation. The Diagram screen builds boxes, Mermaid text, and can save PNG
and Mermaid files. In the YAML and template editors:

- Autocomplete opens under the cursor like an editor panel. Use `↑`/`↓` to
  move, `Tab` to accept, `Enter` to accept and add a new line, and `Esc` to
  close. `Ctrl+Space` opens suggestions manually.
- The shadow (dim ghost text) shows CRD fields you can fill. It follows the
  current path, suggests next fields, shows `- ` for list items, and then
  replaces that with the item fields after you type `- `.
- In Helm templates, `.Values` paths, variables, `.Release`/`.Chart` fields,
  functions, and `end`/`else` autocomplete. Typing a full block opener adds a
  matching `{{ end }}` on the next line; deleting the opener removes it.
- Annotations and labels autocomplete known keys and values.
- The help panel shows the description, type, required flag, allowed values,
  default, and child fields for the current shadow. Toggle it with **Help**.
  Toggle autocomplete with **Auto**.

### CLI Tools builders

Open **CLI Tools** on the root menu, then pick a builder: `kubectl`, `cilium`,
`vault`, `cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, `helm`, `kind`, `jq`, `yq`, or `kubeadm`. All builders share one wizard and return to the
CLI Tools list when you quit.

The `kubectl` wizard steps are action, kind, name, flags, extra arguments (or
the exec command), review, and custom command (when `custom` is chosen). Apply
skips kind and name and prefills `-f` with the manifest path from the editor.
On Helm, `A` applies the chart to the active context with `helm upgrade
--install` and keeps the generated chart files. Other tools use action, flags,
extra arguments, review, and a `custom` action
that accepts a free-form command tail; CNPG commands are emitted as
`kubectl cnpg …`, Argo CD actions as `argocd …`, and Rollouts actions as
`kubectl argo rollouts …`.

- Pick with `↑`/`↓` and `Enter`.
- In the flag list: `Enter`/`e` sets, toggles, or edits, `d`/`x` clears a
  flag, `Tab` moves on, `q` returns to the CLI Tools list.
- Output format offers `yaml`, `json`, `wide`, `name`, `jsonpath…`, and
  `custom…`. The JSONPath helper has templates and a cheatsheet; press `t` or
  `Enter` to insert one.
- Review screen: `c` or `Enter` copies the command to the clipboard, `r` runs
  it in a shell, `e` goes back to flags, `Esc` goes back, `q` returns to the
  CLI Tools list.
- Required flags show warnings, for example a missing endpoint ID, Vault path,
  CNPG backup, or Argo CD application name.

The builder shows the current Kubernetes context for kubectl-based commands
and warns when the needed binary (`kubectl`, `cilium`, `vault`, or `argocd`)
is missing or the command has a required-field warning.

### Helm chart builder

When you press `g`, a prompt asks for the chart directory. Type a name
relative to `helm_dir` (for example `my-chart` with `helm_dir = "."` writes
`./my-chart/`), or type a full path to write there. Trailing slashes are
ignored and `~` is expanded. The target gets a full Helm scaffold: `.helmignore`,
`charts/`, `Chart.yaml`, `values.yaml`, `templates/NOTES.txt`,
`templates/_helpers.tpl`, and `templates/tests/test-connection.yaml`, plus your
generated templates.

The left list shows `values.yaml`, `Chart.yaml`, `Release`, `.tpl` files,
`+ new .tpl file`, and every queued document as a template. The right pane
previews the selected item. For a document it shows the rendered template using
the current values, release values, chart metadata, and `.tpl` definitions.

| Key | Action |
| --- | --- |
| `↑` / `↓` | Select a chart file. |
| `Enter` | Edit or open the selected item. |
| `a` | Open the CRDs area to pick a kind and add it as a template. |
| `n` | Create and open a new `.tpl` file. |
| `d` | Delete a `.tpl` file or template. |
| `g` | Ask for the chart directory, then write the chart. |
| `q` / `Esc` | Back to the menu. |

Template modals (`values.yaml`, `Chart.yaml`, release, `.tpl`, raw template):

- `Ctrl+S` saves. `Esc` cancels.
- `Tab` indents by the configured `indent` size.
- `Enter` adds a new line with auto-indent after `:`.
- Autocomplete opens inside `{{ ... }}` after a token, pipe, parenthesis, or
  `{{-`. Use `↑`/`↓` and `Tab` to accept. Variables in scope, keys of the
  current `with`/`range` context, `.Values.*`, `.Release.*`, `.Chart.*`,
  functions, and `if`/`with`/`range` suggestions appear. Field inputs in the
  CRD browser use the enclosing block from the raw template too.
- Block openers (`if`, `with`, `range`, `define`, `block`) add a matching
  `{{ end }}` automatically. Deleting the opener removes the orphaned end.
- Comments use `{{/* ... */}}`; trim markers use `{{-` and `-}}`.
- The modal shows up to three lines of the rendered result under the input.

## Common workflows

### Build a manifest

1. Run `crdforge`.
2. Open **CRDs**, select an ecosystem, then pick a kind.
3. Press `Enter` on a field to set it. Open objects and arrays with `Enter`.
4. Press `g`, check the YAML, edit the path if needed, press `Enter`.

### Create a Kubeadm configuration

1. On the root menu, open **CRDs**, then choose **Kubeadm**.
2. Pick a configuration kind such as `InitConfiguration`, `JoinConfiguration`,
   `ClusterConfiguration`, `ResetConfiguration`, `UpgradeConfiguration`,
   `KubeletConfiguration`, `KubeProxyConfiguration`,
   `KubeSchedulerConfiguration`, or `KubeControllerManagerConfiguration`.
3. Fill in fields in the tree, then press `g` to review and save the YAML.
   The output includes `apiVersion` and `kind`, ready to pass with
   `kubeadm init --config`, `kubeadm join --config`, or
   `kubeadm config migrate`.

Kubeadm schemas also work in the Helm chart builder like every other bundled
kind.

### Edit an existing manifest

```sh
crdforge edit db.yaml
crdforge edit multi.yaml   # earlier documents are queued; s switches between them
```

Fields that are not in the schema are kept as-is and emitted with a note
comment. `apiVersion`, `kind`, and `status` are handled specially: `apiVersion`
and `kind` are regenerated from the schema, and `status` is dropped.

### Edit an existing chart

```sh
crdforge edit chart path/to/chart
crdforge edit helm path/to/chart
crdforge helm edit path/to/chart
```

The chart opens on the Helm screen with `Chart.yaml`, `values.yaml`, `.tpl`
files, and supported templates loaded. Test templates under `templates/tests/`
are skipped. Template files keep their original names when the chart is written
again, and `g` defaults to the same chart directory.

When you edit a raw template with `t` and then change more fields in the CRD
browser, the new fields and values are merged into the raw template at their
matching block (labels, annotations, `data`, spec maps, and list items). The
render pane and the written chart show them, and your `{{ }}` template edits
stay in place. A templated value is never overwritten.

### Build a Helm chart

1. In the root menu, pick `Helm chart builder`.
2. Press `Enter` on `values.yaml` and set your defaults. Save with `Ctrl+S`.
3. Press `a` to open the CRDs browser, choose an ecosystem and kind, then
   press `o` in the browser to add the document as a template and return to
   the chart. `Esc` or `b` in the Helm browser also stages and returns.
4. Optionally press `Enter` on a document and then `t` to edit its raw
   template with `{{ .Values... }}`.
5. Press `g`, enter the chart directory, and press `Enter` to write the chart.

### Use templates in normal documents

In a Helm-directed document, enums and booleans offer `t` to enter template
mode. In any document, type `{{ ... }}` directly in text fields. In Helm mode
the browser and preview expand templates live.

## Team, policy, approval, notes, audit, and admin commands

```sh
crdforge group add payments --sections "Native Kubernetes" --tools "kubectl,helm"
crdforge group add-user payments alice
crdforge group list
crdforge user add alice --password secret --role developer --group payments

crdforge template save cm --file cm.yaml --group payments
crdforge template list
crdforge template render cm --var name=demo --var ns=prod

crdforge policy manifest.yaml --policy policy.json --strict
crdforge approval submit manifest.yaml --message "add app" --group payments --requester alice
crdforge approval list --status pending
crdforge approval approve req-... --reviewer bob --note "approved"
crdforge note add manifest.yaml "check labels" --author alice
crdforge note list manifest.yaml
crdforge audit list --limit 50

crdforge preset save ops --label "Ops Team" --sections "Native Kubernetes" --tools "kubectl,helm"
crdforge preset list
crdforge user set-role alice ops

crdforge clusters
crdforge clusters --context dev --context prod --json
crdforge helm push ./chart --registry oci://registry.example.com/team
crdforge helm pull oci://registry.example.com/team/chart:1.0.0 --out ./charts --untar

crdforge services jira manifest.yaml --project OPS
crdforge services confluence manifest.yaml --space OPS --title "App manifest"

crdforge admin token
crdforge admin token --rotate
crdforge admin panel --host 0.0.0.0 --port 8090
```

The admin panel is a second web service in the same container. For a
single-container test with SQLite:

```sh
docker run -d --name crdforge -p 7681:7681 -p 8999:8999 -p 8090:8090 \
  -v crdforge-test-data:/work crdforge
```

Open the admin panel at `http://localhost:8090/`. Read the root token with
`docker exec crdforge /crdforge admin token`, or copy it from the container
startup log. On the login page, enter the token, then create users, edit users
(role, address, password, groups, enabled state), create groups, run bulk
actions, manage tokens and quotas, and review approvals.

Team, token, quota, search, version, and SSO commands:

```sh
crdforge user disable alice
crdforge user enable alice
crdforge user set-workspace alice /work/new-home/alice
crdforge group move-users old-team new-team --users alice,bob
crdforge group set-workspace team-a /work/new-team-ws
crdforge token create ci-pipeline --user ci --scopes read,apply --expires-days 90
crdforge token list
crdforge token revoke tok-...
crdforge quota set payments --cpu 8 --memory 32Gi --storage 1Ti --namespaces 10
crdforge quota check payments
crdforge search "ConfigMap" --type manifest,template,note,audit
crdforge version list
crdforge version diff ver-... ver-...
crdforge sso

# namespace requests and provisioned ResourceQuota manifests
crdforge namespace request team-a app-ns --cluster prod --requester alice --reason "new app"
crdforge namespace list
crdforge namespace approve nsreq-... --reviewer bob
crdforge namespace provision nsreq-... --apply
crdforge quota manifest team-a app-ns
crdforge quota cluster team-a --context prod

# team dashboard, permissions, and SSO group rules
crdforge dashboard --scan
crdforge permission set --user alice --cluster prod --namespace app --access write
crdforge permission set --group team-a --cluster dev --namespace '*' --access read
crdforge permission check alice --cluster prod --namespace app --access write
crdforge sso group-map add 'team-*' 'team_*' --auto-create
crdforge sso group-map list

# MFA for local accounts
crdforge user mfa-setup alice
crdforge user mfa-confirm alice 123456
crdforge user mfa-status alice
crdforge user mfa-disable alice

# database migrations, backup, restore, and schedule
crdforge db upgrade
crdforge db current
crdforge db backup
crdforge db restore-test backups/crdforge-db-...db
crdforge db restore backups/crdforge-db-...db
crdforge backup run
crdforge backup status
```

Python client example for an API token:

```python
from crdforge_py.client import CrdforgeClient
client = CrdforgeClient("http://localhost:8999", token="crdforge-api-...")
print(client.me())
client.submit_approval(manifest=open("app.yaml").read(), message="demo")
```

The web app also has `/editor` for manifest editing, `/dashboard` for team
status, and `/openapi` for the API endpoint list. The admin panel has its own
`/openapi` and `/api/dashboard` endpoints. The admin panel runs backups when
`backup_schedule_hours` is greater than `0`.


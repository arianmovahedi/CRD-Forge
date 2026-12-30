# `web.py` and `web/`

Local documentation web server for `crdforge doc --web`.

## Server

`web.py` builds a FastAPI `app` and serves the `web/` folder with `web.run()`:

- `run(port=..., open_browser=True, host="127.0.0.1")` prints the URL, opens
  the default browser with a short timer unless `open_browser` is false, and
  calls `uvicorn.run(app, host, port, log_level="warning")`.
- When `host` is `0.0.0.0` or `::`, the printed URL shows `localhost`.
- f-strings in the CLI: `--port` overrides `web_port`; `--host` defaults to
  `127.0.0.1`; Docker uses `--host 0.0.0.0`.

## Static routes

| Route | File |
| --- | --- |
| `GET /` | `web/index.html` |
| `GET /app.css` | `web/app.css` |
| `GET /app.js` | `web/app.js` |

These files are listed as package data in `pyproject.toml`
(`web/*.html`, `web/*.css`, `web/*.js`) so an installed wheel serves them.

## JSON API

| Route | Method | Purpose |
| --- | --- | --- |
| `/api/pages` | GET | Categories, all pages, default config, config docs, config path |
| `/api/config` | GET | Active config, TOML text, config path |
| `/api/kinds?q=&section=&full=1` | GET | Filtered `registry.json` entries (max 80, or 400 with `section`/`full=1`), total (381), section names |
| `/api/schema/{key}` | GET | Serialized `Directive` tree for one bundled kind |
| `/api/schema/resolve?api_version=&kind=` | GET | Find the bundled schema key and tree for an apiVersion/kind pair |
| `/api/annotations` | GET | Known annotation and label keys with possible values and descriptions |
| `/api/nav` | GET | Role-based sections, editor areas, tools, and admin flag |
| `/api/helm/autocomplete` | POST | Helm template expression candidates (`template`, `cursor`, `values`, `release`, `chart`, `tpl_files`) |
| `/api/emit` | POST | Render YAML with `key`, `values`, `comments`, `indent`, `wrap` |
| `/api/render-template` | POST | Render a Helm template with `template`, `values`, `release`, `chart`, `tpl_files` |
| `/api/charts` | GET | List chart folders in the active workspace |
| `/api/chart?path=` | GET | Read `Chart.yaml`, `values.yaml`, templates, and `.tpl` files |
| `/api/chart` | PUT | Save chart files; template names keep any extension |
| `/api/chart/render` | POST | Render all chart templates and return items, errors, warnings |
| `/api/path` | POST | Join `save_dir` and a manifest name into a path |
| `/api/library` | GET, DELETE | List saved manifests; delete one (with a version snapshot) |
| `/api/library/versions` | GET | List saved versions for one manifest |
| `/api/library/restore` | POST | Restore one manifest version |
| `/api/library/diff` | GET | Cluster diff for one saved manifest |
| `/api/import/live` | POST | Read a live object with kubectl and return cleaned YAML |
| `/api/cluster/overview` | GET | Cluster snapshot: version, nodes, pods, workloads, usage |
| `/api/cluster/resources` | GET | List one resource kind with namespaces |
| `/api/cluster/resource/action` | POST | Scale, restart, label, delete, or port-forward a resource |
| `/api/cluster/events` | GET | Cluster events |
| `/api/cluster/logs/pods`, `/api/cluster/logs` | GET | Pod list and pod container logs with metrics |
| `/api/cluster/security/scan`, `/api/cluster/security/export` | POST | Security scan (cluster/manifest) and report export |
| `/api/cluster/nodes`, `/api/cluster/nodes/action` | GET, POST | Node health, certificates, cordon, uncordon, drain |
| `/api/cluster/ingress` | GET | Ingress hosts, TLS certificates, TLS secrets |
| `/api/cluster/storage` | GET | PVCs, StorageClasses, Longhorn volumes |
| `/api/cluster/rbac`, `/api/cluster/rbac/can-i` | GET, POST | RBAC overview and can-i check |
| `/api/netpol/fields`, `/api/netpol/preview`, `/api/netpol/save` | GET, POST | NetworkPolicy field form, YAML preview, save to workspace |
| `/api/cluster/finalizers`, `/api/cluster/finalizers/remove` | GET, POST | List finalizers and remove them |
| `/api/cluster/quota` | GET | ResourceQuota usage |
| `/api/cli/tools`, `/api/cli/tool`, `/api/cli/command`, `/api/cli/run` | GET, POST | Tool catalog, action flags, command builder, run |
| `/api/history` | GET, POST, DELETE | Command history: list, add, remove or clear |
| `/api/contexts` | GET | kubeconfig contexts |
| `/api/portforwards` | GET | Tracked port-forwards with alive state |
| `/api/portforwards/start`, `/stop`, `/clear-dead` | POST | Start, stop, or prune port-forwards |
| `/api/changelog`, `/api/changelog/{index}` | GET, DELETE | Local apply change log |
| `/api/imagepull` | GET, POST | Image pull plan, scripts, optional config save |
| `/api/stacks`, `/api/stacks/run` | GET, POST | Stacks CRUD and dry-run/apply |
| `/api/drift` | GET | Folder drift scan |
| `/api/backups`, `/api/backups/test`, `/restore` | GET, POST, DELETE | Backup list, create, test restore, restore, delete |
| `/api/diagram`, `/api/diagram/save`, `/api/diagram/image` | POST, GET | Diagram model, save PNG + Mermaid, serve PNG |
| `/api/plugins`, `/api/plugins/run` | GET, POST | Plugin actions and run |
| `/api/profiles`, `/api/profiles/delete` | GET, POST | Save, apply, list, delete config profiles |
| `/api/services`, `/api/services/gitops`, `/secret`, `/image` | GET, POST | Service readiness, GitOps bundle, secret import, image check |

Schema serialization (`_kind_json`, `_dir_json`):

- `_kind_json` includes `ty`, `type_name`, `pattern`, `values`; for arrays it
  adds `item` and `item_description`; for objects with children it adds
  `children`; for maps it adds `item` (the value kind in `FieldKind.value`).
- `_dir_json` adds `name`, `description` (capped at 600 chars), `kind`,
  `default`, and `required`.

`/api/emit` clamps `indent` to 1–16 and `wrap` to 20–500, uses
`_EMIT_LOCK` because `emit.set_format` changes module globals, and restores the
previous format in a `finally` block.

`/api/render-template` calls `helm.expand_helm` and returns `{output, error?}`
with status 200 so the page can show renderer errors inline.

## Web UI (`web/`)

- `index.html` — top bar with brand and docs search, sidebar, main content
  area, script and stylesheet tags.
- `app.css` — dark TUI-style theme: terminal panels, cyan/yellow/green accents,
  selected rows, cards, widgets, and responsive layout.
- `app.js` — single script with:
  - hash routing (`#/page-id`), sidebar with collapsible categories, page
    search, `↑`/`↓` page navigation, `/` focus search
  - `mdToHtml` — small Markdown renderer matching `docpages.py` syntax
  - `DemoPlayer` — animated terminal player (typing-style line reveal, key
    pill, frame dots, play/pause, step, replay, speed, progress bar,
    IntersectionObserver autoplay)
  - `mountTui` — interactive mini TUI using `/api/schema` and `/api/emit`
  - `mountConfig` — live config editor using `/api/emit` and default config
  - `mountKubectl` — kubectl command builder with shell quoting and warnings
  - `mountHelm` — template playground using `/api/render-template`
  - `mountSearch` — live kind search using `/api/kinds`
- `editor.html` — the `/editor` workspace, built as a cleaner VS Code-like web
  version of the TUI:
  - Top toolbar changes with the active section, and the hamburger menu holds
    the role-based sections, CRD ecosystems, and actions. Role labels,
    sections, and tools come from `/api/nav`; the CRD list and schema routes
    stay role-gated on the server.
  - Core views: **Manifests** (file list, YAML editor, validate, save,
    approval), **CRD Browser** (section/kind search, schema tree editor, live
    YAML, use in manifest/template), and **Helm Builder** (chart picker, file
    tree for `Chart.yaml`, `values.yaml`, templates, `.tpl`, release fields,
    live rendered preview, new template from a CRD kind, save chart).
  - Every remaining TUI section has a panel in `view-panel`: Library, Import,
    Cluster, Resources, Events, Logs, Security, Nodes, Ingress, Storage, RBAC,
    Network Policy, Finalizers, Quota, CLI Tools, Contexts, Port Forwards,
    History, Changelog, Image Puller, Stacks, Drift, Backups, Diagram, Plugins,
    Profiles, and Services. Each panel uses the same role checks as the TUI
    (`roles.entry_allowed`, `roles.tool_allowed`) and the active browser
    context stored in `localStorage`. The top bar has visible tabs for
    Manifests, CRD Browser, and Helm Builder (the Helm chart creator), plus
    the same entries in the hamburger menu.
  - `CodeEditor` adds line numbers (toggle with the **Lines** toolbar button
    or config key `line_numbers`), VS Code-style autocomplete panels below
    the cursor, inline ghost text, and multi-line "shadow" outlines.
  - Completing a Helm block opener in the web editor opens an end-line prompt
    under the text. Type a line number or use `↑`/`↓` to move `{{ end }}`; it
    pushes the rest of the text down. `Enter` places it and `Esc` keeps the
    current line.
  - The manifest and Helm editors load `line_numbers` from `/api/config` on
    startup. The **Lines** button toggles the gutter by adding/removing the
    `no-lines` body class.
  - CRD shadows follow the schema for the current YAML path. They show missing
    fields with type/default samples, move down when a field is added, turn
    into `- ` list-item hints for arrays, and show item fields after `- `.
  - Annotations and labels autocomplete from `/api/annotations`; values
    autocomplete after a key, with descriptions and possible values.
  - Helm template editing calls `/api/helm/autocomplete` for `.Values` paths,
    `.Release`/`.Chart`, variables, context keys, and functions. Completing
    an `if`/`with`/`range`/`define`/`block` opener adds a closing `{{ end }}`
    on the next line and opens the end-line prompt; removing the opener
    removes the auto-added end line.
  - The right **help** panel shows the current shadow field, path, type,
    required flag, description, allowed values, default, pattern, and child
    fields, like the TUI help box. Toggle it with the Help button; toggle the
    popup with the Auto button. `Ctrl+Space` opens suggestions, `↑`/`↓` moves
    in the list, `Tab` accepts, `Enter` accepts and adds a new line, and `Esc`
    closes.

  - The `/admin` page uses the same dark theme, top bar, cards, panels, and
    table style as the editor.

## Page layout

Each page shows: title, summary, page id, interactive widget card (if any),
animated demo card, Markdown reference card, previous/next navigation, and a
footer note.

## Related

- `docdata.py` — page data sent by `/api/pages`.
- `docpages.py` — page content.
- `cli.py` — `crdforge doc --web` options.
- `docs/docker.md` — serving both web services in a container.

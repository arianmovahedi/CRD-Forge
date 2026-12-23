# Features

## Bundled schema browser

`registry.json` lists 216 kinds. Each entry has a key, display label, API
version, short description, and CRD file name. The CRD YAML files are packed
in `bundled.tar.gz` inside the package.

Kinds are grouped into sections such as CloudNativePG, HashiCorp Vault, ArgoCD,
Argo Rollouts, Kyverno, Gateway API, Capsule, KEDA, cert-manager, Prometheus
Operator, Jaeger, Velero, Rook Ceph, Elastic (ECK), Grafana Operator, Loki
Operator, OpenTelemetry, Cilium, and native Kubernetes. Sections are found by
API version patterns and a small key override table for Argo Rollouts kinds.

The menu supports fuzzy text search over labels, descriptions, and API
versions. The browser supports path search, for example `.spec.instances` or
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

Press `o` to queue the current document and return to the kind menu. Press `s`
to pick any queued document. The Generate screen writes all documents
separated by `---`. Importing a multi-document YAML file queues the earlier
documents and opens the last one.

## Import and edit

`crdforge edit FILE` uses `import.py`. It parses every YAML document, matches
`apiVersion` and `kind` against the bundled registry, removes `apiVersion`,
`kind`, and `status`, and loads the remaining fields as values. Unsupported
kinds and malformed files produce a clear error listing supported kinds.

## Kubectl command builder

A state machine assembles commands without running `kubectl` unless you ask.
Supported actions are `get`, `describe`, `logs`, `exec`, `apply`, `delete`,
`edit`, `top`, `port-forward`, `scale`, `rollout status`, `rollout restart`,
`rollout history`, `patch`, and `custom`.

Each action has its own flags: namespace, all namespaces, output formats,
selectors, watch, sort-by, container, follow, tail, since, previous, exec TTY,
file, dry-run, delete-all, grace period, containers, ports, replicas, timeout,
revision, patch body, and patch type.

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
`helm.init_chart` when first opened.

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

Auto-close adds `{{ end }}` when you complete a block opener. It does not add a
leading space or a second end. Deleting an opener removes the matching
auto-added end.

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

## Docker

`Dockerfile` builds an image with `ttyd` and the package. The entrypoint starts
the docs server (`crdforge doc --web --host 0.0.0.0 --port 8999`) in the
background and `ttyd -W -p 7681 crdforge` in the foreground. Publish both
ports to use the TUI in a browser terminal and the docs website. See
[docker.md](docker.md).

## Configuration

`config.py` reads `~/.config/crdforge/config.toml`. See
[configuration.md](configuration.md) for keys and defaults. Values are applied
at startup to the emitter, editors, save path, Helm directory, comments, and
refresh directory. `web_port` sets the port for `crdforge doc --web`.

## Schema refresh

`crdforge refresh` downloads the CRD files listed in `refresh.py`, splits the
Rook bundle into one file per CRD, and expands native Kubernetes OpenAPI
definitions from the Kubernetes swagger spec into small CRDs. It writes files
into an output directory (default `src/bundled` from config). It does not
rebuild `bundled.tar.gz` or `registry.json`; that is a separate packaging step.

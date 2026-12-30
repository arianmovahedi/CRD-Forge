# `helm.py`

Helm chart scaffolding, `.tpl` loading, autocomplete candidates, a small
Go-template renderer, and chart writing.

## Scaffolding

`scaffold_chart(root, name=None)` creates the standard Helm layout in `root`
without overwriting existing files:

```text
<root>/
├── .helmignore
├── Chart.yaml
├── values.yaml
├── charts/                        (empty directory)
└── templates/
    ├── _helpers.tpl               name, fullname, chart, labels, selectorLabels
    ├── NOTES.txt
    └── tests/
        └── test-connection.yaml   helm test hook pod
```

`name` defaults to the folder base name. `init_chart(out, name)` joins `out`
and `name` and calls `scaffold_chart`. `crdforge helm init` uses it, and
`write_chart` calls it before writing generated files. Existing files are never
replaced by the scaffold.

## Reading an existing chart

`read_chart(root)` validates a chart directory and returns its normalized root,
`Chart.yaml` text, `values.yaml` text, `.tpl` files, and every template file
under `templates/` with its path relative to `templates/`. A chart folder can
also be given as any file inside the chart; `find_chart_root` walks up to the
folder with `Chart.yaml` or `templates/`.

The reader follows Helm rules for template files: it walks `templates/`
recursively and keeps every file whose name does not start with `_`, is not
hidden, and is not `NOTES.txt`. It does not check the extension, so real
manifests named `statefulset.tpl`, `deployment.txt`, or with no extension are
loaded too. Files starting with `_` are partials and go to `tpl_files`.

When the app loads a chart, each template is tried as YAML, then as a rendered
Helm template, then through `placeholder_yaml`, and finally through a small
kind/apiVersion scan (`_fallback_chart_docs`). A resource is therefore never
silently dropped; if a file still fails, the app reports its name in the
`loaded chart … — N skipped: …` message and in `helm_skipped`.

## Raw template merge

`merge_raw_template(old_base, raw, new_base)` applies changes made to the CRD
values (`old_base` to `new_base`) to `raw`. It parses both bases as YAML and
matches changes by key path, so any field works: labels, annotations, `data`,
spec maps, and list items. A new key goes into the matching block in the raw
template before trailing `{{ }}` lines such as `toYaml` and `{{ end }}`. A
changed value updates the existing raw line, and a value written with `{{ }}`
is kept as the user wrote it. The line-diff patch method is the fallback when
the bases are not plain YAML. The app runs this whenever a HELM document has
a saved raw template and its values change.

## `.tpl` and autocomplete

- `load_tpl_files(chart_dir)` reads `*.tpl` files from `<chart_dir>/templates`
  into a dict `{file name: text}`. Missing folders return `{}`.
- `HELM_FUNCS` lists function and keyword suggestions.
- `HELM_HELP` maps function and keyword names to short help text for the web
  editor and autocomplete panel.
- `helm_candidates(values_text)` loads `values.yaml` YAML, walks nested keys
  up to depth 4, and returns `.Values.a.b` paths, functions, and `.Values.`.
- `helm_autocomplete(template, cursor, values_text, release, chart_text,
  tpl_files)` returns the candidates for the current `{{ ... }}` expression:
  variables in scope, the active `with`/`range` context, `.Values.*` paths
  with current values, `.Release.*` and `.Chart.*` fields, `end`/`else` inside
  open blocks, and functions. Each candidate has `label`, `kind`, and a
  `detail` description. It returns `{candidates, token, start, inside}`.
  `POST /api/helm/autocomplete` exposes this to the web editor.

## Template renderer

The renderer is a small subset of Go templates. It works in three steps:

1. `_tokenize` finds `{{ ... }}` tokens with `_TOKEN_RE`. It records optional
   trim markers, comments `{{/* */}}`, and applies whitespace trimming.
2. `_parse` builds nodes: text, expression, assignment, `if`, `with`, `range`,
   and `define`. It stores `define` bodies in a `defs` dict.
3. `_render_nodes` walks nodes with a context, root context, definitions, and
   variables, and returns the rendered string.

Expression support:

- `_split_pipes` respects quotes and parentheses.
- `_split_args` splits arguments on spaces outside quotes and parentheses.
- `_resolve_term` handles strings, booleans, numbers, `.`, `.Values.*`,
  `.Release.*`, `.Chart.*`, context-relative `.foo`, `$`, `$.x`, and `$var`.
- `_call` implements functions: `quote`, `upper`, `lower`, `trim`, `default`,
  `required`, `toYaml`, `indent`, `nindent`, `printf`, `len`, `not`, `eq`,
  `ne`, `and`, `or`, `tpl`, `include`, and `template`.
- Assignments `$x := ...` and `$x = ...` set variables.
- `if` and `with` use `_truthy`; `with` changes the dot context. `range`
  iterates lists and dicts and binds one or two loop variables.
- Recursion depth is limited to 6 for `tpl`, `include`, and `template` to stop
  runaway loops.

`expand_helm(text, values_text, release, chart_text=None, tpl_files=None)`
builds the root context `{Values, Release, Chart}`, renders each `.tpl` file to
collect `define` blocks, then renders `text`.

### Known limits

- No real Go template parser errors: unknown functions return an empty string.
- `else if` chains are supported through nested parsing in `_parse`.
- Map order follows YAML load order.
- Only the listed functions exist.

## Writing a chart

`write_chart(out_dir, docs, values_text, chart_name=None, chart_text=None, tpl_files=None, raw_texts=None, doc_names=None)`:

1. If `chart_name` is `None`, `out_dir` is the chart directory. Otherwise it
   joins `out_dir` and `chart_name` unless `out_dir` already ends with that name.
2. Calls `scaffold_chart(root, basename)`.
3. Writes `Chart.yaml` (given text or a generated default) and `values.yaml`.
4. Writes each `.tpl` file into `templates/`.
5. For each document, writes `templates/<kind>-<index>.yaml`, or the path from
   `doc_names` when given (used when editing an existing chart). It uses the
   raw template override when present, otherwise emits the manifest with
   `emit.render_docs`.
6. Returns the chart root.

The app prompts for the target directory before calling `write_chart`.
Relative input is joined with the configured `helm_dir`; absolute input is used
as-is; `~` is expanded; trailing slashes are normalized away.

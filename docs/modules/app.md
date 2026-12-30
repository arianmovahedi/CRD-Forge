# `app.py`

Central application state and behavior. It is the largest module and holds all
screens, navigation, key handling, value access, and Helm-specific editing.

## Main data classes

- `Row` — one visible browser row: path, depth, label, add flag, expandable
  flag, expanded flag, value preview, missing-required flag.
- `GenState` — generate screen state: save path, cursor, warnings, preview,
  scroll, error.
- `DocCursor` — schema info for a path (name, description, kind, default,
  required).
- `App` — all state and logic.

Screen constants: `SCREEN_MENU`, `SCREEN_BROWSER`, `SCREEN_GENERATE`,
`SCREEN_DONE`, `SCREEN_KUBECTL`, `SCREEN_HELM`.

Doc pane modes: `HELP`, `RENDER`, `HOVER`, `HIDDEN`, cycled by `_DOC_NEXT`.

## `App.__init__`

Loads config (`config_mod.load_safe()`). Sets defaults for:

- current CRD/values, expanded paths, rows, tree selection
- modal, search, message, generation state, source path
- staged documents, docs picker, kubectl state, `cli_tool`
- menu navigation: `menu_page` (`root`, `crds`, `section`, `cli`),
  `menu_section`, `menu_sel`, `menu_search`
- layout (`wide`), quit flag, shell callback
- Helm state: `helm_mode`, `helm_values`, `helm_chart`, `helm_dir`,
  `helm_view`, `helm_sel`, `helm_tpl_files`, `helm_raw`, release text and dict
- `comments` from config

## Document loading

- `select_crd(key)` — loads schema, clears values, opens the browser.
- `edit_file(path)` — imports a file (earlier documents go to `staged`, the last
  becomes current), expands branches with values.
- `edit_chart(path)` — reads a chart directory with `helm.read_chart`, loads
  `Chart.yaml`, `values.yaml`, `.tpl` files, and each supported template into
  `staged`, keeps the raw template text and original file name per document,
  and opens the Helm screen.
- `_sync_helm_raw(crd, values)` — merges later CRD value changes into a saved
  raw template with `helm.merge_raw_template` for any field path (labels,
  annotations, maps, list items), and updates its base snapshot.
- `open_helm_doc(idx)` — moves a staged document back to the browser in Helm
  mode. `return_to_helm()` puts it back in `staged`.
- `switch_doc()` — handles the document picker.
- `stage_current()` — queues the current document and returns to the menu (or
  Helm screen in Helm mode). In Helm mode it stages the document and returns
  to the Helm screen; in normal mode it queues and opens the CRDs menu.

## Tree building

`rebuild_rows()` walks the schema with `_walk`, using `expanded`. Arrays of
objects produce indexed branches and an add row. In Helm mode, row previews
with `{{` are expanded and `render_text` uses the raw template if one is saved.

`render_all()` emits every open document with `emit.render_docs`.

## Values

- `value_at(path)`, `set_value(path, v)`, `remove_value(path)`
- `push_array_item(path)`, `add_array_item_at(path)`
- `prune()` — removes empty object containers after edits
- `cursor_at(path)` — resolves schema info for a path
- `open_editor_for(path)` — opens the modal built by `build_modal`

`build_modal` maps `FieldKind` to `TextModal`, `EnumModal`, `ListModal`, or the
toggle action for objects/object arrays. It adds CEL mode for admission policy
expression fields and default hints.

## Manifest save

- `default_manifest_path()` — source path if editing a file; otherwise
  `save_dir` joined with `name.yaml`, `kind.yaml`, or `manifest.yaml`.
- `open_generate()` — renders preview and warnings, opens the generate screen.
- `write_manifest()` — writes the preview text to the path.

## Key routing

`on_key` handles Ctrl+C, clears old messages, and delegates by screen:

- Menu: `menu_key`, `menu_search_key`, `docs_key` (Esc walks
  section → crds → root → quit, or cli → root)
- Browser: modal handler or `browser_key`
- Helm: modal handler or `helm_key`
- Generate: `generate_key`
- Done: `done_key`
- Kubectl: `kubectl_key`

When a Helm-mode text modal is open, `_update_autocomplete` runs after each
key.

## Modal handling

`_handle_modal_key` contains Helm-specific logic:

- Autocomplete navigation with Up/Down and Tab replacement.
- Ctrl+S save for Helm modals.
- Tab indent in multi-line Helm modals.
- Live block auto-close checks.
- `F2` toggles `app.line_numbers` (initial value from config key
  `line_numbers`) for text and list editors.
- End-line prompt keys while a block opener is being placed: digits choose the
  line, Up/Down move the `{{ end }}` line, Enter/Esc places it, Backspace edits
  the typed number. The prompt lives on `TextModal.end_prompt` as
  `{line, buf, token, indent, total}`.

It then calls `editors.modal_key` for normal modals.

`_block_balance(text)` counts openers (`if`, `with`, `range`, `define`,
`block`) and `end` tokens. `_auto_close_blocks` adds `{{ end }}` when an
insertion opens a new block. In a multi-line modal, `_start_end_prompt` inserts
the end line after the opener with the same indentation and opens the end-line
prompt; `_move_end_line` repositions that line and pushes the rest of the text
down. In a single-line modal the end is appended at the end of the input.
Deleting the opener removes an auto-added end line. `_auto_ends` tracks how
many ends were added automatically.

`_commit_helm_modal` saves the active Helm field: chart text, release text,
`.tpl` body, raw template override, or `values.yaml`. Raw templates are keyed
by `id(values)` in `helm_raw` and passed to `write_chart`.

## Menu

Root entries are `[("area", "crds"), ("helm",), ("area", "cli")]`. The menu
has four pages in `menu_page`:

- `root` — the three top-level areas.
- `crds` — every ecosystem returned by `schema.sections()` (including
  Kubeadm), shown as `("section", idx)` entries.
- `section` — the kinds in `menu_section`, shown as `("kind", idx)` entries.
- `cli` — `("tool", key)` entries for `clitools.TOOL_KEYS` (`kubectl`,
  `cilium`, `vault`, `cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, `helm`).

`menu_entries()` builds the entries for the current page or search results.
Search outside a section matches kinds, ecosystem/area labels, Helm, and tool
metadata; search inside a section is limited to that ecosystem. `_menu_activate`
opens areas, sections, kinds, tools, or Helm. `open_cli_tool(key)` creates a
`KubectlState` via `clitools.make_state(key)`, records `cli_tool`, and opens
the CLI builder screen. When Helm is active, `helm_key("a")` sets
`menu_page = "crds"` and shows a hint that `o` in the browser adds the kind as
a template; selecting a kind opens the browser with `helm_mode` still true.
`Esc` on the CRDs page in Helm mode calls `return_to_helm()`.

## Browser

`browser_key` covers movement, expand/collapse, search, delete/unset, stage,
document picker, comments toggle, view mode cycle, render focus, and page
scroll. In Helm mode it also handles `H`, `C`, `R`, `t`, `[`, `]`, and return
to the Helm screen (`Esc`/`b`).

`render_focus_key` handles scrolling in the render pane.

Search (`search_key`, `jump_to_match`, `schema_search`) finds a visible path or
falls back to scanning the schema, expanding ancestors, and selecting the row.

## Helm

- `open_helm()` — creates/loads the chart directory, loads `.tpl` files, syncs
  release values, opens the Helm screen.
- `open_helm_values`, `open_helm_chart`, `open_helm_release`,
  `open_helm_raw`, `open_helm_tpl`, `new_helm_tpl` — open modals with flags
  that tell `_commit_helm_modal` where to save.
- `_expand(text)` — expands templates with `helm.expand_helm`.
- `_helm_context_stack`, `_helm_apply_token`, `_helm_eval_expr`,
  `_helm_raw_state`, `_update_autocomplete` — build the context stack for
templates (including `with`/`range`/`$var` scopes) and choose autocomplete
candidates. Field modals use `_helm_raw_state` to find the block that encloses
their field path in the raw template.
- `helm_entries()` — left-list entries for the Helm screen.
- `helm_key()` — navigation, edit, add, new tpl, delete, generate.
- `generate_helm()` — calls `helm.write_chart` with all documents, values,
  chart metadata, tpl files, and raw templates.

## CLI builder integration

`open_kubectl()` delegates to `open_cli_tool("kubectl")` so the old entry point
still works. `open_cli_tool(key)` creates a `KubectlState` with
`clitools.make_state(key)` and remembers `cli_tool`. `kubectl_key()` forwards
keys and handles outcomes: copy, run (through the shell callback), and `menu`.
The `menu` outcome returns to `menu_page = "cli"` with the current tool
selected (`menu_sel = TOOL_KEYS.index(tool)`) and clears `kubectl`/`cli_tool`,
so quitting a builder goes back to the CLI Tools list rather than the root.
Leaving Helm resets `helm_mode` so normal browsing does not stage documents
into a chart.

## Helpers

Free functions at the end of the file:

- `_walk`, `_expand_rec`, `_schema_search_rec` — tree and search traversal.
- `_value_at`, `_set_rec_root`, `_remove_rec`, `_prune_dir` — value tree
  operations.
- `_scalar_str`, `_preview_of`, `_truncate`, `_info_line`, `_req_info`,
  `_prefill` — display and input helpers.
- `path_str(path)` — renders paths like `spec.backup[0].name`.

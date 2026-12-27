# Architecture

## Overview

The Python port keeps the structure of the Rust TUI. It has five layers:

1. **Data and schema** — `schema.py`, `registry.json`, `bundled.tar.gz`.
2. **Logic and state** — `app.py` with `editors.py`, `emit.py`, `helm.py`,
   `kubectl.py`, `clitools.py`, `import.py`, `config.py`, `refresh.py`.
3. **Rendering** — `render.py` draws an application state into a screen
   buffer through a small curses-like wrapper.
4. **Terminal I/O** — `tui.py` runs the loop; `term.py` handles raw input,
   screen size, ANSI output, and key decoding.
5. **Documentation** — `docdata.py` and `docpages.py` hold the page data;
   `doc.py` is the terminal browser; `web.py` and `web/` serve the same pages as
   an interactive website.

`cli.py` connects the user's command to these layers.

Persistent data uses the SQLAlchemy ORM. `models.py` defines the tables and
`db.py` creates the engine and sessions for SQLite or PostgreSQL. Modules
query the database through ORM sessions; there are no raw SQL queries.

## Data flow

```text
registry.json + bundled.tar.gz
        │
        ▼
   schema.load_crd(key) ──► Crd(root Directive tree)
        │
        ▼
App.crd + App.values (plain dict/list tree)
        │
        ├── emit.render_docs() ──► YAML text (comments, warnings)
        ├── helm.expand_helm() ──► rendered Helm template text
        └── app.rebuild_rows() ──► flat Row list for the browser
        │
        ▼
render.draw(screen, app) ──► term.Screen grid ──► ANSI diff output
        │
        ▼
tui event loop: reader.poll() ──► translate key ──► app.on_key()
```

### State model

`App` holds all state in one object:

- Current document: `crd`, `values`, `expanded`, `rows`, `tree_sel`.
- Queued documents: `staged` (list of `(crd, values)` pairs).
- Screen state: `screen` and per-screen fields (`menu_page`, `menu_section`,
  `menu_sel`, `gen`, `kubectl`, `cli_tool`, `helm_*`).
- UI state: `modal`, `search`, `doc_mode`, `render_focus`, `message`.
- Config values loaded once at startup: `config`, `comments`, `helm_dir`.

Values are stored in a plain Python dict/list structure, using field names and
integers for array indexes. The helper functions `_value_at`, `_set_rec_root`,
`_remove_rec`, and `_prune_dir` read, write, remove, and clean empty containers.

## Screens

Screens are string constants in `app.py`:

- `menu` — root areas (CRDs / Helm chart builder / CLI Tools), ecosystem
  sections, kinds, and CLI tool list.
- `browser` — field tree and doc pane.
- `generate` — preview and save path.
- `done` — written confirmation.
- `kubectl` — shared command wizard for kubectl, cilium, vault, cnpg, and
  argo.
- `helm` — chart files and preview.

`app.on_key(key)` routes keys by screen. In the browser and helm screens, an
open modal receives keys first. `app.modal` holds one of `TextModal`,
`EnumModal`, or `ListModal` from `editors.py`.

The browser and helm screens share the modal key handler in `app.py`. That
handler adds Helm-specific behavior: Ctrl+S save, Tab indent, auto-close of
template blocks, and autocomplete.

## Menu tree

The root menu has three entries: `CRDs` (area), `Helm chart builder`, and
`CLI Tools` (area). `menu_page` tracks the current level:

- `root` — the three top-level areas.
- `crds` — the 34 ecosystems from `schema.sections()`.
- `section` — kinds inside the selected ecosystem (`menu_section`).
- `cli` — the fifteen CLI tool builders.

`menu_entries()` returns tagged entries (`area`, `section`, `kind`, `helm`,
`tool`) for drawing and activation. Search from non-section pages matches all
kinds, ecosystems, tools, areas, and Helm; search inside a section is limited
to that ecosystem. `Esc` walks section → CRDs → root → quit, or CLI → root.
When `helm_mode` is active, pressing `a` on the Helm screen sets
`menu_page = "crds"`; selecting a kind opens it in the browser with the
`HELM` header tag, and `o`/`Esc`/`b` stages the document and returns to Helm.

## CLI tool specs

`kubectl.py` holds the shared wizard state and the `ToolSpec`/`ActionDef`/
`FlagDef` definitions. `clitools.py` builds specs for `cilium`, `vault`,
`cnpg`, `argo`, `longhornctl`, `velero`, `ctr`, `crictl`, `etcdctl`, and `helm` with actions, flag lists, custom-action pipelines, and
required-flag warnings. `App.open_cli_tool(key)` creates a `KubectlState` with
the matching spec (or the default kubectl spec). `ActionDef.binary` and
`action_word()` let one renderer and command assembler handle `kubectl`,
`cilium`, `vault`, `kubectl cnpg …`, `argocd …`, `longhornctl …`, `velero …`, `ctr …`, and
`kubectl argo rollouts …`.

## Row model

The schema is a tree of `Directive` objects. The browser needs a flat list of
rows. `app.rebuild_rows()` walks visible branches using `self.expanded` and
produces `Row` objects with path, depth, label, preview, and flags. Arrays of
objects show indexed children and an `+ add ... item` row. After any value
change, `rebuild_rows()` runs again and regenerates the right-pane render text.

## Emitter design

`emit.py` writes YAML manually instead of using `yaml.safe_dump`. This keeps
field order, comments, quoting, and unknown-field notes under control.
`scalar()` handles scalars and `quote_if_needed()` decides quoting.
`validate()` walks the schema and returns warnings. `set_format()` changes the
indent width and wrap width from config.

## Terminal and renderer

`term.py` provides a `Screen` object with `addstr`, `getmaxyx`, `refresh`,
`clear`, `enter`, `leave`, `suspend`, and `resume`. It keeps a character grid
with attributes and sends only changed rows as ANSI sequences. It also exposes
color and attribute constants with the same names that curses uses, so
`render.py` can call `curses.color_pair` and `curses.A_BOLD` style helpers.

`KeyReader` reads raw bytes, decodes UTF-8 characters, waits briefly for a
standalone Escape, and maps escape sequences to key names from `keys.py`.
`translate_char` maps control characters to keys (`<ENTER>`, `<TAB>`, `<BS>`,
`<CTRL_C>`, `<CTRL_S>`, etc.).

`render.py` is pure drawing: it reads `App` and draws into the screen. It has
draw functions for each screen, layout helpers for wide vs centered mode,
wrapped text, boxes, progress indicators, and modal drawing.

## Event loop

`tui.run_inner()`:

1. Creates `Screen`, `KeyReader`, colors, and `App`.
2. Loads the optional edit file.
3. Enters raw terminal mode and the alternate screen.
4. Loops: expire messages, draw, refresh, poll input for 0.1 seconds, translate
   and dispatch the key.
5. Restores the terminal on exit.

For `kubectl run`, `tui.py` gives `App` a shell callback. The callback leaves
the alternate screen, runs `sh -c CMD`, waits for Enter, then resumes the TUI
and clears pending input.

## Documentation flow

`docpages.py` defines `RAW_PAGES`, a list of tuples with id, category, title,
summary, Markdown body, demo frames, and an optional widget. `docdata.py`
turns them into page dictionaries and adds search and a Markdown-to-terminal
renderer.

```text
docpages.RAW_PAGES
        │  docdata.page()
        ▼
docdata.PAGES ──┬──► doc.py (terminal two-pane browser)
                ├──► web.py /api/pages ──► web/app.js (sidebar, demos, widgets)
                └──► docdata.search() for both search boxes
```

The web server also exposes live package functions:

- `/api/schema/{key}` serializes a real `schema.load_crd()` tree.
- `/api/emit` calls `emit.render_docs()` with the requested values, comments,
  `indent`, and `wrap` (under a lock because emitter format globals are shared).
- `/api/render-template` calls `helm.expand_helm()`.
- `/api/kinds` filters `schema.BUNDLED` (381 total) and returns the 33
  section names.
- `/api/config` returns the active config and TOML; `/api/path` builds a save
  path.

`web/app.js` renders the Markdown, drives the animated terminal demo player,
and mounts one interactive widget per page type (`tui`, `config`, `kubectl`,
`helm`, `search`). `web/index.html` and `web/app.css` provide the TUI-style
shell and styles.

## Docker flow

The image installs the package and the static `ttyd` binary. The entrypoint
starts `crdforge doc --web --no-open --host 0.0.0.0 --port $CRDFORGE_WEB_PORT`
in the background, then runs `ttyd -W -p $CRDFORGE_TUI_PORT -i 0.0.0.0 crdforge`
in the foreground. A trap stops the docs server when the container stops. The
image does not install `kubectl`, `cilium`, `vault`, `argocd`, or the cnpg
plugin; command builders still copy commands.

## Configuration flow

`cli.py` calls `config.load_safe()` before any command. `App.__init__` also
loads config so it works when used directly. `config.load()` reads
`~/.config/crdforge/config.toml`, merges defaults, clamps values, stores the
active values in the module, and calls `emit.set_format()`.

## Errors and messages

User-facing notices go to `app.say(msg)`, shown in the footer for 3 seconds.
Validation errors in modals stay in `modal.error`. CLI errors use Click's error
handling. Import failures show in the menu footer when using `crdforge edit`.

## Module dependencies

```text
keys.py          (no internal deps)
config.py        ──► emit.py
schema.py        (no internal deps)
emit.py          (no internal deps)
editors.py       ──► keys.py, config.py (lazy)
import.py        ──► schema.py
helm.py          (no internal deps except lazy emit in write_chart)
app.py           ──► config, emit, schema, editors, keys, helm, kubectl, clitools, import
kubectl.py       ──► editors, keys
clitools.py      ──► kubectl
render.py        ──► emit, term, app, editors, keys, kubectl, schema, config
tui.py           ──► render, app, term
cli.py           ──► tui, refresh, helm, config, doc, web (lazy)
docdata.py       ──► docpages.py (page tuples)
docpages.py      ──► docdata.py helpers
doc.py           ──► docdata, render, term, keys, config, web (lazy)
web.py           ──► docdata, schema, emit, helm, config
```

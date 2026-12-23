# Development

## Source layout

```text
pyproject.toml     package metadata, dependencies, console script
README.md          project README
Dockerfile         container image (ttyd + package)
docker-entrypoint.sh  starts docs server and ttyd
docker-compose.yml optional Compose service
.gitignore         Python/build ignores
.dockerignore      image build ignores
docs/              guides and module reference
crdforge_py/
  cli.py           Click commands
  config.py        configuration
  app.py           central state and behavior (largest file)
  schema.py        CRD parser
  emit.py          YAML writer
  editors.py       value modals
  helm.py          Helm builder + renderer
  kubectl.py       kubectl builder state
  import.py        manifest import
  render.py        drawing
  tui.py           event loop
  term.py          raw terminal layer
  keys.py          key constants
  refresh.py       schema downloader
  docdata.py       docs page model, Markdown renderer, search
  docpages.py      all documentation pages
  doc.py           terminal docs browser
  web.py           FastAPI docs server + JSON API
  web/             index.html, app.css, app.js
  registry.json    bundled kinds
  bundled.tar.gz   CRD YAML files
```

## How to change a feature

- **New schema field type**: add a `FieldKind` constructor in `schema.py`, map
  it in `_kind_of`, build a modal in `app.App.build_modal`, and draw it in
  `render.py` if needed. Add the type to the web mini TUI in `web/app.js`
  (`openEditor` / `commitText`) if it should work in the docs demo.
- **New modal key**: add the handler in `editors.py` (`text_key`, `enum_key`,
  `list_key`) or in `app._handle_modal_key` for Helm behavior.
- **New screen key**: add it in `app.browser_key`, `menu_key`, `helm_key`, or
  the matching screen handler, then update the footer hint in `render.py`.
- **New YAML formatting**: change `emit.py`. Keep `scalar` and
  `quote_if_needed` consistent with YAML rules.
- **New config key**: add it to `DEFAULTS` and `DOCS` in `config.py`, then read
  it where it applies. Use `config.get(key)` for runtime reads and load it into
  `App` fields when it is used during a session. Add a page to `docpages.py`
  and a row to `docs/configuration.md`.
- **New bundled kind**: add an entry to `registry.json` and the CRD YAML to
  `bundled.tar.gz`. The key must match the file name field.
- **New kubectl action or flag**: add `ActionDef` to `ACTIONS`, define flags in
  `*_FLAGS`, add to `flags_for`, and update `kinds_for` / `name_required` if
  needed.

## Adding documentation pages

All in-app docs live in `docpages.py` as tuples in `RAW_PAGES`:

```python
(
    "key-x",               # unique id (URL hash and --page value)
    "Browser keys",       # category in the left menu
    "My new key (X)",     # title
    "One-line summary.",
    """
    ## Usage

    Press `X` to do the thing.

    ```yaml
    example: value
    ```
    """,
    demo("Trying X", [("X", ["▸ selected row", "result line"])]),
    tui(highlight="X"),   # optional interactive widget
)
```

Helpers are imported from `docdata.py`:

- `demo(title, [(key_label, [lines]), ...])` — `▸` marks the selected row,
  `$ ` marks a shell command, `# ` marks a dim comment.
- `tui(kind, screen, highlight, preset, start_expanded)` — live mini TUI.
- `config_widget(focus)`, `kubectl_widget(focus, preset)`,
  `helm_widget(template, values, focus)`, `search_widget(query)`.

`crdforge doc` and `crdforge doc --web` read the same list, so one entry updates
both. Markdown support: headings (`#`, `##`, `###`), paragraphs, bullet lists,
fenced code, tables, inline code, bold, links, and `>` notes.

### Adding a widget type

1. Add a mount function in `docs/modules/web.md`-listed `web/app.js` and call it
   from the `renderPage` switch on `page.widget.type`.
2. Add a helper to `docdata.py` and import it in `docpages.py`.
3. Add a backend endpoint in `web.py` if the widget needs package data.
4. Add the CSS in `web/app.css`.
5. Document it in `docs/modules/docdata.md` and `docs/modules/web.md`.

## Testing manually

There is no automated test suite in this tree. Test changes with a short script
or in a real terminal.

Script pattern with a stubbed screen:

```sh
PYTHONPATH=. python3 - <<'EOF'
from crdforge_py import app, schema
crd = schema.load_crd(schema.BUNDLED[0].key)
a = app.App()
a.crd = crd
a.values = {"metadata": {"name": "db"}}
a.rebuild_rows()
a.on_key("g")
print(a.gen.path_input)
EOF
```

Syntax and data checks:

```sh
python3 -m compileall -q crdforge_py
node --check crdforge_py/web/app.js   # if node is installed
crdforge doc --list
crdforge doc --page config-overview
```

Terminal and web checks:

```sh
crdforge --help
crdforge config
crdforge config edit
crdforge doc
crdforge doc --web --no-open --port 8999
curl -s http://127.0.0.1:8999/api/pages | head -c 80
curl -s -X POST http://127.0.0.1:8999/api/emit \
  -H 'Content-Type: application/json' \
  -d '{"key":"cluster","values":{"metadata":{"name":"db"}},"comments":true}'
crdforge
crdforge edit <file.yaml>
crdforge helm init /tmp/test-chart
```

After edits to installed code, reinstall:

```sh
pip3 install --force-reinstall --no-deps --break-system-packages .
```

## Docker testing

```sh
docker build -t crdforge .
docker run --rm -p 7681:7681 -p 8999:8999 crdforge
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8999/
curl -s -o /dev/null -w "%{http_code}\n" http://localhost:7681/
```

Open `http://localhost:7681/` to check the browser terminal and
`http://localhost:8999/` for the docs page. See [docker.md](docker.md).

## Schema refresh workflow

`crdforge refresh` updates schema sources. It downloads URLs listed in
`refresh.py`, writes split CRD files, and expands native schemas from the
Kubernetes swagger document. To update the packaged data:

1. Run `crdforge refresh --out <dir>`.
2. Review the changed YAML files.
3. Update `registry.json` if kinds were added or removed.
4. Rebuild `crdforge_py/bundled.tar.gz` from the reviewed files.
5. Reinstall the package and test the menu.

`refresh` prints each written file. It needs network access. Built package
data stays in `bundled.tar.gz`; `src/bundled/` is in `.gitignore`.

## Packaging

`pyproject.toml` uses setuptools and declares:

- One package: `crdforge_py`.
- Package data: `registry.json`, `bundled.tar.gz`, and `web/*.html`,
  `web/*.css`, `web/*.js`.
- Dependencies: `click`, `PyYAML`, `fastapi`, `uvicorn`.
- Console script: `crdforge = crdforge_py.cli:main`.

For a release:

```sh
python3 -m pip install build
python3 -m build
```

This creates a source distribution and a wheel in `dist/`.

## Porting notes

The code uses names and structure from the Rust version. `render.py` still says
"curses" in its docstring and imports `term as curses`, but `term.py` is a
custom VT100 implementation, not the standard curses module. Keep that in mind
when reading the code.

Python 3.9 compatibility is a target. Avoid newer syntax when a simple
alternative exists. The code uses `from __future__ import annotations` in most
modules.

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
| `/api/kinds?q=` | GET | Filtered `registry.json` entries (max 80), total (356), 28 section names |
| `/api/schema/{key}` | GET | Serialized `Directive` tree for one bundled kind |
| `/api/emit` | POST | Render YAML with `key`, `values`, `comments`, `indent`, `wrap` |
| `/api/render-template` | POST | Render a Helm template with `template`, `values`, `release`, `chart`, `tpl_files` |
| `/api/path` | POST | Join `save_dir` and a manifest name into a path |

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

## Page layout

Each page shows: title, summary, page id, interactive widget card (if any),
animated demo card, Markdown reference card, previous/next navigation, and a
footer note.

## Related

- `docdata.py` — page data sent by `/api/pages`.
- `docpages.py` — page content.
- `cli.py` — `crdforge doc --web` options.
- `docs/docker.md` — serving both web services in a container.

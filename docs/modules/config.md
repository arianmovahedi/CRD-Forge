# `config.py`

Reads, validates, dumps, and edits the user configuration file.

## Location

`config_path()` returns:

```text
~/.config/crdforge/config.toml
```

It expands the user home folder. The `CRDFORGE_CONFIG` environment variable
overrides the path; this is useful for tests.

## Data

- `DEFAULTS` — default values for all keys.
- `DOCS` — per-key type, numeric range, and description used to write comments.
- `_current` — active values after `load()`.

Keys: `indent`, `save_dir`, `helm_dir`, `comments`, `line_numbers`, `wrap`, `refresh_dir`,
`web_port`, `kube_context`, `helm_namespace`, `log_tail`, `server_dry_run`,
`backup_dir`, `diagram_dir`, `history_size`, `image_mirrors`, `image_pull_images`, `image_namespace`, `image_source_registry`, `image_registry_credentials`, `image_pull_nodes`. List keys (`image_mirrors`, `image_pull_images`) are TOML string arrays. See [`../configuration.md`](../configuration.md).

## Functions

| Function | Behavior |
| --- | --- |
| `dump(cfg=None)` | Returns the config as commented TOML. Uses `_current` if `cfg` is `None`. |
| `_parse(text)` | Parses TOML with `tomllib`, or `_mini_parse` on Python < 3.11. Raises `ConfigError` on syntax errors. |
| `_clean(raw)` | Starts from defaults. Accepts only correct types. Clamps integer ranges. Ignores unknown keys and empty strings. |
| `load()` | Reads the file if present, cleans values, stores `_current`, calls `emit.set_format(indent, wrap)`, returns the dict. Raises `ConfigError` on read/parse errors. |
| `load_safe()` | Calls `load()`. On `ConfigError`, resets defaults and applies them to the emitter. Does not raise. Used by CLI and `App`. |
| `get(key)` | Returns the active value for a key. Used at runtime by the app, editors, and renderer. |
| `set_values(changes)` | Merges changes, cleans and writes `config.toml`, updates `_current`, returns the new config. Used by the image puller. |
| `ensure_file()` | Creates the config folder and writes the default file if it does not exist. Returns the path. |
| `edit()` | Ensures the file, opens it with `$VISUAL`, `$EDITOR`, or a fallback editor, waits, then runs `load()` to validate. Raises `ConfigError` if the editor fails or validation fails. |

## TOML writer

`_toml_value` writes booleans as `true`/`false`, ints as decimal, strings
as JSON-quoted strings (valid TOML basic strings), and lists as TOML arrays. `dump` adds a comment above
each key and a range note for bounded integers.

## Integration

- `cli.py` calls `load_safe()` and uses `config_path`, `load`, `dump`, `edit`,
  and `DEFAULTS`.
- `app.py` loads config in `App.__init__`, reads `indent`, `save_dir`,
  `helm_dir`, `comments`, and `line_numbers` from it, and calls `get("indent")`
  in modal Tab handling. `CRDFORGE_LINE_NUMBERS` sets `line_numbers`.
- `cli.py` `doc --web` reads `web_port` and uses it unless `--port` is given.
- `web.py` `/api/pages` sends `DEFAULTS`, `DOCS`, and `config_path()` to the
  config widget on the docs website.
- `editors.py` calls `get("indent")` for auto-indent after `:`.
- `render.py` shows the indent size in the multi-line modal footer.

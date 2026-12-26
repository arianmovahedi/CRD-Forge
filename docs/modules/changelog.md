# `changelog.py`

Local change log for applies. Entries are stored as `.changelog.json` next to
`config.toml` so they do not show up in the saved manifest library.

## Data and functions

- `changelog_path()` — path of `.changelog.json`.
- `load()` — list of entries, newest first.
- `save(entries)` — write the JSON list.
- `add(entry, limit=None)` — add one entry and keep at most `limit` entries
  (default `changelog_size`, 200).
- `remove(index)`, `clear()` — remove one entry or empty the log.
- `build_entry(...)` / `log_entry(...)` — build and store an entry from an
  apply or Helm result. Fields: `ts`, `context`, `action`, `path`,
  `resources`, `ok`, `summary`, `output` (trimmed to 4000 characters).

Manifest resources come from `applyops.parse_resources_file`. Helm applies use
`helm:<release> -n <namespace>`.

## Related

`app.py` records entries in `_apply_now` and `apply_helm`. The screen is
opened with `c` on the root menu or **Tools → Change log**.

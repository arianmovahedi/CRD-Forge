# `history.py`

Persistent command history for the CLI builders. The JSON file lives next to
`config.toml` as `history.json`.

## Functions

- `history_path()` — path of `history.json`.
- `load()` / `save(commands)` — read or write the list (newest first).
- `add(command, limit=None)` — add a command, drop older duplicates, and cap
  the list at `history_size` (or the given limit).
- `remove(command)` / `clear()` — edit the stored list.

## Related

Copy and run actions in the CLI builders and port-forward commands are
recorded by `app.py`. The History screen (`h`) lists them.
